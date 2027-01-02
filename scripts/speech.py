"""Optional TTS and inbound STT via local endpoint, verified SSH host, or local whisper. No shell interpolation."""
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
from urllib import error as urlerr, request as urlreq
from urllib.parse import urlsplit
from transport import Failure, NoRedirect
from media import LIMIT, safe_url

AUDIO_MIME = {'.ogg': 'audio/ogg', '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.wav': 'audio/wav', '.flac': 'audio/flac'}
STT_PRESETS = {
    'siliconflow': ('https://api.siliconflow.cn/v1/audio/transcriptions', 'FunAudioLLM/SenseVoiceSmall'),
    'groq': ('https://api.groq.com/openai/v1/audio/transcriptions', 'whisper-large-v3-turbo'),
    'openai': ('https://api.openai.com/v1/audio/transcriptions', 'whisper-1'),
}
WHISPER_MODEL_DIRS = (
    '~/models',
    '~/workspace/models',
    '~/whisper.cpp/models',
    '/opt/whisper',
    '/usr/local/share/whisper',
)


def literal_var(path, key, value_re, err, quoted_value_re=None):
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key):
        raise Failure(err)
    # Read a single literal assignment. Never source, eval or execute the existing script.
    if quoted_value_re is not None:
        pat_q = r"""^\s*(?:export\s+)?""" + key + r"""\s*=\s*(['"])(""" + quoted_value_re + r""")\1\s*(?:#.*)?$"""
        pat_u = r"""^\s*(?:export\s+)?""" + key + r"""\s*=\s*(""" + value_re + r""")\s*(?:#.*)?$"""
        matches = []
        for line in Path(path).expanduser().read_text('utf8').splitlines():
            m = re.fullmatch(pat_q, line)
            if m:
                matches.append(m[2])
            else:
                m2 = re.fullmatch(pat_u, line)
                if m2:
                    matches.append(m2[1])
    else:
        pattern = r"""^\s*(?:export\s+)?""" + key + r"""\s*=\s*(['"]?)(""" + value_re + r""")\1\s*(?:#.*)?$"""
        matches = [m[2] for line in Path(path).expanduser().read_text('utf8').splitlines() if (m := re.fullmatch(pattern, line))]
    if len(matches) != 1:
        raise Failure(err)
    return matches[0]


def destination(cfg):
    if cfg.get('ssh_alias'):
        return cfg['ssh_alias']
    return literal_var(cfg['target_file'], cfg['target_key'], r'[A-Za-z0-9_.@-]+', 'voice_target_missing')


def resolve_identity(cfg):
    if cfg.get('identity_file'):
        raw = cfg['identity_file']
        if not isinstance(raw, str) or not raw.strip():
            raise Failure('voice_identity')
    elif cfg.get('identity_key') and cfg.get('target_file'):
        raw = literal_var(
            cfg['target_file'], cfg['identity_key'],
            r'(?:\$\{?HOME\}?/)?[^\r\n\x00\'"`$;&|<>#]+', 'voice_identity',
            quoted_value_re=r'(?:\$\{?HOME\}?/)?[^\r\n\x00\'"`$;&|<>]+',
        )
        raw = re.sub(r'^\$\{?HOME\}?/', '~/', raw).strip()
    else:
        return None
    p = Path(raw).expanduser()
    if not p.is_file():
        raise Failure('voice_identity')
    return p.resolve()


def check_endpoint(url, err='voice_endpoint'):
    if not isinstance(url, str) or any(c.isspace() for c in url):
        raise Failure(err)
    addr = urlsplit(url)
    try:
        endpoint_port = addr.port or (443 if addr.scheme == 'https' else 80)
    except ValueError:
        raise Failure(err) from None
    if (addr.scheme not in ('http', 'https') or not addr.hostname
            or addr.username or addr.password or addr.query or addr.fragment
            or (addr.scheme == 'http' and addr.hostname not in ('127.0.0.1', '::1', 'localhost'))
            or not 0 < endpoint_port <= 65535):
        raise Failure(err)


def check_ssh(cfg, err='voice_config'):
    target = destination(cfg)
    if cfg.get('ssh_user'):
        user = cfg['ssh_user']
        if not isinstance(user, str) or not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}', user):
            raise Failure(err)
        if '@' not in target:
            target = user + '@' + target
    hkc = cfg.get('host_key_checking', 'yes')
    if hkc not in ('yes', 'accept-new'):
        raise Failure(err)
    if (not re.fullmatch(r'(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]*@)?[a-zA-Z0-9][a-zA-Z0-9_.-]*', target)
            or ('port' in cfg and (type(cfg['port']) is not int or not 1 <= cfg['port'] <= 65535))):
        raise Failure(err)
    resolve_identity(cfg)
    return target


