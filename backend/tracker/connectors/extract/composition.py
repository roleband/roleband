"""Reading the composition a Uniform-built page ships to the browser.

The page assigns one JSON object to `window._uniformPreloadedComposition`: a
tree of components, each with a `type`, its `parameters` (`{"type", "value"}`
each) and its children in named `slots`. The browser draws the page from it, so
it holds everything the page shows and more than the HTML renders at first.

A component's prose is a Contentful rich-text document: a tree of nodes named
by `nodeType`, whose leaves are `text` nodes carrying `marks` ("bold").
`rich_text_html` writes one as the HTML the description parsers read.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping

__all__ = ["components", "page_composition", "parameter", "rich_text", "rich_text_html"]

_ASSIGNED = re.compile(r"window\._uniformPreloadedComposition\s*=\s*(?=\{)")
_BLOCKS = {
    "paragraph": "p", "unordered-list": "ul", "ordered-list": "ol", "list-item": "li", "blockquote": "blockquote",
    **{f"heading-{level}": f"h{level}" for level in range(1, 7)},
}
_MARKS = {"bold": "strong", "italic": "em", "underline": "u"}


def page_composition(page: str) -> dict | None:
    """The page's composition, or None if it carries no readable one."""
    found = _ASSIGNED.search(page)
    if found is None:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(page, found.end())
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def components(node: object, kind: str) -> Iterator[Mapping]:
    """Every component of type `kind` under `node`, in page order."""
    if not isinstance(node, Mapping):
        return
    if node.get("type") == kind:
        yield node
    slots = node.get("slots")
    for children in slots.values() if isinstance(slots, Mapping) else ():
        for child in children if isinstance(children, list) else ():
            yield from components(child, kind)


def parameter(component: Mapping, name: str) -> object:
    """The value of a component's parameter, or None where it states none."""
    parameters = component.get("parameters")
    entry = parameters.get(name) if isinstance(parameters, Mapping) else None
    return entry.get("value") if isinstance(entry, Mapping) else None


def _children(node: Mapping) -> list[Mapping]:
    content = node.get("content")
    return [child for child in content if isinstance(child, Mapping)] if isinstance(content, list) else []


def _value(node: Mapping) -> str:
    value = node.get("value")
    return value if isinstance(value, str) else ""


def rich_text(node: object) -> str:
    """The document's words alone, its blocks run together."""
    if not isinstance(node, Mapping):
        return ""
    return _value(node) if node.get("nodeType") == "text" else "".join(map(rich_text, _children(node)))


def _marks(node: Mapping) -> set[str]:
    marks = node.get("marks")
    return {str(m.get("type")) for m in marks if isinstance(m, Mapping)} if isinstance(marks, list) else set()


def _runs_on(before: Mapping, after: Mapping) -> bool:
    """A bold label with its paragraph set against it ("**Working at
    Atlassian**Atlassians can choose"): the line break between them is not in
    the document, and the two must not read as one word."""
    if before.get("nodeType") != "text" or after.get("nodeType") != "text":
        return False
    left, right = _value(before), _value(after)
    return ("bold" in _marks(before) and "bold" not in _marks(after)
            and left[-1:].isalnum() and right[:1].isupper())


def rich_text_html(node: object) -> str:
    """The document as HTML. Every word is escaped, and only an http(s) or
    mail link keeps its address, so the source can add no markup of its own. A
    node of an unknown type is its children: its words are never lost."""
    if not isinstance(node, Mapping):
        return ""
    kind = node.get("nodeType")
    if kind == "text":
        text = html.escape(_value(node), quote=False).replace("\n", "<br>")
        for mark in sorted(_marks(node) & _MARKS.keys()):
            text = f"<{_MARKS[mark]}>{text}</{_MARKS[mark]}>"
        return text
    children = _children(node)
    body = ""
    for i, child in enumerate(children):
        body += "<br>" if i and _runs_on(children[i - 1], child) else ""
        body += rich_text_html(child)
    if kind == "hyperlink":
        data = node.get("data")
        uri = data.get("uri") if isinstance(data, Mapping) else None
        if isinstance(uri, str) and uri.startswith(("https://", "http://", "mailto:")):
            return f'<a href="{html.escape(uri, quote=True)}">{body}</a>'
        return body
    tag = _BLOCKS.get(str(kind))
    if tag is None:
        return body
    # An empty paragraph is the editor's blank line, which the blocks around it
    # already make.
    return f"<{tag}>{body}</{tag}>" if rich_text(node).strip() else ""
