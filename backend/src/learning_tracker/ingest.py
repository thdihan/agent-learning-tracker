"""Turn resources into titled sections of plain text. No database, no LLM.

Sources: web pages (trafilatura), PDF (pypdf), EPUB (zip + XHTML), YouTube transcripts,
Markdown/text. Every extractor returns an ``Extracted`` with ordered sections; the service
layer chunks, stores and indexes them.
"""

from __future__ import annotations

import ipaddress
import posixpath
import re
import socket
import zipfile
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
from lxml import etree
from lxml import html as lxml_html

USER_AGENT = "learning-tracker/0.1 (+self-hosted; fetches pages its user asked for)"
FILE_KINDS = {".pdf": "pdf", ".epub": "epub", ".md": "text", ".markdown": "text", ".txt": "text", ".html": "web"}


class IngestError(Exception):
    """A resource that cannot be read. The message is shown to the agent."""


@dataclass
class Section:
    title: str
    text: str
    level: int = 1
    ref: str = ""  # page number, chapter file or timestamp


@dataclass
class Extracted:
    kind: str
    title: str
    sections: list[Section] = field(default_factory=list)


# --- URLs -------------------------------------------------------------------


def youtube_id(url: str) -> str | None:
    u = urlparse(url)
    host = (u.hostname or "").removeprefix("www.").removeprefix("m.")
    if host == "youtu.be":
        return u.path.lstrip("/").split("/")[0] or None
    if host in ("youtube.com", "music.youtube.com"):
        if u.path == "/watch":
            return (parse_qs(u.query).get("v") or [None])[0]
        for prefix in ("/shorts/", "/embed/", "/live/"):
            if u.path.startswith(prefix):
                return u.path.removeprefix(prefix).split("/")[0] or None
    return None