def classify_ssh_255(stderr_bytes):
    msg = (stderr_bytes or b'')[:1024].decode('utf-8', 'ignore').lower()
    if 'host key verification failed' in msg or 'remote host identification has changed' in msg or 'known_hosts' in msg:
        return 'voice_ssh_hostkey'
    if 'bad permissions' in msg or 'unprotected private key' in msg:
        return 'voice_ssh_key_perms'
    if 'permission denied' in msg or 'publickey' in msg or 'authentication failed' in msg:
        return 'voice_ssh_auth'
    if 'connection refused' in msg:
        return 'voice_ssh_refused'
    if 'timed out' in msg:
        return 'voice_ssh_timeout'
    if 'could not resolve' in msg or 'name or service not known' in msg:
        return 'voice_ssh_dns'
    if 'no route to host' in msg or 'network is unreachable' in msg:
        return 'voice_ssh_network'
    return 'voice_ssh_255'


def run_curl(cfg, payload, content_type, max_bytes=16777216, timeout=32):
    addr = urlsplit(cfg['endpoint'])
    curl = ['curl', '-q', '-fsS', '--max-time', str(max(5, timeout - 4)),
            '--max-filesize', str(max_bytes)]
    if addr.hostname in ('127.0.0.1', '::1', 'localhost'):
        curl += ['--noproxy', '127.0.0.1,localhost,::1']
    curl += ['-H', 'Content-Type: ' + content_type, '--data-binary', '@-', '--', cfg['endpoint']]
    if cfg.get('mode') == 'local':
        try:
            return subprocess.run(curl, input=payload, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  timeout=timeout, check=True).stdout
        except subprocess.TimeoutExpired:
            raise Failure('voice_timeout') from None
        except subprocess.CalledProcessError as ex:
            raise Failure('voice_curl_' + str(ex.returncode)) from None
    target = check_ssh(cfg)
    ident = resolve_identity(cfg)
    hkc = cfg.get('host_key_checking', 'yes')
    opts = ['ssh', '-T', '-o', 'StrictHostKeyChecking=' + hkc, '-o', 'ConnectTimeout=10',
            '-o', 'ForwardAgent=no', '-o', 'ClearAllForwardings=yes']
    if 'port' in cfg:
        opts += ['-p', str(int(cfg['port']))]
    if ident:
        opts += ['-i', str(ident)]
    opts += ['-o', 'BatchMode=yes', target, shlex.join(curl)]
    try:
        return subprocess.run(opts, input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout + 5, check=True).stdout
    except subprocess.TimeoutExpired:
        raise Failure('voice_timeout') from None
    except subprocess.CalledProcessError as ex:
        code = classify_ssh_255(ex.stderr) if ex.returncode == 255 else ('voice_curl_' + str(ex.returncode))
        raise Failure(code) from None


def validate(cfg):
    if not isinstance(cfg.get('who'), str) or not 1 <= len(cfg['who'].strip()) <= 100:
        raise Failure('voice_who')
    mode = cfg.get('mode', 'ssh')
    if mode not in ('ssh', 'local'):
        raise Failure('voice_endpoint')
    check_endpoint(cfg['endpoint'], 'voice_endpoint')
    if len(set([cfg.get('who_field', 'who'), cfg.get('text_field', 'text'), 'temperature'])) != 3:
        raise Failure('voice_fields')
    if mode == 'local':
        return
    check_ssh(cfg, 'voice_config')


def synthesize(cfg, payload):
    validate(cfg)
    return run_curl(cfg, payload, 'application/json', max_bytes=16777216, timeout=32)


def to_ogg(data, input_format=None):
    if not shutil.which('ffmpeg'):
        raise Failure('missing_ffmpeg')
    cmd = ['ffmpeg', '-nostdin', '-loglevel', 'error']
    if input_format:
        cmd += ['-f', input_format]
    cmd += ['-i', 'pipe:0', '-map_metadata', '-1', '-c:a', 'libopus', '-b:a', '48k', '-f', 'ogg', 'pipe:1']
    try:
        ogg = subprocess.run(cmd, input=data, check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15).stdout
    except subprocess.TimeoutExpired:
        raise Failure('voice_ffmpeg_timeout') from None
    except subprocess.CalledProcessError:
        raise Failure('voice_ffmpeg_failed') from None
    if not ogg.startswith(b'OggS') or len(ogg) > LIMIT:
        raise Failure('not_ogg')
    return '.ogg', ogg


