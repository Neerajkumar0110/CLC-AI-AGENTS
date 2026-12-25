"""Safe page fetching and HTML-to-text extraction.

Fetching refuses non-http(s) URLs and, unless the host is one of the
configured knowledge-base sites, any address that is not on the public
internet (localhost, private networks, cloud metadata endpoints). Redirects
are followed by hand so every hop is checked the same way.
"""

import ipaddress
import re
import socket
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlparse

import httpx

USER_AGENT = "CareerLab-WebsiteChatbot/0.1"
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 5
TIMEOUT = httpx.Timeout(10.0, connect=5.0)


class FetchError(Exception):
    """A page could not be fetched or is not allowed to be fetched."""


@dataclass
class Page:
    url: str
    title: str
    description: str
    sections: list[tuple[str, str]]  # (heading, text)
    links: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        parts = []
        if self.description:
            parts.append(self.description)
        for heading, body in self.sections:
            parts.append(f"## {heading}\n{body}" if heading else body)
        return "\n\n".join(p for p in parts if p.strip())


def normalize_url(url: str) -> str:
    url, _fragment = urldefrag(url.strip())
    parsed = urlparse(url)
    return parsed._replace(scheme=parsed.scheme.lower(), netloc=parsed.netloc.lower()).geturl()


def origin_of(url: str) -> str:
    """host[:port] of a URL, lower-cased; trust is granted per origin, not per host."""
    return urlparse(url).netloc.lower()


def _is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise FetchError(f"could not resolve host {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            return False
    return True


def check_url(url: str, trusted_hosts: frozenset[str] = frozenset()) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise FetchError("only http and https links can be read")
    host = (parsed.hostname or "").lower()
    if not host:
        raise FetchError("the link has no host name")
    if parsed.netloc.lower() in trusted_hosts:
        return
    if not _is_public_host(host):
        raise FetchError("that address is internal or private and cannot be read")


def fetch(
    url: str,
    *,
    trusted_hosts: frozenset[str] = frozenset(),
    client: httpx.Client | None = None,
) -> tuple[str, str, str]:
    """Return (final_url, content_type, body_text)."""
    own_client = client is None
    if client is None:
        client = httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
    try:
        for _ in range(MAX_REDIRECTS + 1):
            check_url(url, trusted_hosts)
            with client.stream("GET", url, follow_redirects=False) as resp:
                if resp.is_redirect:
                    location = resp.headers.get("location")
                    if not location:
                        raise FetchError("redirect without a location")
                    url = urljoin(url, location)
                    continue
                if resp.status_code >= 400:
                    raise FetchError(f"the site answered HTTP {resp.status_code}")
                content_type = resp.headers.get("content-type", "").lower()
                data = bytearray()
                for chunk in resp.iter_bytes():
                    data.extend(chunk)
                    if len(data) >= MAX_BYTES:
                        break
                body = bytes(data[:MAX_BYTES]).decode(resp.encoding or "utf-8", errors="replace")
                return url, content_type, body
        raise FetchError("too many redirects")
    except httpx.HTTPError as exc:
        raise FetchError(f"could not reach the site ({exc.__class__.__name__})") from exc
    finally:
        if own_client:
            client.close()


SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "head", "iframe", "canvas", "nav"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCK_TAGS = {
    "p", "div", "section", "article", "main", "header", "footer", "aside", "dialog",
    "ul", "ol", "li", "br", "tr", "td", "th", "table", "form", "label", "button",
    "blockquote", "dd", "dt", "figcaption", "summary", "details", "a", "span",
}
INLINE_BREAK_TAGS = {"li", "tr", "br", "p"}


class _Extractor(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title_parts: list[str] = []
        self.description = ""
        self.links: list[str] = []
        self.sections: list[list] = [["", []]]
        self._skip = 0
        self._in_title = False
        self._heading: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        attr = {k: (v or "") for k, v in attrs}
        if tag == "a" and attr.get("href"):
            self.links.append(urljoin(self.base_url, attr["href"]))
        if tag == "meta" and attr.get("name", "").lower() == "description":
            self.description = attr.get("content", "").strip()
        if tag == "title":
            self._in_title = True
            self.title_parts.append("")
            return
        if tag in SKIP_TAGS:
            self._skip += 1
            return
        if self._skip:
            return
        if tag in HEADING_TAGS:
            self._heading = []
            return
        if tag in INLINE_BREAK_TAGS:
            self.sections[-1][1].append("\n")
        if tag == "li":
            self.sections[-1][1].append("• ")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
            return
        if tag in SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip:
            return
        if tag in HEADING_TAGS and self._heading is not None:
            heading = _clean_inline(" ".join(self._heading))
            self._heading = None
            if heading:
                self.sections.append([heading, []])
            return
        if tag in BLOCK_TAGS:
            self.sections[-1][1].append("\n" if tag in INLINE_BREAK_TAGS | {"div", "section", "article", "dialog"} else " ")

    def handle_data(self, data):
        if self._in_title and self.title_parts:
            self.title_parts[-1] += data
        elif self._skip:
            return
        elif self._heading is not None:
            self._heading.append(data)
        else:
            self.sections[-1][1].append(data)


def _clean_inline(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _clean_block(text: str) -> str:
    lines, previous = [], None
    for line in text.split("\n"):
        line = _clean_inline(line)
        if line in ("", "•") or line == previous:
            continue
        lines.append(line)
        previous = line
    return "\n".join(lines)


def _pick_title(titles: list[str]) -> str:
    """Some frameworks (e.g. Next.js) ship a hidden '404' title next to the real one."""
    cleaned = [_clean_inline(t) for t in titles if _clean_inline(t)]
    real = [t for t in cleaned if not t.startswith("404")]
    return (real or cleaned or [""])[-1]


def extract_page(url: str, html: str) -> Page:
    parser = _Extractor(url)
    parser.feed(html)
    parser.close()
    sections = []
    for heading, parts in parser.sections:
        body = _clean_block("".join(parts))
        if heading or body:
            sections.append((heading, body))
    links = list(dict.fromkeys(normalize_url(link) for link in parser.links))
    return Page(
        url=url,
        title=_pick_title(parser.title_parts) or url,
        description=parser.description,
        sections=sections,
        links=links,
    )


def fetch_page(
    url: str,
    *,
    trusted_hosts: frozenset[str] = frozenset(),
    client: httpx.Client | None = None,
) -> Page:
    final_url, content_type, body = fetch(url, trusted_hosts=trusted_hosts, client=client)
    final_url = normalize_url(final_url)
    if "html" in content_type or content_type == "":
        return extract_page(final_url, body)
    if content_type.startswith("text/"):
        return Page(url=final_url, title=final_url, description="", sections=[("", _clean_block(body))])
    raise FetchError(f"unsupported content type: {content_type.split(';')[0]}")
