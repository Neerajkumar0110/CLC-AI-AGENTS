import httpx

from chatbot.knowledge import (
    KnowledgeBase, SearchIndex, chunk_page, dedupe_chunks, distinguish_titles, tokenize,
)
from chatbot.web import Page
from chatbot.web import extract_page

PAGES = {
    "/site/index.html": """<title>Home</title><h1>Acme</h1><p>AI sales assistant for small businesses.</p>
        <a href="services.html">Services</a> <a href="contact.html">Contact</a>
        <a href="css/site.css">css</a> <a href="https://other.example/x">elsewhere</a>
        <a href="/admin/secret.html">outside the site folder</a>""",
    "/site/services.html": """<title>Services</title><h2>Lead scoring</h2>
        <p>Leads are scored out of 100 and grouped as Hot, Warm, Nurture or Disqualified.</p>
        <h2>CRM</h2><p>All enquiries are stored in the CRM dashboard.</p>""",
    "/site/contact.html": """<title>Contact</title><h2>Get in touch</h2><p>Email hello@acme.test or call us.</p>""",
}


def make_kb():
    fetched = []

    def handler(request):
        fetched.append(request.url.path)
        body = PAGES.get(request.url.path)
        if body is None:
            return httpx.Response(404)
        return httpx.Response(200, headers={"content-type": "text/html"}, text=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return KnowledgeBase(("http://site.test/site/index.html",), http_client=client, crawl_delay=0), fetched


def test_crawl_stays_in_scope_and_indexes():
    kb, fetched = make_kb()
    kb.build()
    assert kb.status()["state"] == "ready"
    assert sorted(p["title"] for p in kb.page_list()) == ["Contact", "Home", "Services"]
    assert "/admin/secret.html" not in fetched
    assert "/site/css/site.css" not in fetched


def test_search_finds_relevant_section():
    kb, _ = make_kb()
    kb.build()
    top = kb.search("how are leads scored? hot or warm", k=3)
    assert top and top[0][1].heading == "Lead scoring"
    assert kb.search("email contact")[0][1].title == "Contact"
    assert kb.search("zzzz nothing") == []


def test_read_returns_indexed_page_without_refetch():
    kb, fetched = make_kb()
    kb.build()
    before = len(fetched)
    page = kb.read("http://site.test/site/services.html#crm")
    assert page.title == "Services" and len(fetched) == before


def test_chunking_splits_long_sections():
    page = extract_page("http://x.test/", "<h2>Long</h2>" + "".join(f"<p>line {i} " + "x" * 80 + "</p>" for i in range(40)))
    chunks = chunk_page(page, max_chars=500)
    assert len(chunks) > 1 and all(len(c.text) <= 600 for c in chunks)
    assert SearchIndex(chunks).search("line")


def test_tokenize_stems_plurals():
    assert tokenize("Services and leads") == ["service", "lead"]


def test_small_sections_are_merged_for_context():
    page = extract_page("http://x.test/refunds", "<h1>Refund Policy</h1><p>Updated 2023</p><h2>Eligibility</h2><p>Within 7 days.</p>")
    chunks = chunk_page(page)
    assert len(chunks) == 1 and "## Eligibility" in chunks[0].text and chunks[0].heading == "Refund Policy"


def test_repeated_footer_kept_once():
    a = chunk_page(extract_page("http://x.test/a", "<h2>Footer</h2><p>Berlin office</p>"))
    b = chunk_page(extract_page("http://x.test/b", "<h2>Footer</h2><p>Berlin  office</p>"))
    assert len(dedupe_chunks(a + b)) == 1


def test_shared_titles_get_page_labels():
    pages = {
        "http://x.test/": Page("http://x.test/", "Acme | AI", "", [("Welcome", "")]),
        "http://x.test/refund-policy": Page("http://x.test/refund-policy", "Acme | AI", "", [("Refund Policy.", "")]),
        "http://x.test/about-us": Page("http://x.test/about-us", "Acme | AI", "", [("", "text")]),
    }
    distinguish_titles(pages)
    assert pages["http://x.test/"].title == "Acme | AI"
    assert pages["http://x.test/refund-policy"].title == "Refund Policy – Acme"
    assert pages["http://x.test/about-us"].title == "About Us – Acme"