def generate(root, text):
    try:
        cfg = json.loads((root / 'voice.json').read_text('utf-8'))
        if not shutil.which('ffmpeg'):
            raise Failure('missing_ffmpeg')
        data = {cfg.get('who_field', 'who'): cfg['who'], cfg.get('text_field', 'text'): text}
        if 'temperature' in cfg:
            data['temperature'] = float(cfg['temperature'])
        wav = synthesize(cfg, json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8'))
        if not (wav.startswith(b'RIFF') and wav[8:12] == b'WAVE' and len(wav) <= 16 * 1024 * 1024):
            raise Failure('not_wav')
        return to_ogg(wav, 'wav')
    except Failure:
        raise
    except Exception:
        raise Failure('voice_unavailable') from None


def resolve_api_key(cfg):
    key_env = cfg.get('key_env')
    if key_env:
        if not isinstance(key_env, str) or not re.fullmatch(r'[A-Z][A-Z0-9_]{1,48}', key_env):
            raise Failure('stt_config')
        import os
        val = (os.environ.get(key_env) or '').strip()
        if not val or any(c.isspace() for c in val):
            raise Failure('stt_key_missing')
        return val
    kf = cfg.get('key_file')
    if kf:
        if not isinstance(kf, str) or not kf.strip():
            raise Failure('stt_config')
        p = Path(kf).expanduser()
        if not p.is_file() or p.is_symlink():
            raise Failure('stt_key_missing')
        kv = cfg.get('key_var')
        if kv:
            return literal_var(str(p), kv, r'[A-Za-z0-9_./+=-]{8,256}', 'stt_key_missing')
        lines = [ln.strip() for ln in p.read_text('utf-8').splitlines() if ln.strip() and not ln.strip().startswith('#')]
        if len(lines) != 1 or any(c.isspace() for c in lines[0]) or not 8 <= len(lines[0]) <= 256:
            raise Failure('stt_key_missing')
        return lines[0]
    raise Failure('stt_key_missing')


def validate_stt(cfg):
    mode = cfg.get('mode')
    if mode not in ('local', 'ssh', 'whisper', 'api'):
        raise Failure('stt_config')
    if 'language' in cfg:
        if not isinstance(cfg['language'], str) or not re.fullmatch(r'[a-zA-Z-]{2,12}', cfg['language']):
            raise Failure('stt_config')
    if mode == 'whisper':
        binary = cfg.get('binary', 'whisper-cli')
        if binary not in ('whisper-cli', 'whisper', 'faster-whisper'):
            raise Failure('stt_config')
        if binary == 'whisper-cli':
            mf = cfg.get('model_file')
            if not isinstance(mf, str) or not Path(mf).expanduser().is_file():
                raise Failure('stt_model_missing')
        else:
            if 'model' in cfg:
                if not isinstance(cfg['model'], str) or not re.fullmatch(r'[a-zA-Z0-9_./-]{1,64}', cfg['model']):
                    raise Failure('stt_config')
            if 'device' in cfg and cfg['device'] not in ('cpu', 'cuda', 'auto'):
                raise Failure('stt_config')
            if 'compute_type' in cfg and cfg['compute_type'] not in ('int8', 'float16', 'float32', 'default'):
                raise Failure('stt_config')
        return
    check_endpoint(cfg.get('endpoint'), 'stt_endpoint')
    fmt = cfg.get('format', 'multipart')
    if fmt not in ('multipart', 'raw'):
        raise Failure('stt_config')
    for k in ('file_field', 'text_field', 'model'):
        if k in cfg and (not isinstance(cfg[k], str) or not re.fullmatch(r'[a-zA-Z0-9_./-]{1,96}', cfg[k])):
            raise Failure('stt_config')
    if mode == 'api':
        if not safe_url(cfg.get('endpoint', ''), allow_http=False):
            raise Failure('stt_endpoint')
        resolve_api_key(cfg)
    elif mode == 'ssh':
        check_ssh(cfg, 'stt_config')


def to_wav_16k(audio_path, dest_wav):
    if not shutil.which('ffmpeg'):
        return None
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(audio_path),
           '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(dest_wav)]
    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=18)
        if res.returncode == 0 and Path(dest_wav).is_file() and Path(dest_wav).read_bytes()[:4] == b'RIFF':
            return Path(dest_wav)
    except Exception:
        pass
    return None


