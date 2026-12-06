import http.client
import ipaddress
import re
import socket
import time
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit


USER_AGENT = 'LoreLens'
REDIRECTS = {301, 302, 303, 307, 308}
MAX_BODY = 512_000


def _public(address):
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or getattr(ip, 'is_site_local', False))


def source_url(value):
    value = value.strip()
    if any(char.isspace() or ord(char) < 32 for char in value) or '\\' in value:
        raise ValueError('Enter a valid public HTTP or HTTPS URL.')
    parts = urlsplit(value)
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username is not None:
        raise ValueError('Use a public HTTP or HTTPS URL without sign-in details.')
    allowed_port = 443 if parts.scheme == 'https' else 80
    if parts.port is not None and parts.port != allowed_port:
        raise ValueError('Use the standard HTTP or HTTPS port.')
    host = parts.hostname.rstrip('.').lower()
    if not host or '%' in host or host == 'localhost' or host.endswith(('.localhost', '.local')):
        raise ValueError('Local addresses are blocked.')
    try:
        ipaddress.ip_address(host)
    except ValueError:
        host = host.encode('idna').decode('ascii')
        if '.' not in host or not _domain_labels_valid(host):
            raise ValueError('Use a public domain name.')
    else:
        if not _public(host):
            raise ValueError('Private or special-use addresses are blocked.')
        if ':' in host:
            host = f'[{host}]'
    return parts._replace(netloc=host, fragment='').geturl()


def _domain_labels_valid(host):
    return all(label and len(label) <= 63 and label[0].isalnum() and label[-1].isalnum()
               and all(char.isalnum() or char == '-' for char in label) for label in host.split('.'))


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
        raise ValueError('The domain resolves to a private or special-use address.')
    address = addresses[0][4][0]
    transport = http.client.HTTPSConnection if parts.scheme == 'https' else http.client.HTTPConnection
    connection = transport(parts.hostname, port, timeout=8)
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
                raise ValueError('Only public text and HTML pages can be imported.')
            if response.getheader('Content-Encoding', 'identity').lower() != 'identity':
                raise ValueError('The page sent an unsupported content encoding.')
            body = bytearray()
            while chunk := response.read1(8192):
                body.extend(chunk)
                if time.monotonic() > deadline or len(body) > MAX_BODY:
                    raise ValueError('The page is too large or too slow to import.')
            charset = response.headers.get_content_charset() or 'utf-8'
            try:
                return response.status, media, None, body.decode(charset, errors='replace')
            except LookupError as error:
                raise ValueError('The page uses an unknown text encoding.') from error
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
    skipped = {'script', 'style', 'head', 'nav', 'footer', 'form', 'svg', 'template', 'iframe', 'noscript'}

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
                    raise ValueError('The source disallows this path in robots.txt.')
            elif code not in (404, 410):
                raise ValueError('The source policy could not be read. You can write a short note manually.')

            code, media, redirect, body = _read_url(url)
            if code == 200:
                if media != 'text/plain':
                    parser = _PageText()
                    parser.feed(body)
                    parser.close()
                    body = ' '.join(parser.parts)
                text = ' '.join(body.split())[:5000]
                if not text:
                    raise ValueError('No readable page text was found.')
                return url, text
            if code not in REDIRECTS or not redirect:
                raise ValueError(f'The page returned HTTP {code}.')
            url = source_url(urljoin(url, redirect))
    except (OSError, http.client.HTTPException) as error:
        raise ValueError(f'Could not read the public source. {error}') from error
    raise ValueError('The source sent too many redirects.')
