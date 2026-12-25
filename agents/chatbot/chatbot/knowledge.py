"""Crawls the configured websites and keeps a searchable (BM25) index of them."""

import logging
import math
import re
import threading
import time
from collections import Counter, deque
from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from chatbot.web import USER_AGENT, FetchError, Page, fetch, fetch_page, normalize_url, origin_of

logger = logging.getLogger(__name__)

ASSET_EXTENSIONS = (
    ".css", ".js", ".json", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
    ".pdf", ".zip", ".mp4", ".mp3", ".woff", ".woff2", ".ttf", ".xml",
)
STOPWORDS = set(
    "a an and are as at be by can do does for from has have how i in is it its me my of on or "
    "our so that the their them there this to us was we what when where which who will with "
    "you your yours about tell please".split()
)
TOKEN_RE = re.compile(r"[a-z0-9]+")
RRF_K = 60  # reciprocal rank fusion constant
MIN_SEMANTIC = 0.55  # cosine similarity a meaning-only match needs to count
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}


def _stem(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS]


@dataclass(frozen=True)
class Chunk:
    url: str
    title: str
    heading: str
    text: str


def chunk_page(page: Page, max_chars: int = 1200) -> list[Chunk]:
    """Pack consecutive sections into passages of up to max_chars.

    Small sections (a heading plus a line or two) are merged with their
    neighbours so each passage keeps enough context; long sections are split.
    """
    chunks: list[Chunk] = []
    sections = list(page.sections)
    if page.description:
        sections.insert(0, ("Overview", page.description))

    buffer, first_heading = "", ""

    def flush() -> None:
        nonlocal buffer, first_heading
        if buffer.strip():
            chunks.append(Chunk(page.url, page.title, first_heading, buffer.strip()))
        buffer, first_heading = "", ""

    for heading, body in sections:
        lines = ([f"## {heading}"] if heading else []) + [l for l in body.split("\n") if l]
        for line in lines:
            if buffer and len(buffer) + len(line) + 1 > max_chars:
                flush()
            if not buffer:
                first_heading = heading
            buffer = f"{buffer}\n{line}" if buffer else line
    flush()
    return chunks


def dedupe_chunks(chunks: list[Chunk]) -> list[Chunk]:
    """Drop passages repeated verbatim on several pages (headers, footers)."""
    seen: set[str] = set()
    unique = []
    for chunk in chunks:
        key = " ".join(chunk.text.split()).lower()
        if key not in seen:
            seen.add(key)
            unique.append(chunk)
    return unique


def _page_label(page: Page) -> str:
    first_heading = next((h for h, _ in page.sections if h), "")
    if first_heading:
        return first_heading.rstrip(".")
    path = urlparse(page.url).path.strip("/").split("/")[-1]
    return path.replace("-", " ").replace("_", " ").title() or "Home"


def distinguish_titles(pages: dict[str, Page]) -> None:
    """Many sites reuse one <title> and description everywhere; tell pages apart."""
    descriptions = Counter(p.description for p in pages.values() if p.description)
    seen_descriptions: set[str] = set()
    for page in pages.values():  # a site-wide meta description adds noise after the first page
        if descriptions[page.description] > 1:
            if page.description in seen_descriptions:
                page.description = ""
            else:
                seen_descriptions.add(page.description)
    counts = Counter(p.title for p in pages.values())
    for page in pages.values():
        if counts[page.title] > 1 and urlparse(page.url).path.strip("/"):
            page.title = f"{_page_label(page)} – {page.title.split('|')[0].strip()}"


class SearchIndex:
    """Okapi BM25 over page chunks; headings and titles count as content too."""

    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.doc_terms = [
            Counter(tokenize(f"{c.title} {c.heading} {c.heading} {c.text}")) for c in chunks
        ]
        self.doc_len = [sum(t.values()) for t in self.doc_terms]
        self.avg_len = (sum(self.doc_len) / len(chunks)) if chunks else 0.0
        df: Counter = Counter()
        for terms in self.doc_terms:
            df.update(terms.keys())
        n = len(chunks)
        self.idf = {term: math.log(1 + (n - f + 0.5) / (f + 0.5)) for term, f in df.items()}

    def search(self, query: str, k: int = 5) -> list[tuple[float, Chunk]]:
        terms = tokenize(query)
        if not terms or not self.chunks:
            return []
        scored = []
        for i, doc in enumerate(self.doc_terms):
            score = 0.0
            for term in terms:
                tf = doc.get(term)
                if not tf:
                    continue
                norm = self.k1 * (1 - self.b + self.b * self.doc_len[i] / (self.avg_len or 1))
                score += self.idf[term] * tf * (self.k1 + 1) / (tf + norm)
            if score > 0:
                scored.append((score, self.chunks[i]))
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored[:k]