def post_stt_api(cfg, payload, content_type, timeout=28):
    key = resolve_api_key(cfg)
    req = urlreq.Request(cfg['endpoint'], data=payload, method='POST', headers={
        'Authorization': 'Bearer ' + key,
        'Content-Type': content_type,
        'User-Agent': 'MuseTelegram/2.8.2',
    })
    try:
        with urlreq.build_opener(NoRedirect()).open(req, timeout=timeout) as resp:
            return resp.read(262144)
    except urlerr.HTTPError as ex:
        code = ex.code
        ex.close()
        if code in (401, 403):
            raise Failure('stt_auth_' + str(code)) from None
        if code == 429:
            raise Failure('stt_rate_429') from None
        raise Failure('stt_http_' + str(code)) from None
    except TimeoutError:
        raise Failure('stt_timeout') from None
    except Exception:
        raise Failure('stt_unavailable') from None


def clean_stt_text(text):
    t = re.sub(r'\[BLANK_AUDIO\]|\(blank audio\)', '', str(text or ''), flags=re.I).strip()
    return t[:2000]


def build_multipart(audio_bytes, ext, cfg):
    boundary = secrets.token_hex(24)
    mime = AUDIO_MIME.get(ext, 'application/octet-stream')
    file_field = cfg.get('file_field', 'file')
    pieces = []
    for k in ('model', 'language'):
        if cfg.get(k):
            pieces.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n'
                           % (boundary, k, cfg[k])).encode('utf-8'))
    pieces.extend([
        ('--%s\r\nContent-Disposition: form-data; name="%s"; filename="audio%s"\r\n'
         'Content-Type: %s\r\n\r\n' % (boundary, file_field, ext, mime)).encode('utf-8'),
        audio_bytes,
        ('\r\n--%s--\r\n' % boundary).encode('utf-8'),
    ])
    return b''.join(pieces), 'multipart/form-data; boundary=' + boundary


def parse_stt_output(raw, text_field='text'):
    body = raw.decode('utf-8', 'replace').strip()
    if not body:
        return ''
    if body.startswith('{'):
        try:
            obj = json.loads(body)
            if isinstance(obj, dict) and isinstance(obj.get(text_field), str):
                return clean_stt_text(obj[text_field])
        except ValueError:
            pass
    return clean_stt_text(body)


def has_faster_whisper():
    py = shutil.which('python3') or sys.executable
    if not py:
        return False
    try:
        res = subprocess.run([py, '-c', 'import faster_whisper'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        return res.returncode == 0
    except Exception:
        return False


def transcribe(root, audio_path):
    try:
        cfg = json.loads((root / 'stt.json').read_text('utf-8'))
        validate_stt(cfg)
        audio_path = Path(audio_path)
        if not audio_path.is_file() or audio_path.stat().st_size > LIMIT:
            raise Failure('stt_audio_invalid')
        ext = audio_path.suffix.lower()
        if cfg['mode'] == 'whisper':
            binary = cfg.get('binary', 'whisper-cli')
            if binary == 'faster-whisper':
                py = shutil.which('python3') or sys.executable
                if not py:
                    raise Failure('missing_stt_tool')
                code = (
                    'import sys; from faster_whisper import WhisperModel; '
                    'm=WhisperModel(sys.argv[2],device=sys.argv[3],compute_type=sys.argv[4]); '
                    'kw={"language":sys.argv[5]} if sys.argv[5] else {}; '
                    'segs,_=m.transcribe(sys.argv[1],**kw); '
                    'print(" ".join(s.text.strip() for s in segs if s.text.strip()))'
                )
                cmd = [py, '-c', code, str(audio_path), cfg.get('model', 'small'),
                       cfg.get('device', 'cpu'), cfg.get('compute_type', 'int8'), cfg.get('language', '')]
                out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     timeout=45, check=True).stdout
                return parse_stt_output(out)
            exe = shutil.which(binary)
            if not exe:
                raise Failure('missing_stt_tool')
            if binary == 'whisper-cli':
                with tempfile.TemporaryDirectory() as tmp:
                    src = audio_path
                    if ext != '.wav':
                        converted = to_wav_16k(audio_path, Path(tmp) / 'in.wav')
                        if converted:
                            src = converted
                    cmd = [exe, '-m', str(Path(cfg['model_file']).expanduser().resolve()), '-nt', '-np']
                    if cfg.get('language'):
                        cmd += ['-l', cfg['language']]
                    cmd += ['-f', str(Path(src).resolve())]
                    out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                         timeout=25, check=True).stdout
                    return parse_stt_output(out)
            with tempfile.TemporaryDirectory() as tmp:
                cmd = [exe, str(audio_path), '--output_format', 'txt', '--output_dir', tmp]
                if cfg.get('model'):
                    cmd += ['--model', cfg['model']]
                if cfg.get('language'):
                    cmd += ['--language', cfg['language']]
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=35, check=True)
                txt = Path(tmp) / (audio_path.stem + '.txt')
                return clean_stt_text(txt.read_text('utf-8', 'replace')) if txt.is_file() else ''
        data = audio_path.read_bytes()
        if cfg['mode'] == 'api':
            payload, ct = build_multipart(data, ext, cfg)
            try:
                out = post_stt_api(cfg, payload, ct, timeout=28)
            except Failure as ex:
                if ex.code == 'stt_http_400' and ext != '.wav' and shutil.which('ffmpeg'):
                    with tempfile.TemporaryDirectory() as tmp:
                        wav = to_wav_16k(audio_path, Path(tmp) / 'in.wav')
                        if not wav:
                            raise
                        p2, ct2 = build_multipart(wav.read_bytes(), '.wav', cfg)
                        out = post_stt_api(cfg, p2, ct2, timeout=28)
                else:
                    raise
            return parse_stt_output(out, cfg.get('text_field', 'text'))
        if cfg.get('format', 'multipart') == 'raw':
            payload, ct = data, AUDIO_MIME.get(ext, 'application/octet-stream')
        else:
            payload, ct = build_multipart(data, ext, cfg)
        out = run_curl(cfg, payload, ct, max_bytes=262144, timeout=28)
        return parse_stt_output(out, cfg.get('text_field', 'text'))
    except Failure:
        raise
    except Exception:
        raise Failure('stt_unavailable') from None


