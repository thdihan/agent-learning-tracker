"""Build small real documents (PDF with bookmarks, EPUB 3 and EPUB 2) for ingestion tests."""

import io
import zipfile

from pypdf import PdfReader, PdfWriter


def make_pdf(
    pages: list[str], bookmarks: list[tuple[str, int]] | None = None, title: str = "Docker Deep Dive"
) -> bytes:
    """A PDF whose pages carry real text (Helvetica), with optional bookmarks (title, page index)."""
    objects: list[bytes] = []

    def add(obj: bytes) -> int:
        objects.append(obj)
        return len(objects)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    pages_id = len(objects) + 1 + 2 * len(pages)  # reserved below
    page_ids = []
    for text in pages:
        lines = [ln.replace("(", "").replace(")", "") for ln in text.split("\n")]
        ops = b"BT /F1 12 Tf 72 720 Td 14 TL " + b" ".join(b"(" + ln.encode() + b") '" for ln in lines) + b" ET"
        content = add(b"<< /Length %d >>\nstream\n" % len(ops) + ops + b"\nendstream")
        page_ids.append(
            add(
                b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                b"/Resources << /Font << /F1 %d 0 R >> >> >>" % (pages_id, content, font)
            )
        )
    kids = b" ".join(b"%d 0 R" % i for i in page_ids)
    assert add(b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids))) == pages_id
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + obj + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, catalog, xref))

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(out.getvalue())))
    writer.add_metadata({"/Title": title})
    for name, page in bookmarks or []:
        writer.add_outline_item(title=name, page_number=page)
    final = io.BytesIO()
    writer.write(final)
    return final.getvalue()


def make_epub(chapters: list[tuple[str, str]], title: str = "Kubernetes Basics", epub2: bool = False) -> bytes:
    """An EPUB with one XHTML file per (chapter title, body text). EPUB 3 nav, or EPUB 2 NCX."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
            "</rootfiles></container>",
        )
        items, spine, nav_links, ncx_points = [], [], [], []
        for i, (name, body) in enumerate(chapters, start=1):
            fname = f"ch{i}.xhtml"
            zf.writestr(
                f"OEBPS/text/{fname}",
                f'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>{name}</title></head>'
                f"<body><h1>{name}</h1>" + "".join(f"<p>{p}</p>" for p in body.split("\n\n")) + "</body></html>",
            )
            items.append(f'<item id="c{i}" href="text/{fname}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{i}"/>')
            nav_links.append(f'<li><a href="text/{fname}">{name}</a></li>')
            ncx_points.append(
                f'<navPoint id="n{i}"><navLabel><text>{name}</text></navLabel><content src="text/{fname}"/></navPoint>'
            )
        if epub2:
            items.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
            zf.writestr(
                "OEBPS/toc.ncx",
                '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><navMap>'
                + "".join(ncx_points)
                + "</navMap></ncx>",
            )
            spine_attr = ' toc="ncx"'
        else:
            items.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
            zf.writestr(
                "OEBPS/nav.xhtml",
                '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body>'
                '<nav epub:type="toc"><ol>' + "".join(nav_links) + "</ol></nav></body></html>",
            )
            spine_attr = ""
        zf.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title></metadata>'
            f"<manifest>{''.join(items)}</manifest><spine{spine_attr}>{''.join(spine)}</spine></package>",
        )
    return buf.getvalue()