class KnowledgeBase:
    def __init__(
        self,
        sites: tuple[str, ...],
        max_pages: int = 50,
        http_client: httpx.Client | None = None,
        crawl_delay: float = 0.3,
        embedder=None,
    ) -> None:
        self.embedder = embedder  # optional: enables meaning-based (hybrid) search
        self.vectors: list[list[float]] | None = None
        self.crawl_delay = crawl_delay  # pause between requests to other people's sites
        self.sites = tuple(normalize_url(s) for s in sites)
        self.trusted_hosts = frozenset(origin_of(s) for s in self.sites)
        self.max_pages = max_pages
        self._client = http_client
        self._lock = threading.Lock()
        self._build_lock = threading.Lock()
        self.pages: dict[str, Page] = {}
        self.index = SearchIndex([])
        self.state = "idle"  # idle | indexing | ready | error
        self.error: str | None = None
        self.indexed_at: float | None = None
        self._live_cache: dict[str, Page] = {}

    # ----- crawling -------------------------------------------------------------
    def _in_scope(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or parsed.path.lower().endswith(ASSET_EXTENSIONS):
            return False
        for site in self.sites:
            seed = urlparse(site)
            prefix = seed.path.rsplit("/", 1)[0] + "/"
            if parsed.netloc == seed.netloc and (parsed.path or "/").startswith(prefix):
                return True
        return False

    def _robots_for(self, url: str, cache: dict[str, RobotFileParser]) -> RobotFileParser | None:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in cache:
            parser = RobotFileParser()
            try:
                _, _, body = fetch(
                    f"{origin}/robots.txt", trusted_hosts=self.trusted_hosts, client=self._client
                )
                parser.parse(body.splitlines())
            except FetchError:
                parser = None  # no robots.txt: everything is allowed
            cache[origin] = parser
        return cache[origin]

    def crawl(self) -> dict[str, Page]:
        pages: dict[str, Page] = {}
        seen = set(self.sites)
        queue = deque(self.sites)
        robots: dict[str, RobotFileParser] = {}
        while queue and len(pages) < self.max_pages:
            url = queue.popleft()
            rules = self._robots_for(url, robots)
            if rules is not None and not rules.can_fetch(USER_AGENT, url):
                continue
            if pages and (urlparse(url).hostname or "") not in LOCAL_HOSTS:
                time.sleep(self.crawl_delay)
            try:
                page = fetch_page(url, trusted_hosts=self.trusted_hosts, client=self._client)
            except FetchError as exc:
                logger.warning("Skipping %s: %s", url, exc)
                continue
            if page.url in pages:
                continue
            pages[page.url] = page
            for link in page.links:
                if link not in seen and self._in_scope(link):
                    seen.add(link)
                    queue.append(link)
        return pages

    def build(self) -> None:
        if not self._build_lock.acquire(blocking=False):
            return  # a build is already running
        try:
            self.state, self.error = "indexing", None
            pages = self.crawl()
            distinguish_titles(pages)
            chunks = dedupe_chunks([chunk for page in pages.values() for chunk in chunk_page(page)])
            index = SearchIndex(chunks)
            vectors = self._embed_chunks(chunks)
            with self._lock:
                self.pages, self.index, self.vectors = pages, index, vectors
                self._live_cache.clear()
            self.indexed_at = time.time()
            self.state = "ready" if pages else "error"
            if not pages:
                self.error = "No pages could be fetched from the configured sites."
            logger.info("Indexed %d pages (%d chunks)", len(pages), len(chunks))
        except Exception as exc:  # keep the server alive whatever happens
            logger.exception("Indexing failed")
            self.state, self.error = "error", str(exc)
        finally:
            self._build_lock.release()

    def _embed_chunks(self, chunks: list[Chunk]) -> list[list[float]] | None:
        if self.embedder is None or not chunks:
            return None
        try:
            return self.embedder.embed_documents(
                [f"{c.title}\n{c.heading}\n{c.text}" for c in chunks]
            )
        except Exception:
            logger.exception("Embedding failed; search falls back to keywords only")
            return None

    # ----- lookups --------------------------------------------------------------
    def search(self, query: str, k: int = 5) -> list[tuple[float, Chunk]]:
        """Hybrid search: keyword (BM25) and meaning (embeddings) rankings merged
        with reciprocal rank fusion. Keyword-only when embeddings are unavailable."""
        with self._lock:
            index, vectors = self.index, self.vectors
        keyword = index.search(query, 20)
        if not vectors or self.embedder is None:
            return keyword[:k]
        try:
            from chatbot.embeddings import cosine

            qvec = self.embedder.embed_query(query)
        except Exception:
            logger.warning("Query embedding failed; using keyword search", exc_info=True)
            return keyword[:k]
        semantic = sorted(
            ((cosine(qvec, v), c) for v, c in zip(vectors, index.chunks)),
            key=lambda item: item[0], reverse=True,
        )[:20]
        fused: dict[int, float] = {}
        by_id: dict[int, Chunk] = {}
        for ranking in (keyword, semantic):
            for rank, (_score, chunk) in enumerate(ranking):
                fused[id(chunk)] = fused.get(id(chunk), 0.0) + 1.0 / (RRF_K + rank + 1)
                by_id[id(chunk)] = chunk
        # Drop weak semantic-only matches so unrelated questions still find nothing.
        best_semantic = {id(c): s for s, c in semantic}
        keyword_ids = {id(c) for _s, c in keyword}
        results = [
            (score, by_id[cid]) for cid, score in fused.items()
            if cid in keyword_ids or best_semantic.get(cid, 0) >= MIN_SEMANTIC
        ]
        results.sort(key=lambda item: item[0], reverse=True)
        return results[:k]

    def page_list(self) -> list[dict[str, str]]:
        with self._lock:
            return [{"url": p.url, "title": p.title} for p in self.pages.values()]

    def read(self, url: str) -> Page:
        """Return an indexed page, or fetch a live one (public internet only)."""
        url = normalize_url(url)
        with self._lock:
            page = self.pages.get(url) or self._live_cache.get(url)
        if page is not None:
            return page
        page = fetch_page(url, trusted_hosts=self.trusted_hosts, client=self._client)
        with self._lock:
            if len(self._live_cache) > 100:
                self._live_cache.clear()
            self._live_cache[url] = page
        return page

    def status(self) -> dict:
        with self._lock:
            pages, chunks = len(self.pages), len(self.index.chunks)
        return {
            "state": self.state,
            "error": self.error,
            "pages": pages,
            "chunks": chunks,
            "sites": list(self.sites),
            "indexed_at": self.indexed_at,
            "search": "hybrid" if self.vectors else "keyword",
        }
