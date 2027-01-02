"""One Telegram endpoint. No URL, raw remote error, token or headers in diagnostics."""
import json
import os
from pathlib import Path
import re
import secrets
import sys
from urllib import error, request, parse


class Failure(Exception):
    def __init__(self, code, retry=0, detail=None):
        self.code, self.retry, self.detail = code, retry, detail
        super().__init__(code)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def encode(fields, voice, file_field=None):
    if voice is None:
        return parse.urlencode(fields).encode(), 'application/x-www-form-urlencoded'
    boundary = secrets.token_hex(24)
    pieces = []
    for name, value in fields.items():
        pieces.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n'
                       % (boundary, name, value)).encode())
    mimes = {'.ogg':'audio/ogg','.mp3':'audio/mpeg','.m4a':'audio/mp4','.wav':'audio/wav','.flac':'audio/flac',
             '.jpg':'image/jpeg','.png':'image/png','.webp':'image/webp','.gif':'image/gif',
             '.mp4':'video/mp4','.webm':'video/webm','.pdf':'application/pdf','.txt':'text/plain',
             '.md':'text/markdown','.json':'application/json','.csv':'text/csv','.log':'text/plain',
             '.yaml':'application/x-yaml','.yml':'application/x-yaml','.xml':'application/xml',
             '.html':'text/html','.htm':'text/html','.zip':'application/zip',
             '.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
             '.xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
             '.pptx':'application/vnd.openxmlformats-officedocument.presentationml.presentation'}
    if isinstance(voice, list):
        for fname, ext, raw in voice:
            mime = mimes.get(ext, 'application/octet-stream')
            pieces.extend([('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s%s"\r\n'
                            'Content-Type: %s\r\n\r\n' % (boundary, fname, fname, ext, mime)).encode(),
                           raw, b'\r\n'])
        pieces.append(('--%s--\r\n' % boundary).encode())
        return b''.join(pieces), 'multipart/form-data; boundary=' + boundary
    if len(voice) == 3:
        ext, audio, disp_name = voice
    else:
        ext, audio = voice
        disp_name = 'media' + ext
    disp_name = re.sub(r'[\r\n"\\]', '_', disp_name) or ('media' + ext)
    mime = mimes.get(ext, 'application/octet-stream')
    name = file_field or ('photo' if mime.startswith('image') else 'voice')
    pieces.extend([('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\n'
                    'Content-Type: %s\r\n\r\n' % (boundary, name, disp_name, mime)).encode(), audio,
                   ('\r\n--%s--\r\n' % boundary).encode()])
    return b''.join(pieces), 'multipart/form-data; boundary=' + boundary


def https(url, body, content_type, timeout):
    req = request.Request(url,
                          data=body, headers={'Content-Type': content_type})
    try:
        with request.build_opener(NoRedirect()).open(req, timeout=timeout) as response:
            return json.loads(response.read(8_388_608))
    except error.HTTPError as ex:
        try:
            data = json.loads(ex.read(65536))
            if isinstance(data, dict) and data.get('ok') is False:
                return data
        except Exception:
            pass
        raise Failure(ex.code) from None


class Telegram:
    def __init__(self, connector=None, pinned=None):
        self.token = os.environ.pop("TELEGRAM_BOT_TOKEN", "") if not connector else ""
        self.connector = connector
        if self.token:
            if not re.fullmatch(r"[1-9]\d{3,19}:[A-Za-z0-9_-]{12,180}", self.token):
                raise Failure('secure_binding_required')
            self.bot_id = int(self.token.split(':')[0])
            return
        if not self.connector:
            matches = [p.name for p in (Path.home()/'workspace/custom-connectors').glob('custom.telegram*') if p.is_dir()]
            if len(matches)!=1:
                raise Failure('choose_secure_connector')
            self.connector = matches[0]
        if not re.fullmatch(r'custom\.[a-zA-Z0-9_.-]{1,90}', self.connector):
            raise Failure('invalid_connector')
        try:
            helper = '/opt/muse/skills/custom-connector-setup/bin'
            if Path(helper).is_dir() and helper not in sys.path:
                sys.path.insert(0,helper)
            from dynamic_credentials import url_with_surrogate_path_segment
        except ImportError:
            raise Failure('credential_runtime_missing') from None
        self.surrogate = url_with_surrogate_path_segment
        self.bot_id = pinned

    def url(self, path, download=False):
        base = 'https://api.telegram.org/' + ('file/' if download else '') + 'bot{}/' + path
        if self.token:
            return base.format(self.token)
        return self.surrogate(base,self.connector,allowed_hosts=['api.telegram.org']).replace('%3A',':').replace('%3a',':')

    def download(self, file_id, limit):
        path = self('getFile', {'file_id': file_id})['file_path']
        if not re.fullmatch(r'[A-Za-z0-9_./-]+', path) or '..' in path or path.startswith('/'):
            raise Failure('bad_file_path')
        dl_timeout = 35 if limit > 8 * 1024 * 1024 else 12
        with request.build_opener(NoRedirect()).open(self.url(path,True), timeout=dl_timeout) as response:
            data = response.read(limit+1)
        if not isinstance(data, bytes) or not 0 < len(data) <= limit:
            raise Failure('media_size')
        return data

    def __call__(self, method, fields=None, voice=None):
        fields = fields or {}
        if method not in {'getMe','getWebhookInfo','getUpdates','getChat','getChatMember','getFile',
                          'sendMessage','sendVoice','sendPhoto','sendVideo','sendAnimation','sendDocument',
                          'sendMediaGroup','sendSticker','getStickerSet','sendPoll','stopPoll','sendChatAction',
                          'deleteMessage','editMessageText','editMessageCaption',
                          'pinChatMessage','unpinChatMessage',
                          'setMySettings','setMessageReaction'}:
            raise Failure('unsupported_method')
        try:
            ff = {'sendSticker': 'sticker', 'sendVideo': 'video',
                  'sendAnimation': 'animation', 'sendDocument': 'document'}.get(method)
            body, ct = encode(fields, voice, ff)
            large = isinstance(voice, list) or method in ('sendVideo', 'sendAnimation', 'sendDocument')
            timeout = max(fields.get('timeout', 0) + 12, 45) if large else fields.get('timeout', 0) + 12
            data = https(self.url(method), body, ct, timeout)
            if data.get("ok") is not True:
                raise Failure(int(data.get('error_code', 500)),
                              int((data.get('parameters') or {}).get('retry_after', 0)))
            return data['result']
        except Failure:
            raise
        except Exception:
            raise Failure('network_or_binding') from None
