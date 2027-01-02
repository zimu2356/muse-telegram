"""Small inbound cache, safe public link previews/checks, X/Twitter embeds, sticker conversion, and public photo fetch."""
import concurrent.futures
from html.parser import HTMLParser
import http.client
import io
import ipaddress
import json
import math
from pathlib import Path
import re
import shutil
import socket
import ssl
import struct
import subprocess
import tempfile
import time
from urllib import error, request, parse
from transport import Failure, NoRedirect

MB = 1024 * 1024
LIMIT = 8 * MB
VIDEO_LIMIT = 20 * MB
STICKER_LIMIT = 512 * 1024
DOC_EXTS = {'.pdf', '.txt', '.md', '.json', '.csv', '.log', '.yaml', '.yml', '.xml',
            '.html', '.htm', '.zip', '.docx', '.xlsx', '.pptx', '.gif', '.mp4', '.wav', '.flac'}
HOSTS = {'www.douyin.com', 'v.douyin.com', 'www.iesdouyin.com', 'm.douyin.com',
         'www.bilibili.com', 'm.bilibili.com', 'b23.tv', 'www.tiktok.com', 'vm.tiktok.com',
         'www.xiaohongshu.com', 'xhslink.com', 'www.youtube.com', 'youtu.be',
         'x.com', 'www.x.com', 'mobile.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com',
         'fxtwitter.com', 'vxtwitter.com', 'fixupx.com', 'fixvx.com'}
URL_RE = re.compile(r'https?://[^\s，。！？、<>“”"\'\)\]\}>]+')
X_STATUS_RE = re.compile(
    r'^https?://(?:www\.|mobile\.)?(?:x\.com|twitter\.com|fxtwitter\.com|vxtwitter\.com|fixupx\.com|fixvx\.com)/(?:i/(?:web/)?|[A-Za-z0-9_]{1,30}/)status/(\d{5,25})(?:[/?#].*)?$',
    re.I,
)
PRIVATE_SUFFIXES = ('.local', '.internal', '.lan', '.home', '.arpa', '.localhost',
                    '.localdomain', '.nip.io', '.sslip.io', '.xip.io', '.localtest.me', 'metadata.goog')
MAX_DECODE_PIXELS = 25_000_000
PROXY_RANGES = (
    ipaddress.ip_network('198.18.0.0/15'),  # RFC 2544 / transparent proxy IPv4 Fake-IP
    ipaddress.ip_network('2001:2::/48'),    # RFC 5180 / transparent proxy IPv6 Fake-IP
)
USER_AGENT = 'Mozilla/5.0 (compatible; MuseTelegram/2.8.2)'
CAPTION_COLORS = {
    'white': ('#FFFFFF', '#000000'),
    'yellow': ('#FFE600', '#000000'),
    'pink': ('#FF7EB6', '#3B0A20'),
    'black': ('#111111', '#FFFFFF'),
}
CJK_FONT_CANDIDATES = (
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc',
    '/usr/share/fonts/truetype/noto/NotoSansSC-Bold.otf',
    '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
    '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc',
    '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf',
    '/usr/share/fonts/truetype/arphic/uming.ttc',
    '/usr/share/fonts/adobe-source-han-sans/SourceHanSansCN-Bold.otf',
    '/System/Library/Fonts/PingFang.ttc',
    '/System/Library/Fonts/STHeiti Medium.ttc',
    'C:/Windows/Fonts/msyhbd.ttc',
    'C:/Windows/Fonts/msyh.ttc',
    'C:/Windows/Fonts/simhei.ttf',
)
ASCII_FONT_CANDIDATES = (
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
    '/System/Library/Fonts/Helvetica.ttc',
    'C:/Windows/Fonts/arialbd.ttf',
)


def safe_url(url, allow_http=False):
    try:
        if not isinstance(url, str) or len(url) > 1800 or re.search(r'[\s\\\x00-\x1f]', url):
            return False
        loc = parse.urlsplit(url)
        schemes = ('https', 'http') if allow_http else ('https',)
        if loc.scheme not in schemes or loc.username or loc.password:
            return False
        host = (loc.hostname or '').rstrip('.').lower()
        tld = host.rsplit('.', 1)[-1] if '.' in host else ''
        if (not host or '.' not in host or host == 'localhost'
                or not re.fullmatch(r'[a-z]{2,24}', tld)
                or any(host == suf or host.endswith(suf) for suf in PRIVATE_SUFFIXES)
                or not re.fullmatch(r'[a-z0-9.-]{3,253}', host)):
            return False
        try:
            ipaddress.ip_address(host)
            return False
        except ValueError:
            pass
        port = loc.port
        if port is not None and port not in ((80, 443) if allow_http else (443,)):
            return False
        return True
    except ValueError:
        return False


def has_proxy():
    proxies = request.getproxies()
    return bool(proxies.get('https') or proxies.get('http') or proxies.get('all'))


def _resolve_public_ips(host):
    """Resolve host via local DNS and return validated public/Fake-IP list, [] if private/blocked, None if DNS fails."""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return None
    if not infos:
        return []
    ips = []
    for info in infos:
        ip_str = info[4][0]
        ip = ipaddress.ip_address(ip_str)
        if ip.is_global or any(ip in net for net in PROXY_RANGES):
            if ip_str not in ips:
                ips.append(ip_str)
            continue
        return []
    return ips


def is_public_host(host):
    proxied = has_proxy() and not request.proxy_bypass(host)
    ips = _resolve_public_ips(host)
    if ips is None:
        # Under an active proxy, allow remote proxy DNS resolution when local DNS cannot resolve
        return proxied
    return bool(ips)