def _blocked(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_multicast


def _proxy_for(scheme: str) -> str | None:
    from urllib.request import getproxies

    return getproxies().get(scheme)


def check_public_url(url: str, allow_private: bool = False) -> None:
    """Refuse non-HTTP URLs and, unless allowed, hosts on private or local addresses.

    Literal IPs and local names are always checked. Other names are resolved here, except when an
    HTTP(S) proxy is configured: then the proxy resolves them, so it decides what is reachable.
    """
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise IngestError(f"Only http and https links can be ingested, not {url!r}.")
    if allow_private:
        return
    host = u.hostname.lower().rstrip(".")
    refusal = IngestError(f"{host} is a private or local address. Set LT_ALLOW_PRIVATE_URLS=true to allow it.")
    try:
        if _blocked(ipaddress.ip_address(host)):
            raise refusal
        return
    except ValueError:
        pass  # a name, not an IP literal
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")):
        raise refusal
    if _proxy_for(u.scheme):
        return
    try:
        infos = socket.getaddrinfo(host, u.port or (443 if u.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise IngestError(f"Could not resolve {host}.") from exc
    if any(_blocked(ipaddress.ip_address(info[4][0])) for info in infos):
        raise refusal


def fetch(url: str, max_bytes: int, allow_private: bool = False) -> tuple[bytes, str, str]:
    """Download a URL (checking every redirect hop). Returns body, content type and final URL."""
    try:
        return _fetch(url, max_bytes, allow_private)
    except httpx.TimeoutException as exc:
        raise IngestError(f"{url} did not answer within 30 seconds.") from exc
    except httpx.HTTPError as exc:
        raise IngestError(f"Could not download {url}: {exc}") from exc


def _fetch(url: str, max_bytes: int, allow_private: bool) -> tuple[bytes, str, str]:
    current = url
    with httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT}, follow_redirects=False) as client:
        for _ in range(6):
            check_public_url(current, allow_private)
            with client.stream("GET", current) as res:
                if res.is_redirect:
                    current = str(res.url.join(res.headers.get("location", "")))
                    continue
                if res.status_code >= 400:
                    raise IngestError(f"{current} answered HTTP {res.status_code}.")
                body = bytearray()
                for chunk in res.iter_bytes():
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        raise IngestError(f"{current} is larger than {max_bytes // 1_000_000} MB.")
                return bytes(body), res.headers.get("content-type", ""), str(res.url)
    raise IngestError(f"{url} redirects too many times.")


# --- HTML / web ---------------------------------------------------------------

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def sections_from_markdown(text: str, default_title: str = "") -> list[Section]:
    """Split Markdown on headings. Text before the first heading becomes an untitled intro section."""
    sections: list[Section] = []
    title, level, lines = default_title, 1, []
    in_code = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
        m = None if in_code else _HEADING.match(line)
        if m:
            if "".join(lines).strip():
                sections.append(Section(title=title, text="\n".join(lines).strip(), level=level))
            title, level, lines = m.group(2).strip(), len(m.group(1)), []
        else:
            lines.append(line)
    if "".join(lines).strip():
        sections.append(Section(title=title, text="\n".join(lines).strip(), level=level))
    return sections


def extract_html(html: str, url: str = "") -> Extracted:
    import trafilatura

    markdown = trafilatura.extract(
        html, url=url or None, output_format="markdown", include_links=False, include_tables=True, favor_recall=True
    )
    meta = trafilatura.extract_metadata(html, default_url=url or None)
    title = (meta.title if meta and meta.title else "") or url or "Web page"
    if not markdown or not markdown.strip():
        raise IngestError("No readable article text found on the page (it may need JavaScript or a login).")
    return Extracted(kind="web", title=title, sections=sections_from_markdown(markdown, default_title=title))


# --- PDF --------------------------------------------------------------------


def extract_pdf(data: bytes, fallback_title: str = "") -> Extracted:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise IngestError("The PDF is password-protected.")
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except PdfReadError as exc:
        raise IngestError(f"Could not read the PDF: {exc}") from exc
    if not any(pages):
        raise IngestError("The PDF has no text layer (it may be scanned images). OCR is not supported yet.")

    title = ""
    if reader.metadata and reader.metadata.title:
        title = str(reader.metadata.title).strip()
    title = title or fallback_title or "PDF"

    # Bookmarks give chapter boundaries; without them, group pages in tens.
    marks: list[tuple[int, int, str]] = []  # (page index, level, title)

    def walk(items: list, level: int) -> None:  # type: ignore[type-arg]
        for item in items:
            if isinstance(item, list):
                walk(item, level + 1)
                continue
            try:
                page = reader.get_destination_page_number(item)
                if page is not None:
                    marks.append((page, level, str(item.title).strip()))
            except Exception:  # noqa: BLE001 - malformed bookmarks are skipped
                continue

    try:
        walk(reader.outline, 1)
    except Exception:  # noqa: BLE001
        marks = []
    marks = sorted({(p, lvl, t) for p, lvl, t in marks if t and 0 <= p < len(pages)}, key=lambda m: (m[0], m[1]))

    sections: list[Section] = []
    if marks:
        if marks[0][0] > 0 and any(pages[: marks[0][0]]):
            sections.append(Section("Front matter", "\n\n".join(pages[: marks[0][0]]), 1, "p. 1"))
        for i, (start, level, mtitle) in enumerate(marks):
            end = marks[i + 1][0] if i + 1 < len(marks) else len(pages)
            text = "\n\n".join(pages[start : max(end, start + 1)]) if end > start else ""
            sections.append(Section(mtitle, text, level, f"p. {start + 1}"))
    else:
        for start in range(0, len(pages), 10):
            end = min(start + 10, len(pages))
            sections.append(Section(f"Pages {start + 1}-{end}", "\n\n".join(pages[start:end]), 1, f"p. {start + 1}"))
    return Extracted(kind="pdf", title=title, sections=[s for s in sections if s.text.strip() or s.level == 1])


# --- EPUB -------------------------------------------------------------------

_NS = {
    "c": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
    "ncx": "http://www.daisy.org/z3986/2005/ncx/",
    "xhtml": "http://www.w3.org/1999/xhtml",
    "epub": "http://www.idpf.org/2007/ops",
}
_SAFE_XML = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)


