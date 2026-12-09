"""Extractors on real documents; network calls are mocked."""

import pytest
from fixtures_docs import make_epub, make_pdf

from learning_tracker import ingest

ARTICLE = """<html><head><title>Docker networking explained</title></head><body>
<nav>Home | Blog</nav>
<article><h1>Docker networking explained</h1>
<p>Containers talk to each other through networks. This article walks through the default bridge network,
user-defined bridges and how port publishing exposes a container to the host machine in practice.</p>
<h2>Bridge networks</h2>
<p>A user-defined bridge gives containers automatic DNS resolution by container name, which the default
bridge does not. Create one with docker network create and attach containers with the network flag.</p>
<h2>Publishing ports</h2>
<p>The publish flag maps a host port to a container port. Without it, services inside the container are
reachable only from other containers on the same network, never from the host or the outside world.</p>
</article><footer>Copyright</footer></body></html>"""


def test_html_article_becomes_sections() -> None:
    result = ingest.extract_html(ARTICLE, url="https://example.com/networking")
    assert result.kind == "web"
    assert result.title == "Docker networking explained"
    titles = [s.title for s in result.sections]
    assert "Bridge networks" in titles and "Publishing ports" in titles
    assert all("Copyright" not in s.text for s in result.sections)


def test_pdf_with_bookmarks_splits_by_chapter() -> None:
    pdf = make_pdf(
        [
            "Preface text about the book",
            "Images are layered filesystems",
            "More on layers and caching",
            "Volumes persist data beyond a container",
        ],
        bookmarks=[("Images", 1), ("Volumes", 3)],
    )
    result = ingest.extract_pdf(pdf)
    assert result.title == "Docker Deep Dive"
    assert [(s.title, s.ref) for s in result.sections] == [
        ("Front matter", "p. 1"),
        ("Images", "p. 2"),
        ("Volumes", "p. 4"),
    ]
    assert "caching" in result.sections[1].text


def test_pdf_without_bookmarks_groups_pages_and_scans_are_refused() -> None:
    result = ingest.extract_pdf(make_pdf([f"page {i} text" for i in range(12)]))
    assert [s.title for s in result.sections] == ["Pages 1-10", "Pages 11-12"]
    with pytest.raises(ingest.IngestError, match="no text layer"):
        ingest.extract_pdf(make_pdf(["", ""]))
    with pytest.raises(ingest.IngestError, match="Could not read"):
        ingest.extract_pdf(b"%PDF-1.4 garbage")


@pytest.mark.parametrize("epub2", [False, True])
def test_epub_chapters_use_the_table_of_contents(epub2: bool) -> None:
    data = make_epub(
        [("Pods", "A pod is the smallest unit.\n\nIt wraps containers."), ("Services", "Stable networking.")],
        epub2=epub2,
    )
    result = ingest.extract_epub(data)
    assert result.title == "Kubernetes Basics"
    assert [(s.title, s.ref) for s in result.sections] == [("Pods", "ch. 1"), ("Services", "ch. 2")]
    assert "smallest unit" in result.sections[0].text
    with pytest.raises(ingest.IngestError, match="not a readable EPUB"):
        ingest.extract_epub(b"not a zip")


def test_markdown_sections_ignore_headings_in_code() -> None:
    sections = ingest.sections_from_markdown("Intro\n\n# One\ntext\n```\n# not a heading\n```\n## Two\nmore", "Doc")
    assert [(s.title, s.level) for s in sections] == [("Doc", 1), ("One", 1), ("Two", 2)]
    assert "# not a heading" in sections[1].text


def test_youtube_links_are_recognised() -> None:
    for url in [
        "https://www.youtube.com/watch?v=abc123",
        "https://youtu.be/abc123",
        "https://youtube.com/shorts/abc123",
    ]:
        assert ingest.youtube_id(url) == "abc123"
    assert ingest.youtube_id("https://example.com/watch?v=abc123") is None


def test_private_and_non_http_urls_are_refused() -> None:
    with pytest.raises(ingest.IngestError, match="private or local"):
        ingest.check_public_url("http://127.0.0.1:8765/api/goals")
    with pytest.raises(ingest.IngestError, match="private or local"):
        ingest.check_public_url("http://169.254.169.254/latest/meta-data")
    with pytest.raises(ingest.IngestError, match="private or local"):
        ingest.check_public_url("http://[::1]/")
    with pytest.raises(ingest.IngestError, match="private or local"):
        ingest.check_public_url("http://localhost:8765/")
    with pytest.raises(ingest.IngestError, match="Only http and https"):
        ingest.check_public_url("file:///etc/passwd")
    ingest.check_public_url("http://127.0.0.1:8765/", allow_private=True)


def test_names_are_resolved_unless_a_proxy_resolves_them(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    monkeypatch.setattr(ingest, "_proxy_for", lambda scheme: None)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("10.0.0.5", 80))])
    with pytest.raises(ingest.IngestError, match="private or local"):
        ingest.check_public_url("http://intranet.example.com/")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 80))])
    ingest.check_public_url("http://example.com/")

    monkeypatch.setattr(ingest, "_proxy_for", lambda scheme: "http://proxy:3128")
    ingest.check_public_url("http://intranet.example.com/")  # the proxy decides
    with pytest.raises(ingest.IngestError, match="private or local"):
        ingest.check_public_url("http://192.168.1.1/")  # literals are still refused


def test_extract_url_dispatches_on_content_type(monkeypatch: pytest.MonkeyPatch) -> None:
    pdf = make_pdf(["Chapter one text"], title="Remote PDF")
    responses = {
        "https://example.com/book": (pdf, "application/pdf", "https://example.com/book"),
        "https://example.com/post": (ARTICLE.encode(), "text/html; charset=utf-8", "https://example.com/post"),
    }
    monkeypatch.setattr(ingest, "fetch", lambda url, max_bytes, allow_private=False: responses[url])
    assert ingest.extract_url("https://example.com/book", 10_000_000).kind == "pdf"
    assert ingest.extract_url("https://example.com/post", 10_000_000).title == "Docker networking explained"


def test_network_errors_become_readable(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    def boom(url: str, max_bytes: int, allow_private: bool, headers: dict[str, str]) -> tuple[bytes, str, str]:
        raise httpx.ProxyError("403 Forbidden")

    monkeypatch.setattr(ingest, "_fetch", boom)
    with pytest.raises(ingest.IngestError, match="Could not download https://example.com/: 403 Forbidden"):
        ingest.fetch("https://example.com/", 1000)