def _pinned_opener(pinned_ip):
    """Build a direct urllib opener pinned to a validated IP (eliminates TTL=0 DNS Rebinding while keeping TLS SNI)."""
    class PinnedHTTPConn(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.create_connection((pinned_ip, self.port), self.timeout, self.source_address)
            if self._tunnel_host:
                self._tunnel()

    class PinnedHTTPSConn(http.client.HTTPSConnection):
        def connect(self):
            raw_sock = socket.create_connection((pinned_ip, self.port), self.timeout, self.source_address)
            if self._tunnel_host:
                self.sock = raw_sock
                self._tunnel()
                server_hostname = self._tunnel_host
            else:
                server_hostname = self.host
            ctx = self._context if getattr(self, '_context', None) is not None else ssl.create_default_context()
            self.sock = ctx.wrap_socket(raw_sock, server_hostname=server_hostname)

    class PinnedHTTPHandler(request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(PinnedHTTPConn, req)

    class PinnedHTTPSHandler(request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(PinnedHTTPSConn, req, context=self._context)

    return request.build_opener(
        request.ProxyHandler({}), NoRedirect(),
        PinnedHTTPHandler(), PinnedHTTPSHandler(context=ssl.create_default_context()),
    )


def extract_urls(text, limit=3):
    seen, out = set(), []
    for raw in URL_RE.findall(text or ''):
        url = raw.rstrip('.,;:!?。，；：！？')
        if url and url not in seen:
            seen.add(url)
            out.append(url)
            if len(out) >= limit:
                break
    return out


class Metadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.info = {}
        self.title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'title':
            self.title = True
        if tag != 'meta':
            return
        name = str(attrs.get('property') or attrs.get('name')).lower()
        key = {'og:title': 'title', 'twitter:title': 'title',
               'og:description': 'description', 'twitter:description': 'description', 'description': 'description',
               'og:image': 'cover_url', 'twitter:image': 'cover_url', 'twitter:image:src': 'cover_url'}.get(name)
        value = (attrs.get('content') or '').strip()
        if not key or not value:
            return
        if key == 'cover_url' and len(value) > 1600:
            return
        if key == 'cover_url':
            self.info.setdefault(key, value[:1600])
        else:
            self.info[key] = value[:350]

    def handle_endtag(self, tag):
        if tag == 'title':
            self.title = False

    def handle_data(self, data):
        if self.title and data.strip():
            self.info.setdefault('title', data.strip()[:240])


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        t = data.strip()
        if t:
            self.parts.append(t)


def open_public(url, method='GET', timeout=5, allow_http=False, max_redirects=4, accept=None):
    proxy_opener = request.build_opener(NoRedirect())
    current = url
    for _ in range(max_redirects + 1):
        if not safe_url(current, allow_http=allow_http):
            raise Failure('unsafe_url')
        host = (parse.urlsplit(current).hostname or '').rstrip('.').lower()
        proxied = has_proxy() and not request.proxy_bypass(host)
        if proxied:
            if not is_public_host(host):
                raise Failure('private_host')
            opener = proxy_opener
        else:
            ips = _resolve_public_ips(host)
            if not ips:
                raise Failure('private_host')
            opener = _pinned_opener(ips[0])
        quoted = parse.quote(current, safe=":/?=&%+-_.~#@,;!*'()")
        req = request.Request(quoted, method=method, headers={
            'User-Agent': USER_AGENT,
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept': accept or 'text/html,application/xhtml+xml,image/*,*/*;q=0.8',
        })
        try:
            resp = opener.open(req, timeout=timeout)
            return resp, current
        except error.HTTPError as ex:
            if ex.code in (301, 302, 303, 307, 308):
                loc = ex.headers.get('Location', '')
                ex.close()
                if not loc:
                    raise
                current = parse.urljoin(current, loc)
                continue
            raise
    raise Failure('too_many_redirects')


def x_status_id(url):
    m = X_STATUS_RE.match((url or '').strip())
    return m.group(1) if m else None


def x_token(tweet_id):
    chars = '0123456789abcdefghijklmnopqrstuvwxyz'
    val = (int(tweet_id) / 1e15) * math.pi
    iv = int(val)
    frac = val - iv
    digits = []
    while iv > 0:
        digits.append(chars[iv % 36])
        iv //= 36
    digits.reverse()
    out = ''.join(digits)
    for _ in range(10):
        frac *= 36
        d = int(frac)
        out += chars[d]
        frac -= d
    return re.sub(r'[0.]', '', out) or '1'


def _x_variant_weight(v, url):
    br = int(v.get('bitrate') or 0) if isinstance(v, dict) else 0
    if br > 0:
        return br
    m = re.search(r'/(\d{2,4})x(\d{2,4})/', url or '')
    return (int(m.group(1)) * int(m.group(2))) if m else 0


def _extract_x_syndication_media(obj):
    """Extract cover image URL, MP4 variants, gif flag, duration, and video-hint from X syndication JSON."""
    if not isinstance(obj, dict):
        return '', [], False, 0.0, False
    for src in (obj, obj.get('quoted_tweet')):
        if not isinstance(src, dict):
            continue
        img = ''
        mp4s = []
        is_gif = False
        dur = 0.0
        has_vid = False
        photos = src.get('photos') or []
        if photos and isinstance(photos[0], dict) and photos[0].get('url'):
            img = str(photos[0]['url'])
        for item in (src.get('mediaDetails') or []):
            if not isinstance(item, dict):
                continue
            if not img and item.get('media_url_https'):
                img = str(item['media_url_https'])
            mtype = item.get('type') or ''
            if mtype in ('video', 'animated_gif'):
                has_vid = True
                if mtype == 'animated_gif':
                    is_gif = True
                vinfo = item.get('video_info') or {}
                if vinfo.get('duration_millis'):
                    dur = max(dur, float(vinfo['duration_millis']) / 1000.0)
                for v in (vinfo.get('variants') or []):
                    if isinstance(v, dict) and v.get('content_type') == 'video/mp4' and safe_url(v.get('url', ''), allow_http=False):
                        mp4s.append((_x_variant_weight(v, v['url']), v['url']))
        top_vid = src.get('video') or {}
        if isinstance(top_vid, dict) and top_vid:
            has_vid = True
            if not img and top_vid.get('poster'):
                img = str(top_vid['poster'])
            if top_vid.get('durationMs'):
                dur = max(dur, float(top_vid['durationMs']) / 1000.0)
            if top_vid.get('contentType') == 'gif':
                is_gif = True
            for v in (top_vid.get('variants') or []):
                if isinstance(v, dict):
                    ctype = v.get('type') or v.get('content_type') or ''
                    vurl = v.get('src') or v.get('url') or ''
                    if ctype == 'video/mp4' and safe_url(vurl, allow_http=False):
                        mp4s.append((_x_variant_weight(v, vurl), vurl))
        if not has_vid and any(tok in img for tok in ('/ext_tw_video_thumb/', '/amplify_video_thumb/', '/tweet_video_thumb/')):
            has_vid = True
        if img or mp4s or has_vid:
            return img, mp4s, is_gif, dur, has_vid
    return '', [], False, 0.0, False


def _fetch_fxtwitter(tid):
    """Read-only public JSON fallback via api.fxtwitter.com when X syndication omits video variants or fails."""
    try:
        fx_url = 'https://api.fxtwitter.com/status/%s' % tid
        resp, _ = open_public(fx_url, timeout=5, allow_http=False, max_redirects=2, accept='application/json')
        with resp:
            data = json.loads(resp.read(262144).decode('utf-8', 'replace'))
        tweet = data.get('tweet') if isinstance(data, dict) else None
        if not isinstance(tweet, dict):
            return None
        author = tweet.get('author') or {}
        name = (author.get('name') or '').strip()
        handle = (author.get('screen_name') or '').strip()
        title = ('%s (@%s)' % (name, handle)).strip() if (name and handle) else (name or ('@' + handle if handle else 'X'))
        text = (tweet.get('text') or '').strip()
        img, mp4s, is_gif, dur = '', [], False, 0.0
        for src in (tweet, tweet.get('quote')):
            if not isinstance(src, dict):
                continue
            media = src.get('media') or {}
            if not isinstance(media, dict):
                continue
            for p in (media.get('photos') or []):
                if isinstance(p, dict) and p.get('url') and not img:
                    img = str(p['url'])
            for v in (media.get('videos') or []):
                if not isinstance(v, dict):
                    continue
                if not img and v.get('thumbnail_url'):
                    img = str(v['thumbnail_url'])
                if v.get('type') == 'gif':
                    is_gif = True
                if v.get('duration'):
                    try:
                        dur = max(dur, float(v['duration']))
                    except Exception:
                        pass
                for vr in (v.get('variants') or []):
                    if isinstance(vr, dict) and (vr.get('content_type') or '') == 'video/mp4' and safe_url(vr.get('url', ''), allow_http=False):
                        mp4s.append((_x_variant_weight(vr, vr['url']), vr['url']))
                if safe_url(v.get('url', ''), allow_http=False):
                    mp4s.append((_x_variant_weight(v, v['url']), v['url']))
            if img or mp4s:
                break
        return dict(title=title[:240], description=text[:350], cover_url=img, mp4s=mp4s, is_gif=is_gif, duration=dur)
    except Exception:
        return None


def _order_mp4_variants(mp4s, prefer_mid=False):
    dedup = {}
    for w, u in (mp4s or []):
        if u not in dedup or w > dedup[u]:
            dedup[u] = w
    items = [(w, u) for u, w in dedup.items()]
    if not items:
        return []
    if prefer_mid:
        # Prefer compact 480p-720p (~600-900kbps) for fast inbound preview downloads, fallback smaller then larger
        items.sort(key=lambda x: (abs((x[0] or 500000) - 700000), x[0]))
    else:
        # Prefer crispest quality first, falling back to smaller variants if >20 MiB
        items.sort(key=lambda x: x[0], reverse=True)
    return [u for _, u in items]


def _download_x_video_bytes(mp4s, prefer_mid=False, timeout=14):
    for cand in _order_mp4_variants(mp4s, prefer_mid=prefer_mid)[:3]:
        try:
            resp, _ = open_public(cand, method='GET', timeout=timeout, allow_http=False, max_redirects=3,
                                  accept='video/mp4,*/*;q=0.8')
            with resp:
                data = resp.read(VIDEO_LIMIT + 1)
            if data and len(data) <= VIDEO_LIMIT and data[4:8] == b'ftyp':
                return data
        except Exception:
            continue
    return None


def x_preview(url, folder=None, mid=None):
    tid = x_status_id(url)
    if not tid:
        return None
    info = {}
    img, mp4s, is_gif, dur, has_vid_hint = '', [], False, 0.0, False
    # 1. Official X syndication endpoint (author, text, photos, and video/gif MP4 variants)
    try:
        syn_url = 'https://cdn.syndication.twimg.com/tweet-result?id=%s&lang=zh&token=%s' % (tid, x_token(tid))
        resp, _ = open_public(syn_url, timeout=5, allow_http=False, max_redirects=2, accept='application/json')
        with resp:
            data = json.loads(resp.read(262144).decode('utf-8', 'replace'))
        if isinstance(data, dict) and (data.get('text') or data.get('user')):
            user = data.get('user') or {}
            name = (user.get('name') or '').strip()
            handle = (user.get('screen_name') or '').strip()
            title = ('%s (@%s)' % (name, handle)).strip() if (name and handle) else (name or ('@' + handle if handle else 'X'))
            info['title'] = title[:240]
            text = (data.get('text') or '').strip()
            if text:
                info['description'] = text[:350]
            img, mp4s, is_gif, dur, has_vid_hint = _extract_x_syndication_media(data)
    except Exception:
        pass
    # 2. Public JSON fallback via api.fxtwitter.com when syndication failed, omitted media, or returned a video thumb without MP4 variants
    if not info or (not img and not mp4s) or (has_vid_hint and not mp4s):
        fx = _fetch_fxtwitter(tid)
        if fx:
            if not info.get('title') and fx.get('title'):
                info['title'] = fx['title']
            if not info.get('description') and fx.get('description'):
                info['description'] = fx['description']
            if not img and fx.get('cover_url'):
                img = fx['cover_url']
            if not mp4s and fx.get('mp4s'):
                mp4s = fx['mp4s']
                is_gif = fx.get('is_gif', False)
                dur = fx.get('duration', 0.0)
    if info:
        if img.startswith('https://') and len(img) <= 1600:
            info['cover_url'] = img
            cover(info, folder, mid)
        if mp4s:
            info['has_video'] = True
            if is_gif:
                info['video_mute'] = True
            if dur > 0:
                info['duration'] = int(round(dur))
            if folder is not None and mid is not None:
                vdata = _download_x_video_bytes(mp4s, prefer_mid=True, timeout=12)
                if vdata:
                    vpath = folder / ('in-xvid-' + str(int(mid)) + '.mp4')
                    tmp = vpath.with_suffix('.part')
                    tmp.write_bytes(vdata)
                    tmp.replace(vpath)
                    info['local_video'] = str(vpath)
                    sheet = extract_video_sheet(vpath, folder / ('in-xvid-' + str(int(mid)) + '-sheet.jpg'), info.get('duration', 0))
                    if sheet:
                        info['local_sheet'] = sheet
        return {'status': 'public_metadata_only', 'final_url': url, **info}
    # 3. Official X oEmbed fallback (returns author and tweet text)
    try:
        oem_url = 'https://publish.x.com/oembed?url=%s&omit_script=true' % parse.quote(url, safe='')
        resp, _ = open_public(oem_url, timeout=5, allow_http=False, max_redirects=2, accept='application/json')
        with resp:
            data = json.loads(resp.read(131072).decode('utf-8', 'replace'))
        if isinstance(data, dict) and (data.get('author_name') or data.get('html')):
            info = {'title': str(data.get('author_name') or 'X')[:240]}
            if data.get('html'):
                pt = PlainText()
                pt.feed(str(data['html']))
                body = ' '.join(pt.parts).strip()
                if body:
                    info['description'] = body[:350]
            return {'status': 'public_metadata_only', 'final_url': url, **info}
    except Exception:
        pass
    return None


def cover(info, folder, mid):
    url = info.get('cover_url', '')
    if not url or folder is None:
        return
    try:
        resp, _ = open_public(url, timeout=5, allow_http=False, max_redirects=2)
        with resp:
            data = resp.read(2097153)
        ext = extension(data)
        if ext in ('.jpg', '.png', '.webp') and len(data) <= 2097152:
            dest = folder / ('in-cover-' + str(int(mid)) + ext)
            tmp = dest.with_suffix('.part')
            tmp.write_bytes(data)
            tmp.replace(dest)
            info['local_cover'] = str(dest)
    except Exception:
        pass


def preview(url, folder=None, mid=None):
    # Only opt-in public sites. No cookies, private hosts, embedded resources or JS.
    if not safe_url(url):
        return {'status': 'link_only'}
    if x_status_id(url):
        xp = x_preview(url, folder, mid)
        if xp:
            return xp
    try:
        resp, final_url = open_public(url, timeout=5, allow_http=False, max_redirects=4)
        with resp:
            if resp.headers.get_content_type() != 'text/html':
                return {'status': 'non_html', 'final_url': final_url}
            p = Metadata()
            p.feed(resp.read(256 * 1024).decode('utf-8', 'replace'))
            if p.info.get('cover_url'):
                c = parse.urljoin(final_url, p.info['cover_url'])
                if c.startswith('https://') and len(c) <= 1600:
                    p.info['cover_url'] = c
                else:
                    p.info.pop('cover_url', None)
            if p.info:
                cover(p.info, folder, mid)
                return {'status': 'public_metadata_only', 'final_url': final_url, **p.info}
    except Exception:
        pass
    return {'status': 'unavailable'}


def check_link(url):
    if not safe_url(url, allow_http=True):
        return {'url': url, 'ok': False, 'reason': 'invalid_or_private_url'}
    if x_status_id(url):
        xp = x_preview(url)
        if xp:
            res = {'url': url, 'ok': True, 'http_status': 200, 'final_url': url, 'reason': 'ok'}
            if xp.get('title'):
                res['title'] = xp['title']
            return res
    for method in ('HEAD', 'GET'):
        try:
            resp, final_url = open_public(url, method=method, timeout=5, allow_http=True, max_redirects=4)
            with resp:
                code = getattr(resp, 'status', 200)
                info = {'url': url, 'ok': True, 'http_status': code, 'final_url': final_url, 'reason': 'ok'}
                if method == 'GET' and resp.headers.get_content_type() == 'text/html':
                    p = Metadata()
                    p.feed(resp.read(65536).decode('utf-8', 'replace'))
                    if p.info.get('title'):
                        info['title'] = p.info['title']
                return info
        except error.HTTPError as ex:
            code = ex.code
            ex.close()
            if method == 'HEAD' and code in (400, 403, 405, 501):
                continue
            if code in (404, 410):
                reason = 'not_found'
            elif code in (401, 403, 412, 418, 429):
                reason = 'anti_bot_or_login'
            elif 500 <= code < 600:
                reason = 'server_error'
            else:
                reason = 'http_error'
            return {'url': url, 'ok': False, 'http_status': code, 'reason': reason}
        except Failure as ex:
            return {'url': url, 'ok': False, 'reason': str(ex.code)}
        except Exception:
            return {'url': url, 'ok': False, 'reason': 'unreachable'}
    return {'url': url, 'ok': False, 'reason': 'unreachable'}


def check_links(urls):
    unique = []
    for u in urls:
        if isinstance(u, str) and u.strip() and u.strip() not in unique:
            unique.append(u.strip())
        if len(unique) >= 3:
            break
    if not unique:
        return []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(3, len(unique))) as pool:
        return list(pool.map(check_link, unique))


def fetch_photo(url):
    if not safe_url(url, allow_http=False):
        raise Failure('photo_url_invalid')
    if x_status_id(url):
        xp = x_preview(url)
        if xp and xp.get('cover_url'):
            url = xp['cover_url']
    try:
        resp, final_url = open_public(url, method='GET', timeout=8, allow_http=False, max_redirects=4)
        with resp:
            ct = resp.headers.get_content_type()
            data = resp.read(LIMIT + 1)
    except Failure:
        raise
    except Exception:
        raise Failure('photo_fetch_failed') from None
    ext = extension(data) if data and len(data) <= LIMIT else ''
    if ext not in ('.jpg', '.png', '.webp') and ct == 'text/html' and data:
        p = Metadata()
        p.feed(data[:262144].decode('utf-8', 'replace'))
        img_url = parse.urljoin(final_url, p.info.get('cover_url', '')) if p.info.get('cover_url') else ''
        if not safe_url(img_url, allow_http=False):
            raise Failure('photo_format')
        try:
            resp2, _ = open_public(img_url, method='GET', timeout=8, allow_http=False, max_redirects=3)
            with resp2:
                data = resp2.read(LIMIT + 1)
        except Failure:
            raise
        except Exception:
            raise Failure('photo_fetch_failed') from None
        ext = extension(data) if data and len(data) <= LIMIT else ''
    if not data or len(data) > LIMIT:
        raise Failure('photo_size')
    if ext not in ('.jpg', '.png', '.webp'):
        raise Failure('photo_format')
    return ext, data


class AnimMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.videos = []
        self.images = []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == 'meta':
            name = str(d.get('property') or d.get('name') or '').lower()
            val = (d.get('content') or '').strip()
            if not val or len(val) > 1600:
                return
            if name in ('og:video:secure_url', 'og:video', 'og:video:url', 'twitter:player:stream'):
                self.videos.append(val)
            elif name in ('og:image:secure_url', 'og:image', 'twitter:image', 'twitter:image:src'):
                self.images.append(val)
        elif tag in ('video', 'source'):
            val = (d.get('src') or '').strip()
            if val and len(val) <= 1600:
                self.videos.append(val)
        elif tag == 'link' and str(d.get('rel') or '').lower() == 'image_src':
            val = (d.get('href') or '').strip()
            if val and len(val) <= 1600:
                self.images.append(val)


TENOR_GIPHY_RE = re.compile(
    r'https://(?:media\d*|c|i)\.(?:tenor|giphy)\.com/[^"\'\s<>\\]+\.(?:mp4|gif|webp)(?:\?[^"\'\s<>\\]*)?',
    re.I,
)


def is_animated_webp(data):
    if not (isinstance(data, (bytes, bytearray)) and data.startswith(b'RIFF') and data[8:12] == b'WEBP'):
        return False
    if data[12:16] == b'VP8X' and len(data) > 20 and (data[20] & 0x02):
        return True
    head = data[:4096]
    return b'ANIM' in head or b'ANMF' in head


def normalize_animation(data):
    """Accept native .gif/.mp4, or auto-convert .webm / animated .webp into Telegram-native .mp4/.gif."""
    if not data or len(data) > VIDEO_LIMIT:
        raise Failure('gif_size')
    if data[4:8] == b'ftyp':
        return '.mp4', data
    ext = extension(data)
    if ext == '.gif':
        return '.gif', data
    is_anim_webp = (ext == '.webp' and is_animated_webp(data))
    if ext == '.webm' or is_anim_webp:
        if shutil.which('ffmpeg'):
            with tempfile.TemporaryDirectory() as td:
                src = Path(td) / ('in' + ext)
                src.write_bytes(data)
                mp4 = Path(td) / 'out.mp4'
                cmd_mp4 = [
                    'ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src),
                    '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
                    '-vf', 'scale=trunc(iw/2)*2:trunc(ih/2)*2', str(mp4),
                ]
                try:
                    res = subprocess.run(cmd_mp4, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=25)
                    if res.returncode == 0 and mp4.is_file():
                        out = mp4.read_bytes()
                        if out[4:8] == b'ftyp' and 0 < len(out) <= VIDEO_LIMIT:
                            return '.mp4', out
                except Exception:
                    pass
                gif = Path(td) / 'out.gif'
                cmd_gif = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src), '-an', str(gif)]
                try:
                    res2 = subprocess.run(cmd_gif, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=25)
                    if res2.returncode == 0 and gif.is_file():
                        out2 = gif.read_bytes()
                        if extension(out2) == '.gif' and 0 < len(out2) <= VIDEO_LIMIT:
                            return '.gif', out2
                except Exception:
                    pass
        if is_anim_webp:
            try:
                from PIL import Image  # type: ignore
                Image.MAX_IMAGE_PIXELS = MAX_DECODE_PIXELS
                with Image.open(io.BytesIO(data)) as im:
                    if (getattr(im, 'is_animated', False) and 1 < getattr(im, 'n_frames', 1) <= 180
                            and im.width * im.height <= 4_000_000):
                        buf = io.BytesIO()
                        im.save(buf, format='GIF', save_all=True, loop=0)
                        out = buf.getvalue()
                        if extension(out) == '.gif' and 0 < len(out) <= VIDEO_LIMIT:
                            return '.gif', out
            except Exception:
                pass
    raise Failure('gif_format')