def silent_wav_bytes(duration_ms=300, rate=16000):
    samples = int(rate * duration_ms / 1000)
    data_size = samples * 2
    hdr = struct.pack('<4sI4s4sIHHIIHH4sI',
                      b'RIFF', 36 + data_size, b'WAVE',
                      b'fmt ', 16, 1, 1, rate, rate * 2, 2, 16,
                      b'data', data_size)
    return hdr + (b'\x00\x00' * samples)


def find_whisper_model():
    pref = ('small', 'medium', 'base', 'tiny', 'large')
    found = []
    for d in WHISPER_MODEL_DIRS:
        p = Path(d).expanduser()
        if p.is_dir() and not p.is_symlink():
            for f in sorted(p.glob('ggml-*.bin')):
                if f.is_file() and not f.is_symlink():
                    found.append(f)
    if not found:
        return None
    for tag in pref:
        for f in found:
            if tag in f.name.lower():
                return f
    return found[0]


def test_stt(root, audio_path=None):
    stt_file = root / 'stt.json'
    if not stt_file.is_file():
        raise Failure('stt_config_missing')
    cfg = json.loads(stt_file.read_text('utf-8'))
    validate_stt(cfg)
    if audio_path:
        text = transcribe(root, Path(audio_path))
    else:
        with tempfile.TemporaryDirectory() as td:
            wav = Path(td) / 'probe.wav'
            wav.write_bytes(silent_wav_bytes())
            text = transcribe(root, wav)
    return dict(status='stt_ok', mode=cfg['mode'], transcript=text)


