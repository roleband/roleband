"""Reading the data a Remix 3 page ships for the parts it runs in the browser.

The server draws the page as HTML and writes one JSON script, `id="rmx-data"`:
under `h`, an entry per interactive part ("island"), with the name of the
component (`exportName`) and the `props` it starts from. The browser draws the
part from its props, so they hold everything it can show, and more than the
HTML renders at first.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping

from selectolax.lexbor import LexborHTMLParser as HTMLParser

__all__ = ["island_props"]


def island_props(page: str, component: str) -> Iterator[Mapping]:
    """The props of every `component` island on the page, in page order."""
    script = HTMLParser(page or "").css_first("script#rmx-data")
    try:
        data = json.loads(script.text()) if script is not None else None
    except (ValueError, RecursionError):
        return
    islands = data.get("h") if isinstance(data, Mapping) else None
    for island in islands.values() if isinstance(islands, Mapping) else ():
        if isinstance(island, Mapping) and island.get("exportName") == component:
            props = island.get("props")
            if isinstance(props, Mapping):
                yield props