def fetch_video(url):
    """Fetch a public HTTPS video (X/Twitter status video or direct MP4/WebM URL), <=20 MiB."""
    if not safe_url(url, allow_http=False):
        raise Failure('video_url_invalid')
    tid = x_status_id(url)
    if tid:
        mp4s = []
        try:
            syn_url = 'https://cdn.syndication.twimg.com/tweet-result?id=%s&lang=zh&token=%s' % (tid, x_token(tid))
            resp, _ = open_public(syn_url, timeout=6, allow_http=False, max_redirects=2, accept='application/json')
            with resp:
                obj = json.loads(resp.read(262144).decode('utf-8', 'replace'))
            _, mp4s, _, _, _ = _extract_x_syndication_media(obj)
        except Exception:
            pass
        if not mp4s:
            fx = _fetch_fxtwitter(tid)
            if fx and fx.get('mp4s'):
                mp4s = fx['mp4s']
        if not mp4s:
            raise Failure('video_not_found')
        data = _download_x_video_bytes(mp4s, prefer_mid=False, timeout=16)
        if not data:
            raise Failure('video_size')
        return '.mp4', data
    try:
        resp, _ = open_public(url, method='GET', timeout=16, allow_http=False, max_redirects=4,
                              accept='video/mp4,video/webm,*/*;q=0.8')
        with resp:
            data = resp.read(VIDEO_LIMIT + 1)
    except Failure:
        raise
    except Exception:
        raise Failure('video_fetch_failed') from None
    if not data or len(data) > VIDEO_LIMIT:
        raise Failure('video_size')
    ext = '.mp4' if data[4:8] == b'ftyp' else extension(data)
    if ext not in ('.mp4', '.webm'):
        raise Failure('video_format')
    return ext, data