def _xml(data: bytes) -> etree._Element:
    return etree.fromstring(data, parser=_SAFE_XML)


def _nodes(el: etree._Element, path: str) -> list[etree._Element]:
    found = el.xpath(path, namespaces=_NS)
    return [x for x in found if isinstance(x, etree._Element)] if isinstance(found, list) else []


def _strs(el: etree._Element, path: str) -> list[str]:
    found = el.xpath(path, namespaces=_NS)
    return [str(x) for x in found] if isinstance(found, list) else []


def _str(el: etree._Element, path: str) -> str:
    found = el.xpath(f"string({path})", namespaces=_NS)
    return str(found).strip() if isinstance(found, str) else ""


def _html_nodes(doc: lxml_html.HtmlElement, path: str) -> list[lxml_html.HtmlElement]:
    found = doc.xpath(path)
    return [x for x in found if isinstance(x, lxml_html.HtmlElement)] if isinstance(found, list) else []


def _html_text(data: bytes) -> tuple[str, str]:
    """First heading and readable text of an XHTML chapter."""
    doc = lxml_html.fromstring(data)
    for bad in _html_nodes(doc, "//script|//style|//nav"):
        bad.drop_tree()
    headings = (h.text_content().strip() for h in _html_nodes(doc, "//h1|//h2|//h3"))
    heading = next((h for h in headings if h), "")
    blocks: list[str] = []
    for el in _html_nodes(doc, "//h1|//h2|//h3|//h4|//p|//li|//pre|//blockquote|//td"):
        text = el.text_content().strip()
        if not text:
            continue
        if el.tag in ("h1", "h2", "h3", "h4"):
            blocks.append("#" * int(el.tag[1]) + " " + text)
        elif el.tag == "pre":
            blocks.append("```\n" + text + "\n```")
        else:
            blocks.append(" ".join(text.split()))
    return heading, "\n\n".join(blocks)


def extract_epub(data: bytes, fallback_title: str = "") -> Extracted:
    try:
        zf = zipfile.ZipFile(BytesIO(data))
        container = _xml(zf.read("META-INF/container.xml"))
        opf_path = _strs(container, "//c:rootfile/@full-path")[0]
        opf = _xml(zf.read(opf_path))
    except (zipfile.BadZipFile, KeyError, IndexError, etree.XMLSyntaxError) as exc:
        raise IngestError("This is not a readable EPUB file.") from exc
    base = posixpath.dirname(opf_path)
    title = _str(opf, "//dc:title") or fallback_title or "EPUB"
    items = _nodes(opf, "//opf:manifest/opf:item")
    manifest = {
        item.get("id", ""): (posixpath.normpath(posixpath.join(base, item.get("href", ""))), item.get("media-type", ""))
        for item in items
    }

    # Chapter titles from the table of contents (EPUB 3 nav or EPUB 2 NCX), keyed by file.
    toc: dict[str, str] = {}
    nav_item = next((i for i in items if "nav" in (i.get("properties") or "")), None)
    try:
        if nav_item is not None:
            nav_path = manifest[nav_item.get("id", "")][0]
            nav = lxml_html.fromstring(zf.read(nav_path))
            for a in _html_nodes(nav, "//a[@href]"):
                target = (a.get("href") or "").split("#")[0]
                if target:
                    href = posixpath.normpath(posixpath.join(posixpath.dirname(nav_path), target))
                    toc.setdefault(href, a.text_content().strip())
        else:
            ncx_id = next(iter(_strs(opf, "//opf:spine/@toc")), "")
            if ncx_id and ncx_id in manifest:
                ncx_path = manifest[ncx_id][0]
                ncx = _xml(zf.read(ncx_path))
                for point in _nodes(ncx, "//ncx:navPoint"):
                    src = _str(point, "ncx:content/@src").split("#")[0]
                    label = _str(point, "ncx:navLabel/ncx:text")
                    toc.setdefault(posixpath.normpath(posixpath.join(posixpath.dirname(ncx_path), src)), label)
    except (KeyError, etree.XMLSyntaxError):
        toc = {}

    sections: list[Section] = []
    for ref in _strs(opf, "//opf:spine/opf:itemref/@idref"):
        path, media = manifest.get(ref, ("", ""))
        if not path or "html" not in media:
            continue
        try:
            heading, text = _html_text(zf.read(path))
        except (KeyError, etree.ParserError):
            continue
        if not text.strip():
            continue
        name = toc.get(path) or heading or posixpath.basename(path)
        sections.append(Section(name, text, 1, f"ch. {len(sections) + 1}"))
    if not sections:
        raise IngestError("The EPUB has no readable chapters.")
    return Extracted(kind="epub", title=title, sections=sections)


