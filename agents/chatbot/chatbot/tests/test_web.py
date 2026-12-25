import httpx
import pytest

from chatbot.web import FetchError, check_url, extract_page, fetch_page

HTML = """<html><head><title> Acme | Home </title>
<meta name="description" content="Acme builds sales tools.">
<script>var secret = "ignore me";</script><style>.x{}</style></head>
<body><nav><a href="/about.html">About</a> Menu text</nav>
<h1>Welcome</h1><p>We help teams <b>close</b> deals.</p>
<h2>Services</h2><ul><li>Lead scoring</li><li>CRM</li></ul>
<a href="services.html#top">More</a><svg><text>icon</text></svg>
</body></html>"""


def test_extract_page_structure():
    page = extract_page("https://acme.test/index.html", HTML)
    assert page.title == "Acme | Home"
    assert page.description == "Acme builds sales tools."
    headings = [h for h, _ in page.sections]
    assert headings == ["Welcome", "Services"]
    services = dict(page.sections)["Services"]
    assert "• Lead scoring" in services and "• CRM" in services
    assert "close deals" in dict(page.sections)["Welcome"]
    text = page.text
    assert "ignore me" not in text and "Menu text" not in text and "icon" not in text
    assert "https://acme.test/about.html" in page.links
    assert "https://acme.test/services.html" in page.links  # fragment dropped


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "ftp://example.com/", "http://127.0.0.1:8000/", "http://10.0.0.5/",
     "http://169.254.169.254/latest/meta-data/", "http://[::1]/", "http:///nohost"],
)
def test_check_url_blocks_unsafe(url):
    with pytest.raises(FetchError):
        check_url(url)


def test_trust_is_per_origin_not_per_host():
    trusted = frozenset({"127.0.0.1:8100"})
    check_url("http://127.0.0.1:8100/site/index.html", trusted)
    with pytest.raises(FetchError):
        check_url("http://127.0.0.1:8000/api/v1/leads", trusted)


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_redirect_to_internal_address_is_blocked():
    def handler(request):
        return httpx.Response(302, headers={"location": "http://127.0.0.1:9000/admin"})

    with pytest.raises(FetchError):
        fetch_page("http://site.test/", trusted_hosts=frozenset({"site.test"}), client=_client(handler))


def test_http_error_and_binary_content_rejected():
    def handler(request):
        if request.url.path == "/missing":
            return httpx.Response(404)
        return httpx.Response(200, headers={"content-type": "image/png"}, content=b"\x89PNG")

    trusted = frozenset({"site.test"})
    with pytest.raises(FetchError, match="404"):
        fetch_page("http://site.test/missing", trusted_hosts=trusted, client=_client(handler))
    with pytest.raises(FetchError, match="unsupported"):
        fetch_page("http://site.test/logo", trusted_hosts=trusted, client=_client(handler))


def test_hidden_404_title_is_ignored():
    html = "<head><title>404: This page could not be found.</title><title>Real Page</title></head><p>x</p>"
    assert extract_page("https://a.test/", html).title == "Real Page"