def fetch_animation(url):
    """Fetch a public HTTPS animation (GIF/MP4/WebM/animated WebP, Tenor/Giphy/X pages), <=20 MiB."""
    if not safe_url(url, allow_http=False):
        raise Failure('gif_url_invalid')
    tid = x_status_id(url)
    if tid:
        mp4s = []
        try:
            syn_url = 'https://cdn.syndication.twimg.com/tweet-result?id=%s&lang=zh&token=%s' % (tid, x_token(tid))
            resp, _ = open_public(syn_url, timeout=6, allow_http=False, max_redirects=2, accept='application/json')
            with resp:
                obj = json.loads(resp.read(262144).decode('utf-8', 'replace'))
            _, mp4s, _, _, _ = _extract_x_syndication_media(obj)
        except Exception:
            pass
        if not mp4s:
            fx = _fetch_fxtwitter(tid)
            if fx and fx.get('mp4s'):
                mp4s = fx['mp4s']
        if mp4s:
            xdata = _download_x_video_bytes(mp4s, prefer_mid=False, timeout=14)
            if xdata:
                return '.mp4', xdata
            raise Failure('gif_size')
    anim_accept = 'image/gif,video/mp4,video/webm,image/webp,*/*;q=0.8'
    try:
        resp, final_url = open_public(url, method='GET', timeout=12, allow_http=False, max_redirects=4, accept=anim_accept)
        with resp:
            ct = resp.headers.get_content_type()
            data = resp.read(VIDEO_LIMIT + 1)
    except Failure:
        raise
    except Exception:
        raise Failure('gif_fetch_failed') from None
    if not data or len(data) > VIDEO_LIMIT:
        raise Failure('gif_size')
    try:
        return normalize_animation(data)
    except Failure as ex:
        if ex.code != 'gif_format':
            raise
    head_l = data[:64].lstrip().lower()
    if ct == 'text/html' or head_l.startswith((b'<!doctype', b'<html', b'<head')):
        html_txt = data[:262144].decode('utf-8', 'replace')
        p = AnimMetadata()
        try:
            p.feed(html_txt)
        except Exception:
            pass
        cdn_hits = TENOR_GIPHY_RE.findall(html_txt)
        raw_cands = p.videos + [u for u in p.images if '.gif' in u.lower()] + cdn_hits + p.images
        tried = {url, final_url}
        cands = []
        for raw_u in raw_cands:
            u = parse.urljoin(final_url, raw_u)
            if u not in tried and safe_url(u, allow_http=False):
                tried.add(u)
                cands.append(u)
            if len(cands) >= 4:
                break
        for cand in cands:
            try:
                resp2, _ = open_public(cand, method='GET', timeout=12, allow_http=False, max_redirects=3, accept=anim_accept)
                with resp2:
                    d2 = resp2.read(VIDEO_LIMIT + 1)
                if d2 and len(d2) <= VIDEO_LIMIT:
                    return normalize_animation(d2)
            except Exception:
                continue
    raise Failure('gif_format')