def auto_stt(root, opts):
    """One-click STT setup: cloud API presets (siliconflow/groq/openai/api), voice.json SSH reuse, local HTTP, or offline whisper/faster-whisper."""
    opts = opts if isinstance(opts, dict) else {}
    preset = opts.get('preset', '')
    if preset not in ('', 'auto', 'whisper', 'faster-whisper', 'same-ssh', 'local', 'api', 'siliconflow', 'groq', 'openai'):
        raise Failure('stt_config')
    lang = opts.get('language', 'zh')
    voice_cfg = None
    vf = root / 'voice.json'
    if vf.is_file():
        try:
            voice_cfg = json.loads(vf.read_text('utf-8'))
        except Exception:
            voice_cfg = None
    voice_is_ssh = isinstance(voice_cfg, dict) and voice_cfg.get('mode', 'ssh') == 'ssh'
    endpoint = opts.get('endpoint', '').strip() if isinstance(opts.get('endpoint'), str) else ''
    has_key = bool(opts.get('key_file') or opts.get('key_env'))

    cfg = None
    if preset in STT_PRESETS or preset == 'api' or (preset in ('', 'auto') and has_key):
        ep, def_model = STT_PRESETS.get(preset, (endpoint, opts.get('model', '')))
        ep = endpoint or ep
        if not ep:
            raise Failure('stt_endpoint')
        cfg = {'mode': 'api', 'endpoint': ep, 'language': lang}
        mdl = opts.get('model') or def_model
        if mdl:
            cfg['model'] = mdl
        for k in ('key_file', 'key_var', 'key_env', 'file_field', 'text_field'):
            if k in opts:
                cfg[k] = opts[k]
    elif preset == 'same-ssh' or (preset in ('', 'auto') and endpoint and voice_is_ssh):
        if not voice_is_ssh:
            raise Failure('voice_config_missing')
        if not endpoint:
            raise Failure('stt_endpoint')
        if not shutil.which('ssh'):
            raise Failure('missing_stt_tool')
        cfg = {'mode': 'ssh', 'endpoint': endpoint, 'format': opts.get('format', 'multipart'), 'language': lang}
        for k in ('ssh_alias', 'target_file', 'target_key', 'identity_file', 'identity_key',
                  'ssh_user', 'port', 'host_key_checking'):
            if k in voice_cfg:
                cfg[k] = voice_cfg[k]
        for k in ('file_field', 'text_field', 'model'):
            if k in opts:
                cfg[k] = opts[k]
    elif preset == 'local' or (preset in ('', 'auto') and endpoint):
        if not endpoint:
            raise Failure('stt_endpoint')
        if not shutil.which('curl'):
            raise Failure('missing_stt_tool')
        cfg = {'mode': 'local', 'endpoint': endpoint, 'format': opts.get('format', 'multipart'), 'language': lang}
        for k in ('file_field', 'text_field', 'model'):
            if k in opts:
                cfg[k] = opts[k]
    elif preset == 'faster-whisper':
        if not has_faster_whisper():
            raise Failure('missing_stt_tool')
        cfg = {'mode': 'whisper', 'binary': 'faster-whisper', 'model': opts.get('model', 'small'),
               'device': opts.get('device', 'cpu'), 'compute_type': opts.get('compute_type', 'int8'), 'language': lang}
    else:
        # Whisper auto-detect (whisper-cli -> whisper -> faster-whisper)
        wcli = shutil.which('whisper-cli')
        wpy = shutil.which('whisper')
        model_file = opts.get('model_file')
        if wcli:
            mf = Path(model_file).expanduser() if isinstance(model_file, str) and model_file.strip() else find_whisper_model()
            if mf and mf.is_file():
                cfg = {'mode': 'whisper', 'binary': 'whisper-cli', 'model_file': str(mf), 'language': lang}
        if cfg is None and wpy:
            cfg = {'mode': 'whisper', 'binary': 'whisper', 'model': opts.get('model', 'small'), 'language': lang}
        if cfg is None and has_faster_whisper():
            cfg = {'mode': 'whisper', 'binary': 'faster-whisper', 'model': opts.get('model', 'small'),
                   'device': opts.get('device', 'cpu'), 'compute_type': opts.get('compute_type', 'int8'), 'language': lang}
        if cfg is None:
            if preset == 'whisper':
                raise Failure('stt_model_missing' if wcli else 'missing_stt_tool')
            return dict(
                status='needs_endpoint' if voice_is_ssh else 'needs_config',
                whisper_found=False,
                faster_whisper_found=False,
                voice_ssh_detected=voice_is_ssh,
                presets=['siliconflow', 'groq', 'openai', 'same-ssh', 'local', 'whisper', 'faster-whisper'],
                hint=('same-ssh' if voice_is_ssh else 'siliconflow_or_whisper'),
            )
    validate_stt(cfg)
    tmp = root / ('stt.' + secrets.token_hex(4) + '.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(root / 'stt.json')
    out = dict(status='stt_configured', mode=cfg['mode'], language=cfg.get('language', ''))
    if cfg['mode'] == 'whisper':
        out['binary'] = cfg['binary']
    else:
        out['endpoint'] = cfg['endpoint']
    if cfg.get('model'):
        out['model'] = cfg['model']
    if opts.get('test', True) is True:
        try:
            test_stt(root)
            out['test'] = 'stt_ok'
        except Failure as ex:
            out['test'] = str(ex.code)
    return out