# --- YouTube ----------------------------------------------------------------


def extract_youtube(video_id: str, url: str) -> Extracted:
    from youtube_transcript_api import YouTubeTranscriptApi

    try:
        transcript = YouTubeTranscriptApi().fetch(video_id, languages=["en", "en-US", "en-GB"])
    except Exception as exc:  # noqa: BLE001 - the library raises many specific errors
        raise IngestError(
            f"No transcript available for this video ({type(exc).__name__}). "
            "Ask the learner to paste the video's description or notes instead."
        ) from exc
    # Group the transcript into five-minute sections so the agent can cite timestamps.
    sections: list[Section] = []
    bucket: list[str] = []
    bucket_start = 0.0
    for snippet in transcript:
        if snippet.start - bucket_start >= 300 and bucket:
            sections.append(_video_section(bucket_start, bucket))
            bucket, bucket_start = [], snippet.start
        bucket.append(snippet.text.replace("\n", " "))
    if bucket:
        sections.append(_video_section(bucket_start, bucket))
    return Extracted(kind="video", title=f"YouTube video {video_id}", sections=sections)


def _video_section(start: float, texts: list[str]) -> Section:
    stamp = f"{int(start // 60)}:{int(start % 60):02d}"
    return Section(f"From {stamp}", " ".join(texts), 1, stamp)


# --- dispatch ---------------------------------------------------------------


def extract_url(url: str, max_bytes: int, allow_private: bool = False) -> Extracted:
    vid = youtube_id(url)
    if vid:
        return extract_youtube(vid, url)
    body, content_type, final = fetch(url, max_bytes, allow_private)
    name = Path(urlparse(final).path).name or final
    if "pdf" in content_type or final.lower().endswith(".pdf"):
        return extract_pdf(body, fallback_title=name)
    if "epub" in content_type or final.lower().endswith(".epub"):
        return extract_epub(body, fallback_title=name)
    if content_type.startswith("text/plain") or final.lower().endswith((".md", ".txt")):
        text = body.decode("utf-8", errors="replace")
        return Extracted(kind="text", title=name, sections=sections_from_markdown(text, default_title=name))
    return extract_html(body.decode("utf-8", errors="replace"), url=final)


def extract_file(path: Path) -> Extracted:
    kind = FILE_KINDS.get(path.suffix.lower())
    if kind is None:
        raise IngestError(f"Unsupported file type {path.suffix!r}. Use PDF, EPUB, Markdown, text or HTML.")
    data = path.read_bytes()
    if kind == "pdf":
        return extract_pdf(data, fallback_title=path.stem)
    if kind == "epub":
        return extract_epub(data, fallback_title=path.stem)
    text = data.decode("utf-8", errors="replace")
    if kind == "web":
        return extract_html(text)
    return Extracted(kind="text", title=path.stem, sections=sections_from_markdown(text, default_title=path.stem))