def clean_filename(name):
    if not isinstance(name, str):
        return ''
    base = Path(name.replace('\\', '/')).name
    base = re.sub(r'[\x00-\x1f\x7f]', '', base).strip()
    return base[:80]


def doc_extension(data, file_name=''):
    ext = extension(data)
    if ext in ('.jpg', '.png', '.webp', '.ogg', '.mp3', '.m4a', '.wav', '.flac', '.webm'):
        return ext
    if data.startswith(b'%PDF-'):
        return '.pdf'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return '.gif'
    hint = Path(clean_filename(file_name)).suffix.lower()
    if data.startswith(b'PK\x03\x04'):
        return hint if hint in ('.zip', '.docx', '.xlsx', '.pptx') else '.zip'
    if data[4:8] == b'ftyp':
        return '.mp4' if hint == '.mp4' else '.m4a'
    if hint in ('.txt', '.md', '.json', '.csv', '.log', '.yaml', '.yml', '.xml', '.html', '.htm'):
        if b'\x00' not in data:
            try:
                data.decode('utf-8')
                return hint
            except UnicodeDecodeError:
                pass
    return ''


def attachment(m):
    if m.get('sticker'):
        return 'sticker', m['sticker']
    if m.get('photo'):
        items = [x for x in m['photo'] if x.get('file_size', 0) <= LIMIT]
        return 'photo', max(items or m['photo'], key=lambda x: x['width'] * x['height'])
    for key in ('voice', 'audio', 'video', 'video_note', 'animation', 'document'):
        item = m.get(key, {})
        if item:
            if key in ('video_note', 'animation'):
                return 'video', item
            if key == 'document':
                if item.get('mime_type') in ('image/jpeg', 'image/png', 'image/webp'):
                    return 'photo', item
                return 'document', item
            return key, item


def image_dimensions(data):
    if not isinstance(data, (bytes, bytearray)) or len(data) < 12:
        return 0, 0
    if len(data) >= 24 and data[:8] == b'\x89PNG\r\n\x1a\n' and data[12:16] == b'IHDR':
        w, h = struct.unpack('>II', data[16:24])
        return (w, h) if 0 < w <= 16384 and 0 < h <= 16384 else (0, 0)
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        chunk = data[12:16]
        if chunk == b'VP8X' and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], 'little')
            h = 1 + int.from_bytes(data[27:30], 'little')
            return (w, h) if 0 < w <= 16384 and 0 < h <= 16384 else (0, 0)
        if chunk == b'VP8L' and len(data) >= 25 and data[20] == 0x2f:
            bits = int.from_bytes(data[21:25], 'little')
            w = (bits & 0x3FFF) + 1
            h = ((bits >> 14) & 0x3FFF) + 1
            return (w, h) if 0 < w <= 16384 and 0 < h <= 16384 else (0, 0)
        if chunk == b'VP8 ' and len(data) >= 30 and data[23:26] == b'\x9d\x01\x2a':
            w = struct.unpack('<H', data[26:28])[0] & 0x3FFF
            h = struct.unpack('<H', data[28:30])[0] & 0x3FFF
            return (w, h) if 0 < w <= 16384 and 0 < h <= 16384 else (0, 0)
        return 0, 0
    if data[:2] == b'\xff\xd8':
        i, n = 2, len(data)
        while i + 4 <= n:
            while i < n and data[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = data[i]
            i += 1
            if marker in (0xD8, 0xD9, 0xDA, 0x01) or (0xD0 <= marker <= 0xD7):
                if marker in (0xD9, 0xDA):
                    break
                continue
            if i + 2 > n:
                break
            seg = struct.unpack('>H', data[i:i + 2])[0]
            if seg < 2 or i + seg > n:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF) and seg >= 7:
                h, w = struct.unpack('>HH', data[i + 3:i + 7])
                return (w, h) if 0 < w <= 16384 and 0 < h <= 16384 else (0, 0)
            i += seg
    return 0, 0


