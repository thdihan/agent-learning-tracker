"""Allow-list SVG sanitizer for diagrams in note sheets.

Diagrams are drawn by an agent, so treat them as untrusted: keep shapes, text, gradients,
markers and styling; drop scripts, event handlers, foreignObject, external references and
anything else not on the list. The dashboard also shows SVGs through <img>, where scripts
never run, but files can be opened directly or exported, so they must be clean on disk.
"""

import re

from lxml import etree

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

ELEMENTS = {
    "svg", "g", "defs", "title", "desc", "symbol", "use", "path", "rect", "circle", "ellipse", "line",
    "polyline", "polygon", "text", "tspan", "textPath", "marker", "linearGradient", "radialGradient", "stop",
    "clipPath", "mask", "pattern", "style", "switch",
}  # fmt: skip

ATTRIBUTES = {
    # geometry and structure
    "id", "class", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "width", "height", "d",
    "points", "transform", "viewBox", "preserveAspectRatio", "version", "dx", "dy", "rotate", "textLength",
    "lengthAdjust", "pathLength", "offset", "gradientUnits", "gradientTransform", "spreadMethod", "fx", "fy",
    "fr", "patternUnits", "patternContentUnits", "patternTransform", "clipPathUnits", "maskUnits",
    "maskContentUnits", "markerWidth", "markerHeight", "markerUnits", "refX", "refY", "orient", "href",
    "role", "aria-label", "aria-hidden", "focusable", "xml:space", "lang",
    # presentation
    "style", "fill", "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity",
    "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "stroke-dashoffset", "stroke-miterlimit",
    "opacity", "color", "font-family", "font-size", "font-weight", "font-style", "text-anchor",
    "dominant-baseline", "alignment-baseline", "baseline-shift", "letter-spacing", "word-spacing",
    "text-decoration", "stop-color", "stop-opacity", "clip-path", "clip-rule", "mask", "marker-start",
    "marker-mid", "marker-end", "visibility", "display", "vector-effect", "paint-order", "shape-rendering",
}  # fmt: skip

_SAFE_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, remove_comments=True,
                               remove_pis=True, huge_tree=False)  # fmt: skip
# url(...) is allowed only for references inside the same document: url(#arrow)
_BAD_CSS = re.compile(r"url\s*\(\s*(?!['\"]?#)|@import|expression\s*\(|javascript:|behavior\s*:", re.IGNORECASE)
MAX_BYTES = 1_000_000
_OPEN_TAG = re.compile(r"<svg\b[^>]*>", re.IGNORECASE)


class SvgError(ValueError):
    pass


def _local(name: str) -> str:
    return name.split("}", 1)[1] if name.startswith("{") else name


def sanitize(svg: str) -> str:
    """Return a cleaned SVG document, or raise SvgError if it is not a usable SVG."""
    if len(svg.encode()) > MAX_BYTES:
        raise SvgError("The SVG is larger than 1 MB.")
    svg = svg.strip()
    head = _OPEN_TAG.search(svg)
    if head and "xmlns=" not in head.group(0):  # browsers only render namespaced SVG as an image
        svg = svg[: head.start()] + head.group(0)[:4] + f' xmlns="{SVG_NS}"' + svg[head.start() + 4 :]
    try:
        root = etree.fromstring(svg.encode(), parser=_SAFE_PARSER)
    except etree.XMLSyntaxError as exc:
        raise SvgError(f"Not well-formed SVG: {exc}") from exc
    if not isinstance(root.tag, str) or _local(root.tag) != "svg":
        raise SvgError("The root element must be <svg>.")

    for el in list(root.iter()):
        if not isinstance(el.tag, str):  # entities, leftover comments or processing instructions
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)
            continue
        ns = el.tag[1:].split("}", 1)[0] if el.tag.startswith("{") else ""
        if ns != SVG_NS or _local(el.tag) not in ELEMENTS:
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)
            continue
        if _local(el.tag) == "style" and el.text and _BAD_CSS.search(el.text):
            el.text = _BAD_CSS.sub("/* removed */(", el.text)
        for raw_attr in list(el.attrib):
            attr = str(raw_attr)
            name = _local(attr)
            ns_attr = attr[1:].split("}", 1)[0] if attr.startswith("{") else ""
            value = str(el.attrib[raw_attr])
            keep = name in ATTRIBUTES and ns_attr in ("", XLINK_NS, "http://www.w3.org/XML/1998/namespace")
            if name.lower().startswith("on"):
                keep = False
            if keep and name == "href" and not value.strip().startswith("#"):
                keep = False  # only same-document references (<use href="#shape">)
            if keep and _BAD_CSS.search(value):
                keep = False
            if not keep:
                del el.attrib[raw_attr]

    return etree.tostring(root, encoding="unicode")


_INLINE = re.compile(r"<svg\b.*?</svg>", re.IGNORECASE | re.DOTALL)


def extract_inline(markdown: str) -> tuple[str, list[str]]:
    """Pull raw <svg>…</svg> blocks out of Markdown. Returns the text with numbered placeholders."""
    found: list[str] = []

    def repl(m: re.Match[str]) -> str:
        found.append(m.group(0))
        return f"\x00svg{len(found) - 1}\x00"

    return _INLINE.sub(repl, markdown), found
