"""Optional TTS and inbound STT via local endpoint, verified SSH host, or local whisper. No shell interpolation."""
import json
from pathlib import Path
import re
import secrets
import shlex
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit
from transport import Failure
from media import LIMIT

AUDIO_MIME = {'.ogg': 'audio/ogg', '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4'}


def literal_var(path, key, value_re, err):
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key):
        raise Failure(err)
    # Read a single literal assignment. Never source, eval or execute the existing script.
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
        raw = literal_var(cfg['target_file'], cfg['identity_key'], r'(?:\$\{?HOME\}?/)?[~A-Za-z0-9_./\\:-]+', 'voice_identity')
        raw = re.sub(r'^\$\{?HOME\}?/', '~/', raw)
    else:
        return None
    p = Path(raw).expanduser()
    if not p.is_file():
        raise Failure('voice_identity')
    return p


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


def validate_stt(cfg):
    mode = cfg.get('mode')
    if mode not in ('local', 'ssh', 'whisper'):
        raise Failure('stt_config')
    if 'language' in cfg:
        if not isinstance(cfg['language'], str) or not re.fullmatch(r'[a-zA-Z-]{2,12}', cfg['language']):
            raise Failure('stt_config')
    if mode == 'whisper':
        binary = cfg.get('binary', 'whisper-cli')
        if binary not in ('whisper-cli', 'whisper'):
            raise Failure('stt_config')
        if binary == 'whisper-cli':
            mf = cfg.get('model_file')
            if not isinstance(mf, str) or not Path(mf).expanduser().is_file():
                raise Failure('stt_model_missing')
        elif 'model' in cfg:
            if not isinstance(cfg['model'], str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,40}', cfg['model']):
                raise Failure('stt_config')
        return
    check_endpoint(cfg.get('endpoint'), 'stt_endpoint')
    fmt = cfg.get('format', 'multipart')
    if fmt not in ('multipart', 'raw'):
        raise Failure('stt_config')
    for k in ('file_field', 'text_field', 'model'):
        if k in cfg and (not isinstance(cfg[k], str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,64}', cfg[k])):
            raise Failure('stt_config')
    if mode == 'ssh':
        check_ssh(cfg, 'stt_config')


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
                return obj[text_field].strip()[:2000]
        except ValueError:
            pass
    return body[:2000]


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
            exe = shutil.which(binary)
            if not exe:
                raise Failure('missing_stt_tool')
            if binary == 'whisper-cli':
                cmd = [exe, '-m', str(Path(cfg['model_file']).expanduser()), '-nt', '-np']
                if cfg.get('language'):
                    cmd += ['-l', cfg['language']]
                cmd += ['-f', str(audio_path)]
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
                return txt.read_text('utf-8', 'replace').strip()[:2000] if txt.is_file() else ''
        data = audio_path.read_bytes()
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