def find_cjk_font(ascii_only=False):
    user_fonts = Path.home() / 'workspace' / 'fonts'
    if user_fonts.is_dir() and not user_fonts.is_symlink():
        for ext in ('*.ttf', '*.otf', '*.ttc'):
            for f in sorted(user_fonts.glob(ext)):
                if f.is_file() and not f.is_symlink():
                    return f
    for cand in CJK_FONT_CANDIDATES:
        p = Path(cand)
        if p.is_file():
            return p
    if shutil.which('fc-match'):
        try:
            out = subprocess.run(['fc-match', '-f', '%{file}', ':lang=zh:weight=bold'],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5).stdout
            fp = Path(out.decode('utf-8', 'ignore').strip())
            if fp.is_file() and fp.suffix.lower() in ('.ttf', '.otf', '.ttc'):
                return fp
        except Exception:
            pass
    if ascii_only:
        for cand in ASCII_FONT_CANDIDATES:
            p = Path(cand)
            if p.is_file():
                return p
    return None


def wrap_meme_text(raw, max_units=16):
    text = re.sub(r'\s+', ' ', str(raw or '')).strip()[:40]
    if not text:
        return '', 40
    lines, cur, units = [], [], 0
    for ch in text:
        w = 2 if ord(ch) > 127 else 1
        if cur and units + w > max_units and len(lines) < 1:
            lines.append(''.join(cur).strip())
            cur, units = [ch], w
        else:
            cur.append(ch)
            units += w
    if cur:
        lines.append(''.join(cur).strip())
    widest = max(sum(2 if ord(c) > 127 else 1 for c in ln) for ln in lines)
    size = max(24, min(54, int(450 / max(1, widest * 0.54))))
    return '\n'.join(lines), size


def escape_drawtext_path(p):
    s = str(p).replace('\\', '/')
    for ch in (':', "'", ',', ';', '[', ']', '=', ' '):
        s = s.replace(ch, '\\' + ch)
    return s


