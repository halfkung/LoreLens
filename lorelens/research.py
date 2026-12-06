import http.client
import ipaddress
import re
import socket
import ssl
import time
from datetime import datetime, timezone
from functools import cache
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit


USER_AGENT = 'LoreLens'
REDIRECTS = {301, 302, 303, 307, 308}
MAX_BODY = 512_000
MAX_TEXT = 40_000


def _public(address):
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or getattr(ip, 'is_site_local', False))


def source_url(value):
    value = value.strip()
    if any(char.isspace() or ord(char) < 32 for char in value) or '\\' in value:
        raise ValueError('ใส่ URL แบบ HTTP หรือ HTTPS ที่ถูกต้อง')
    parts = urlsplit(value)
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username is not None:
        raise ValueError('ใช้ URL สาธารณะแบบ HTTP หรือ HTTPS ที่ไม่มีข้อมูลล็อกอิน')
    allowed_port = 443 if parts.scheme == 'https' else 80
    if parts.port is not None and parts.port != allowed_port:
        raise ValueError('ใช้พอร์ตมาตรฐานของ HTTP หรือ HTTPS')
    host = parts.hostname.rstrip('.').lower()
    if not host or '%' in host or host == 'localhost' or host.endswith(('.localhost', '.local')):
        raise ValueError('ไม่อนุญาตที่อยู่ภายในเครื่องหรือเครือข่าย')
    try:
        ipaddress.ip_address(host)
    except ValueError:
        host = host.encode('idna').decode('ascii')
        if '.' not in host or not _domain_labels_valid(host):
            raise ValueError('ใช้ชื่อโดเมนสาธารณะ')
    else:
        if not _public(host):
            raise ValueError('ไม่อนุญาตที่อยู่ส่วนตัวหรือที่อยู่พิเศษ (private or special-use)')
        if ':' in host:
            host = f'[{host}]'
    return parts._replace(netloc=host, fragment='').geturl()


def _domain_labels_valid(host):
    return all(label and len(label) <= 63 and label[0].isalnum() and label[-1].isalnum()
               and all(char.isalnum() or char == '-' for char in label) for label in host.split('.'))


@cache
def _tls_context():
    """System trust store without expired CA certificates.

    Windows can keep expired cross-signed roots that OpenSSL may pick while building a chain,
    so a valid site fails with "certificate has expired". Certificate and hostname checks stay on.
    """
    system = ssl.create_default_context()
    now = datetime.now(timezone.utc)
    valid = []
    for details, der in zip(system.get_ca_certs(), system.get_ca_certs(binary_form=True)):
        try:
            expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(details['notAfter']), timezone.utc)
        except (KeyError, ValueError):
            continue
        if expires > now:
            valid.append(der)
    if not valid:
        return system
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_verify_locations(cadata=b''.join(valid))
    return context


def _target(parts):
    path = quote(parts.path or '/', safe='/%:@!$&\'()*+,;=-._~')
    if parts.query:
        path += '?' + quote(parts.query, safe='/%?:@!$&\'()*+,;=-._~')
    return path


def _read_url(url):
    parts = urlsplit(source_url(url))
    port = 443 if parts.scheme == 'https' else 80
    addresses = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    if not addresses or any(not _public(item[4][0]) for item in addresses):
        raise ValueError('โดเมนนี้ชี้ไปที่อยู่ส่วนตัวหรือที่อยู่พิเศษ (private or special-use)')
    address = addresses[0][4][0]
    transport = http.client.HTTPSConnection if parts.scheme == 'https' else http.client.HTTPConnection
    options = {'context': _tls_context()} if parts.scheme == 'https' else {}
    connection = transport(parts.hostname, port, timeout=8, **options)
    # Connect to the vetted address while keeping the original Host and HTTPS certificate identity.
    connection._create_connection = lambda _target, timeout, source_address: socket.create_connection(
        (address, port), timeout, source_address)
    deadline = time.monotonic() + 16
    try:
        connection.request('GET', _target(parts), headers={'User-Agent': USER_AGENT, 'Accept-Encoding': 'identity'})
        response = connection.getresponse()
        with response:
            media = response.headers.get_content_type()
            if response.status != 200:
                return response.status, media, response.getheader('Location'), ''
            if media not in ('text/plain', 'text/html', 'application/xhtml+xml'):
                raise ValueError('นำเข้าได้เฉพาะหน้าเว็บ HTML หรือข้อความสาธารณะ')
            if response.getheader('Content-Encoding', 'identity').lower() != 'identity':
                raise ValueError('หน้าเว็บใช้การบีบอัดที่ไม่รองรับ')
            body = bytearray()
            while chunk := response.read1(8192):
                body.extend(chunk)
                if time.monotonic() > deadline:
                    raise ValueError('หน้าเว็บช้าเกินไป')
                if len(body) >= MAX_BODY:
                    # Long articles: keep the opening part, which introduces the subject, and stop reading.
                    del body[MAX_BODY:]
                    break
            charset = response.headers.get_content_charset() or 'utf-8'
            try:
                return response.status, media, None, body.decode(charset, errors='replace')
            except LookupError as error:
                raise ValueError('หน้าเว็บใช้การเข้ารหัสตัวอักษรที่ไม่รู้จัก') from error
    finally:
        connection.close()


