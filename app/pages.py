"""Instantanés de pages HTML publiques. Pas de cookies, proxy, scripts ou sous-ressources."""

import http.client, ipaddress, socket, ssl, time
from urllib.parse import urlsplit, urljoin, quote
from lxml import html
import certifi


def public_address(host: str) -> str:
    # L'adresse vérifiée sert directement à la connexion TLS.
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    for entry in addresses:
        addr = ipaddress.ip_address(entry[4][0])
        if (
            not addr.is_global
            or addr.is_multicast
            or addr.is_reserved
            or getattr(addr, "ipv4_mapped", None)
            or getattr(addr, "sixtofour", None)
            or addr in ipaddress.ip_network("64:ff9b::/96")
        ):
            raise ValueError("Adresse non publique")
    return addresses[0][4][0]


class Pinned(http.client.HTTPSConnection):
    def connect(self) -> None:
        ip = public_address(self.host)
        with socket.create_connection((ip, 443), timeout=10) as raw:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def extract(raw: bytes, charset: str | None) -> str:
    parser = html.HTMLParser(
        no_network=True,
        encoding=charset
        or ("utf-8" if raw.decode("utf-8", "ignore").encode() == raw else None),
    )
    root = html.fromstring(raw, parser=parser)
    for node in root.xpath(
        "//script|//style|//form|//nav|//footer|//noscript|//iframe|//svg|//template|//*[@hidden]"
    ):
        node.drop_tree()
    body = (root.xpath("//main") or root.xpath("//article") or [root])[0]
    for node in body.xpath(".//p|.//li|.//div|.//br|.//h1|.//h2|.//h3|.//tr"):
        node.tail = "\n\n" + (node.tail or "")
    clean = "\n\n".join(
        " ".join(line.split())
        for line in body.text_content().splitlines()
        if line.strip()
    )
    if not clean:
        raise ValueError("Aucun texte HTML accessible")
    return clean


def snapshot(url: str) -> tuple[str, str]:
    deadline = time.monotonic() + 35
    for _ in range(5):
        u = urlsplit(url)
        if (
            len(url) > 1500
            or u.scheme != "https"
            or not u.hostname
            or u.port not in (None, 443)
            or u.username is not None
            or "%" in u.hostname
            or "\\" in url
            or any(ord(c) < 32 for c in url)
        ):
            raise ValueError("Lien HTTPS public requis")
        host = u.hostname.encode("idna").decode()
        conn = Pinned(
            host,
            443,
            context=ssl.create_default_context(cafile=certifi.where()),
            timeout=10,
        )
        try:
            target = quote(u.path or "/", safe="/%:@-._~!$&'()*+,;=")
            if u.query:
                target += "?" + quote(u.query, safe="=&%+/:,;?")
            conn.request(
                "GET",
                target,
                headers={"User-Agent": "StudioIA/1.2", "Accept": "text/html"},
            )
            with conn.getresponse() as res:
                if res.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, res.getheader("Location") or "")
                    continue
                if res.status != 200 or res.headers.get_content_type() != "text/html":
                    raise ValueError(f"Page HTML inaccessible (HTTP {res.status})")
                data = bytearray()
                while chunk := res.read(65536):
                    data.extend(chunk)
                    if len(data) > 4000000 or time.monotonic() > deadline:
                        raise ValueError("Page trop lourde ou trop lente")
                return (host + u.path)[:195], extract(
                    bytes(data), res.headers.get_content_charset()
                )
        finally:
            conn.close()
    raise ValueError("Trop de redirections")