def to_sticker_webp(data, crop='fit', caption_top='', caption_bottom='', caption_color='white'):
    """Convert PNG/JPG/WEBP into a Telegram static sticker (.webp, <=512x512, <=512 KiB), with optional meme text."""
    if crop not in ('fit', 'square') or caption_color not in CAPTION_COLORS:
        raise Failure('invalid_config')
    ext = extension(data)
    if ext not in ('.jpg', '.png', '.webp') or not 0 < len(data) <= LIMIT:
        raise Failure('photo_format')
    top_txt, top_sz = wrap_meme_text(caption_top)
    bot_txt, bot_sz = wrap_meme_text(caption_bottom)
    has_caption = bool(top_txt or bot_txt)
    font = None
    if has_caption:
        ascii_only = all(ord(c) < 128 for c in (top_txt + bot_txt))
        font = find_cjk_font(ascii_only=ascii_only)
        if font is None:
            raise Failure('sticker_font_missing')
    fill_hex, border_hex = CAPTION_COLORS[caption_color]
    w, h = image_dimensions(data)
    if w * h > MAX_DECODE_PIXELS:
        raise Failure('photo_format')
    if (not has_caption and ext == '.webp' and crop == 'fit'
            and len(data) <= STICKER_LIMIT and w > 0 and h > 0 and max(w, h) <= 512):
        return data, w, h
    if crop == 'square':
        tw, th = 512, 512
    elif w > 0 and h > 0:
        if w >= h:
            tw, th = 512, max(1, round(h * 512 / w))
        else:
            tw, th = max(1, round(w * 512 / h)), 512
    else:
        tw, th = 0, 0
    too_large = False
    if shutil.which('ffmpeg'):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / ('in' + ext)
            dst = Path(td) / 'out.webp'
            src.write_bytes(data)
            if crop == 'square':
                vf_parts = ["crop='min(iw,ih)':'min(iw,ih)',scale=512:512:flags=lanczos"]
            elif tw and th:
                vf_parts = ['scale=%d:%d:flags=lanczos' % (tw, th)]
            else:
                vf_parts = ['scale=512:512:force_original_aspect_ratio=decrease:flags=lanczos']
            if has_caption:
                ff_font = escape_drawtext_path(font)
                if top_txt:
                    tf = Path(td) / 'top.txt'
                    tf.write_text(top_txt, 'utf-8')
                    vf_parts.append(
                        'drawtext=fontfile=%s:textfile=%s:expansion=none:fontcolor=%s:fontsize=%d:'
                        'borderw=4:bordercolor=%s:line_spacing=6:x=(w-text_w)/2:y=14'
                        % (ff_font, escape_drawtext_path(tf), fill_hex, top_sz, border_hex)
                    )
                if bot_txt:
                    bf = Path(td) / 'bot.txt'
                    bf.write_text(bot_txt, 'utf-8')
                    vf_parts.append(
                        'drawtext=fontfile=%s:textfile=%s:expansion=none:fontcolor=%s:fontsize=%d:'
                        'borderw=4:bordercolor=%s:line_spacing=6:x=(w-text_w)/2:y=h-text_h-48'
                        % (ff_font, escape_drawtext_path(bf), fill_hex, bot_sz, border_hex)
                    )
            vf = ','.join(vf_parts)
            for q in (85, 72, 58, 45):
                cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src),
                       '-vf', vf, '-frames:v', '1', '-c:v', 'libwebp',
                       '-lossless', '0', '-quality', str(q), '-compression_level', '4', str(dst)]
                try:
                    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
                except Exception:
                    break
                if res.returncode != 0 or not dst.is_file():
                    break
                out = dst.read_bytes()
                if extension(out) == '.webp':
                    if len(out) <= STICKER_LIMIT:
                        ow, oh = image_dimensions(out)
                        return out, ow or tw, oh or th
                    too_large = True
    if not has_caption and crop == 'fit' and shutil.which('cwebp'):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / ('in' + ext)
            dst = Path(td) / 'out.webp'
            src.write_bytes(data)
            resize = ['-resize', str(tw), str(th)] if (tw and th) else ['-resize', '512', '0']
            for q in (85, 72, 58, 45):
                cmd = ['cwebp', '-quiet', '-q', str(q)] + resize + [str(src), '-o', str(dst)]
                try:
                    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
                except Exception:
                    break
                if res.returncode != 0 or not dst.is_file():
                    break
                out = dst.read_bytes()
                if extension(out) == '.webp':
                    if len(out) <= STICKER_LIMIT:
                        ow, oh = image_dimensions(out)
                        return out, ow or tw, oh or th
                    too_large = True
    try:
        from PIL import Image, ImageDraw, ImageFont  # type: ignore
        Image.MAX_IMAGE_PIXELS = MAX_DECODE_PIXELS
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > MAX_DECODE_PIXELS:
                raise Failure('photo_format')
            im = im.convert('RGBA' if im.mode in ('RGBA', 'LA', 'P') else 'RGB')
            iw, ih = im.size
            if crop == 'square':
                side = min(iw, ih)
                left, top = (iw - side) // 2, (ih - side) // 2
                im = im.crop((left, top, left + side, top + side))
                target = (512, 512)
            else:
                target = (512, max(1, round(ih * 512 / iw))) if iw >= ih else (max(1, round(iw * 512 / ih)), 512)
            resample = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS')
            im = im.resize(target, resample)
            if has_caption:
                draw = ImageDraw.Draw(im)
                if top_txt:
                    fnt = ImageFont.truetype(str(font), top_sz)
                    bbox = draw.multiline_textbbox((0, 0), top_txt, font=fnt, spacing=6, stroke_width=4, align='center')
                    tx = max(8, (target[0] - (bbox[2] - bbox[0])) // 2)
                    draw.multiline_text((tx, 14), top_txt, font=fnt, fill=fill_hex,
                                        stroke_width=4, stroke_fill=border_hex, spacing=6, align='center')
                if bot_txt:
                    fnt = ImageFont.truetype(str(font), bot_sz)
                    bbox = draw.multiline_textbbox((0, 0), bot_txt, font=fnt, spacing=6, stroke_width=4, align='center')
                    tx = max(8, (target[0] - (bbox[2] - bbox[0])) // 2)
                    ty = max(14, target[1] - (bbox[3] - bbox[1]) - 48)
                    draw.multiline_text((tx, ty), bot_txt, font=fnt, fill=fill_hex,
                                        stroke_width=4, stroke_fill=border_hex, spacing=6, align='center')
            for q in (85, 72, 58, 45):
                buf = io.BytesIO()
                im.save(buf, format='WEBP', quality=q, method=4)
                out = buf.getvalue()
                if extension(out) == '.webp':
                    if len(out) <= STICKER_LIMIT:
                        return out, target[0], target[1]
                    too_large = True
    except Exception:
        pass
    raise Failure('sticker_too_large' if too_large else ('sticker_text_unavailable' if has_caption else 'sticker_convert_unavailable'))


def extension(data):
    if data.startswith(b'\xff\xd8\xff'): return '.jpg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'): return '.png'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP': return '.webp'
    if data.startswith(b'RIFF') and data[8:12] == b'WAVE': return '.wav'
    if data.startswith(b'OggS'): return '.ogg'
    if data.startswith(b'fLaC'): return '.flac'
    if data.startswith(b'\x1a\x45\xdf\xa3'): return '.webm'
    if data.startswith((b'GIF87a', b'GIF89a')): return '.gif'
    if data.startswith(b'ID3') or data.startswith((b'\xff\xfb', b'\xff\xf3', b'\xff\xf2')): return '.mp3'
    if data[4:8] == b'ftyp': return '.m4a'
    return ''


def probe_video_duration(video_path):
    if not shutil.which('ffprobe'):
        return 0.0
    try:
        out = subprocess.run(
            ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
             '-of', 'default=noprint_wrappers=1:nokey=1', str(video_path)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6,
        ).stdout.decode('utf-8', 'ignore').strip()
        val = float(out)
        return val if val > 0 and not math.isnan(val) and not math.isinf(val) else 0.0
    except Exception:
        return 0.0


def extract_video_sheet(video_path, dest_path, duration=0, start=0.0, end=0.0, count=0):
    """Build a readable JPG storyboard grid (4-6 keyframes) from a video using ffmpeg."""
    if not shutil.which('ffmpeg'):
        return None
    video_path, dest_path = Path(video_path), Path(dest_path)
    dur = float(duration or 0) or probe_video_duration(video_path)
    seg_start = max(0.0, float(start or 0))
    if end and end > seg_start:
        span = min(float(end) - seg_start, 180.0)
    elif dur > seg_start:
        span = min(dur - seg_start, 180.0)
    else:
        span = 0.0
    n = int(count) if count else (6 if span >= 5.0 else 4)
    n = max(1, min(n, 8))
    cols, rows = {1: (1, 1), 2: (2, 1), 3: (3, 1), 4: (2, 2),
                  5: (3, 2), 6: (3, 2), 7: (4, 2), 8: (4, 2)}[n]
    rate = max(0.02, n / max(span, 0.4)) if span > 0 else 1.0
    tmp = dest_path.with_name(dest_path.stem + '.tmp.jpg')
    vf = (
        'fps=%.4f,scale=480:480:force_original_aspect_ratio=decrease,'
        'pad=ceil(iw/2)*2:ceil(ih/2)*2,'
        'tile=%dx%d:padding=4:margin=4:color=black,format=yuvj420p'
        % (rate, cols, rows)
    )
    base = ['ffmpeg', '-nostdin', '-v', 'error', '-y']
    if seg_start > 0:
        base += ['-ss', '%.2f' % seg_start]
    base += ['-t', '%.2f' % (span if span > 0 else 180.0), '-i', str(video_path)]
    try:
        res = subprocess.run(base + ['-vf', vf, '-frames:v', '1', '-q:v', '4', str(tmp)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=18)
        if res.returncode != 0 or not tmp.is_file() or not tmp.read_bytes().startswith(b'\xff\xd8\xff'):
            tmp.unlink(missing_ok=True)
            # Single-frame fallback for edge-case/1-frame clips
            fb = base + ['-vf', 'scale=720:720:force_original_aspect_ratio=decrease,format=yuvj420p',
                         '-frames:v', '1', '-q:v', '4', str(tmp)]
            res2 = subprocess.run(fb, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
            if res2.returncode != 0 or not tmp.is_file():
                tmp.unlink(missing_ok=True)
                return None
        data = tmp.read_bytes()
        if not data.startswith(b'\xff\xd8\xff') or not 0 < len(data) <= 4 * MB:
            tmp.unlink(missing_ok=True)
            return None
        tmp.replace(dest_path)
        return str(dest_path)
    except Exception:
        tmp.unlink(missing_ok=True)
        return None


def extract_video_frames(video_path, folder, prefix, duration=0, start=0.0, end=0.0, count=4, mode='sheet'):
    if not shutil.which('ffmpeg'):
        raise Failure('missing_ffmpeg')
    if mode not in ('sheet', 'frames'):
        raise Failure('invalid_config')
    try:
        seg_start = float(start or 0)
        seg_end = float(end or 0)
        n = int(count)
    except Exception:
        raise Failure('invalid_config') from None
    if seg_start < 0 or (seg_end and seg_end <= seg_start) or not 1 <= n <= 8:
        raise Failure('invalid_config')
    video_path, folder = Path(video_path), Path(folder)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    dur = float(duration or 0) or probe_video_duration(video_path)
    if mode == 'sheet':
        dest = folder / (prefix + '-sheet.jpg')
        sheet = extract_video_sheet(video_path, dest, duration=dur, start=seg_start, end=seg_end, count=n)
        if not sheet:
            raise Failure('video_extract_failed')
        return dict(status='ok', duration=round(dur, 2), sheet=sheet, count=n)
    span = min(seg_end - seg_start, 180.0) if seg_end > seg_start else (min(dur - seg_start, 180.0) if dur > seg_start else 0.0)
    rate = max(0.02, n / max(span, 0.4)) if span > 0 else 1.0
    pattern = str(folder / (prefix + '-%02d.jpg'))
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y']
    if seg_start > 0:
        cmd += ['-ss', '%.2f' % seg_start]
    cmd += ['-t', '%.2f' % (span if span > 0 else 180.0), '-i', str(video_path),
            '-vf', 'fps=%.4f,scale=720:720:force_original_aspect_ratio=decrease,format=yuvj420p' % rate,
            '-frames:v', str(n), '-q:v', '3', pattern]
    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    except Exception:
        raise Failure('video_extract_failed') from None
    if res.returncode != 0:
        raise Failure('video_extract_failed')
    frames = []
    for f in sorted(folder.glob(prefix + '-*.jpg')):
        if f.is_file() and f.read_bytes()[:3] == b'\xff\xd8\xff':
            frames.append(str(f))
    if not frames:
        raise Failure('video_extract_failed')
    return dict(status='ok', duration=round(dur, 2), frames=frames, count=len(frames))


def extract_video_audio(video_path, dest_ogg):
    """Best-effort extract mono Opus audio (<=90s) from a video for STT; returns None if silent/no audio."""
    if not shutil.which('ffmpeg'):
        return None
    dest_ogg = Path(dest_ogg)
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-t', '90', '-i', str(video_path),
           '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'libopus', '-b:a', '32k', str(dest_ogg)]
    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=18)
        if res.returncode != 0 or not dest_ogg.is_file():
            return None
        data = dest_ogg.read_bytes()
        if data.startswith(b'OggS') and 0 < len(data) <= LIMIT:
            return dest_ogg
    except Exception:
        pass
    dest_ogg.unlink(missing_ok=True)
    return None


def download_thumb(api, folder, mid, fid, size):
    if size > 2 * MB:
        return None
    try:
        data = api.download(fid, 2 * MB)
        ext = extension(data)
        if ext not in ('.jpg', '.png', '.webp'):
            return None
        dest = folder / ('in-' + str(int(mid)) + '-thumb' + ext)
        tmp = dest.with_suffix('.part')
        tmp.write_bytes(data)
        tmp.replace(dest)
        return str(dest)
    except Exception:
        return None


def download(api, folder, row, file_id, size):
    cap = VIDEO_LIMIT if row['kind'] == 'video' else LIMIT
    if size > cap:
        return 'too_large'
    try:
        data = api.download(file_id, cap)
        if row['kind'] == 'document':
            suffix = doc_extension(data, row.get('file_name', ''))
            if not suffix or suffix not in DOC_EXTS | {'.jpg', '.png', '.webp', '.ogg', '.mp3', '.m4a'}:
                return 'unsupported'
        elif row['kind'] == 'sticker':
            suffix = extension(data)
            if suffix not in ('.webp', '.png', '.jpg', '.webm'):
                return 'unsupported'
        elif row['kind'] == 'video':
            if data[4:8] == b'ftyp':
                suffix = '.mp4'
            else:
                suffix = extension(data)
            if suffix not in ('.mp4', '.webm', '.gif'):
                return 'unsupported'
        else:
            suffix = extension(data)
            if not suffix or (suffix in ('.png', '.jpg', '.webp')) != (row['kind'] == 'photo'):
                return 'unsupported'
            if row['kind'] in ('voice', 'audio') and suffix not in ('.ogg', '.mp3', '.m4a', '.wav', '.flac'):
                return 'unsupported'
        path = folder / ('in-' + str(int(row['id'])) + suffix)
        tmp = path.with_suffix('.part')
        tmp.write_bytes(data)
        tmp.replace(path)
        return str(path)
    except Exception:
        return 'unavailable'


def prune(folder):
    items = []
    for f in folder.glob('in-*'):
        try:
            if f.is_file():
                items.append((f.stat().st_mtime, f))
        except OSError:
            continue
    items.sort(key=lambda x: x[0], reverse=True)
    cutoff = time.time() - 1800
    for i, (mt, f) in enumerate(items):
        if i >= 48 or mt < cutoff:
            try:
                f.unlink(missing_ok=True)
            except OSError:
                pass


def enrich(api, folder, rows, previews, root=None):
    prune(folder)
    jobs = []
    thumbs = {}
    stt_ready = bool(root and (root / 'stt.json').is_file())
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        count, links = 0, 0
        for row in reversed(rows):
            if '_thumb' in row:
                thumbs[row['id']] = row.pop('_thumb')
            if '_file' in row:
                fid, size = row.pop('_file')
                count += 1
                if count <= 6:
                    jobs.append((row, 'local', pool.submit(download, api, folder, row, fid, size)))
                else:
                    row['local'] = 'batch_limit'
            if previews and links < 2:
                url = next((u for u in row.get('links', []) if safe_url(u)), None)
                if url:
                    links += 1
                    jobs.append((row, 'preview', pool.submit(preview, url, folder, row['id'])))
        for row, key, future in jobs:
            try:
                row[key] = future.result()
            except Exception:
                row[key] = 'unavailable'
        # Auto-extract readable storyboard sheets for videos / GIFs / video stickers, or thumbnail fallback if >20 MiB
        vjobs = []
        for row in rows:
            local = row.get('local', '')
            is_vid_file = bool(local and Path(local).is_file() and (
                row.get('kind') == 'video'
                or (row.get('kind') == 'sticker' and local.endswith('.webm'))
                or (row.get('kind') == 'document' and local.endswith(('.mp4', '.webm', '.gif')))
            ))
            if is_vid_file:
                dest = folder / ('in-' + str(int(row['id'])) + '-sheet.jpg')
                vjobs.append((row, 'local_sheet', pool.submit(
                    extract_video_sheet, Path(local), dest, row.get('duration', 0))))
            elif row.get('kind') == 'video' and row['id'] in thumbs:
                tfid, tsize = thumbs[row['id']]
                vjobs.append((row, 'local_cover', pool.submit(download_thumb, api, folder, row['id'], tfid, tsize)))
        for row, key, future in vjobs:
            try:
                val = future.result()
                if val:
                    row[key] = val
            except Exception:
                pass
        if stt_ready:
            from speech import transcribe
            def transcribe_video(vp):
                with tempfile.TemporaryDirectory() as td:
                    ogg = extract_video_audio(vp, Path(td) / 'audio.ogg')
                    if not ogg:
                        return ''
                    return transcribe(root, ogg)
            stt_jobs = []
            for row in rows:
                local = row.get('local', '')
                if local and Path(local).is_file():
                    if row.get('kind') in ('voice', 'audio'):
                        stt_jobs.append((row, None, False, pool.submit(transcribe, root, Path(local))))
                        continue
                    if row.get('kind') == 'video' and not row.get('mute'):
                        stt_jobs.append((row, None, True, pool.submit(transcribe_video, Path(local))))
                        continue
                pv = row.get('preview')
                if isinstance(pv, dict) and pv.get('local_video') and not pv.get('video_mute') and Path(pv['local_video']).is_file():
                    stt_jobs.append((row, pv, True, pool.submit(transcribe_video, Path(pv['local_video']))))
            for row, pv_target, silent_ok, future in stt_jobs:
                try:
                    text = future.result()
                    if text:
                        if pv_target is not None:
                            pv_target['transcript'] = text
                            row.setdefault('transcript', text)
                        else:
                            row['transcript'] = text
                except Failure as ex:
                    if not silent_ok:
                        row['transcript_status'] = str(ex.code)
                except Exception:
                    if not silent_ok:
                        row['transcript_status'] = 'stt_unavailable'
    prune(folder)