def _matches_rule(path, rule):
    anchored = rule.endswith('$')
    parts = rule.removesuffix('$').split('*')
    if len(parts) == 1:
        return path == parts[0] if anchored else path.startswith(parts[0])
    if not path.startswith(parts[0]):
        return False
    offset = len(parts[0])
    end = len(path)
    if anchored:
        last = parts.pop()
        if not path.endswith(last):
            return False
        end -= len(last)
    for part in parts[1:]:
        position = path.find(part, offset, end)
        if position < 0:
            return False
        offset = position + len(part)
    return offset <= end


def _robots_path(value):
    encoded = quote(value, safe="/%?:@!$&'()*+,;=-._~")

    def normalize(match):
        char = chr(int(match[1], 16))
        return char if char.isascii() and (char.isalnum() or char in '-._~') else match[0].upper()

    return re.sub(r'%([0-9a-fA-F]{2})', normalize, encoded)


def _robots_allows(url, policy):
    groups = []
    agents, rules = [], []
    for line in policy.splitlines():
        key, _, value = line.split('#', 1)[0].partition(':')
        key, value = key.strip().lower(), value.strip()
        if key == 'user-agent' and value:
            if rules:
                agents, rules = [], []
            if not agents:
                groups.append((agents, rules))
            agents.append(value.lower())
        elif key in ('allow', 'disallow') and agents:
            rules.append((key == 'allow', value))

    matching = [rules for agents, rules in groups if USER_AGENT.lower() in agents]
    if not matching:
        matching = [rules for agents, rules in groups if '*' in agents]
    path = _robots_path(_target(urlsplit(url)))
    applicable = [(len(rule), allowed) for rules in matching for allowed, raw_rule in rules
                  if raw_rule and _matches_rule(path, rule := _robots_path(raw_rule))]
    return max(applicable, default=(0, True))[1]


class _PageText(HTMLParser):
    # Tables and citation markers are mostly infoboxes and footnotes, not introductory prose.
    skipped = {'script', 'style', 'head', 'nav', 'footer', 'form', 'svg', 'template', 'iframe', 'noscript', 'table', 'sup'}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        if tag in self.skipped:
            self.hidden.append(tag)

    def handle_endtag(self, tag):
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def fetch_source(url):
    url = source_url(url)
    try:
        for _ in range(4):
            robots_url = urljoin(url, '/robots.txt')
            for _ in range(4):
                code, robots_media, redirect, policy = _read_url(robots_url)
                if code not in REDIRECTS or not redirect:
                    break
                robots_url = source_url(urljoin(robots_url, redirect))
            if code == 200 and robots_media == 'text/plain':
                if not _robots_allows(url, policy):
                    raise ValueError('เว็บนี้ไม่อนุญาตให้อ่านหน้านี้ตาม robots.txt (disallows)')
            elif code not in (404, 410):
                raise ValueError('อ่านนโยบายของเว็บไม่ได้ เขียนโน้ตสั้นๆ เองแทนได้')

            code, media, redirect, body = _read_url(url)
            if code == 200:
                if media != 'text/plain':
                    parser = _PageText()
                    parser.feed(body)
                    parser.close()
                    body = ' '.join(parser.parts)
                text = ' '.join(body.split())[:MAX_TEXT]
                if not text:
                    raise ValueError('ไม่พบข้อความที่อ่านได้ในหน้านี้')
                return url, text
            if code not in REDIRECTS or not redirect:
                raise ValueError(f'หน้าเว็บตอบกลับ HTTP {code}')
            url = source_url(urljoin(url, redirect))
    except (OSError, http.client.HTTPException) as error:
        raise ValueError(f'อ่านแหล่งข้อมูลไม่สำเร็จ · {error}') from error
    raise ValueError('เว็บเปลี่ยนเส้นทางหลายครั้งเกินไป')


def wikipedia_candidates(name):
    """Article URLs to try for a game, most specific first. Wikipedia's robots.txt allows /wiki/ but not its
    search API, so LoreLens looks up the article title directly instead of searching."""
    words = name.split()
    if not words:
        return []
    variants = [words]
    # "AION 2" is titled "Aion 2". Roman numerals such as XVI stay as they are.
    softened = [word.capitalize() if len(word) >= 4 and word.isalpha() and word.isupper()
                and not set(word) <= set('IVXLCDM') else word for word in words]
    if softened != words:
        variants.append(softened)
    urls = []
    for variant in variants:
        title = '_'.join(variant)
        title = quote(title[0].upper() + title[1:], safe='():,-._~!\'')
        urls += [f'https://en.wikipedia.org/wiki/{title}_(video_game)', f'https://en.wikipedia.org/wiki/{title}']
    return urls


def looks_like_game_article(text):
    head = text[:4000].casefold()
    return 'video game' in head and 'may refer to' not in head and 'may also refer to' not in head


def find_game_sources(name, fetch=fetch_source):
    """Find the game's Wikipedia article. Returns [(url, page text)]; pages that are missing, disallowed or not
    about a video game are skipped. Runs only when the user asks for it."""
    found = []
    for url in wikipedia_candidates(name):
        try:
            origin, text = fetch(url)
        except ValueError:
            continue
        if looks_like_game_article(text) and all(text[:2000] != seen[:2000] for _, seen in found):
            found.append((origin, text))
            break
    return found
