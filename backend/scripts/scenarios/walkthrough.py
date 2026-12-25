"""The checklist a person follows before a release, as one page of links.

Written beside the workspace, not into the repository: its links name postings
by the numbers this build gave them. What is ticked is kept by the browser until
the next build.
"""

from __future__ import annotations

import json
from html import escape
from itertools import groupby
from pathlib import Path

from scripts.scenarios.catalogue import SCENARIOS
from scripts.scenarios.checks import address
from scripts.scenarios.person import Person

_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Scenario walkthrough</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
:root{{color-scheme:light dark;--line:color-mix(in srgb,currentColor 16%,transparent);--soft:color-mix(in srgb,currentColor 62%,transparent)}}
body{{font:15px/1.5 system-ui,sans-serif;max-width:880px;margin:0 auto;padding:40px 24px 96px}}
h1{{font-size:26px;margin:0 0 4px}}h2{{font-size:17px;margin:40px 0 4px;position:sticky;top:0;background:Canvas;padding:10px 0}}
p{{margin:0;color:var(--soft)}}ul{{list-style:none;margin:0;padding:0}}
li{{display:grid;grid-template-columns:24px 1fr;gap:4px 10px;padding:12px 0;border-top:1px solid var(--line)}}
input{{width:17px;height:17px;margin:3px 0 0}}a{{color:inherit;font-weight:600;overflow-wrap:anywhere}}
li p{{grid-column:2}}li:has(:checked) :is(a,p){{opacity:.45}}.gap{{color:light-dark(#8a4b00,#f0b46a)}}
</style><h1>Scenario walkthrough</h1><p>Built {built}. <span id="done"></span></p>{body}<script>
const key="walkthrough {stamp}",boxes=[...document.querySelectorAll("input")];
const kept=new Set(JSON.parse(localStorage.getItem(key)||"[]"));
// Served beside the dashboard, on the next port up.
if(location.port)document.querySelectorAll("a").forEach(a=>{{const to=new URL(a.href);to.port=location.port-1;a.href=to}});
const count=()=>document.getElementById("done").textContent=`${{boxes.filter(b=>b.checked).length}} of ${{boxes.length}} looked at.`;
boxes.forEach(b=>{{b.checked=kept.has(b.id);b.onchange=()=>{{localStorage.setItem(key,JSON.stringify(boxes.filter(x=>x.checked).map(x=>x.id)));count()}}}});count();
</script></html>
"""


async def write(person: Person, folder: Path, dashboard: str) -> None:
    """`index.html` for a person and `scenarios.json` for the browser walk."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = [(one, await address(person, one)) for one in SCENARIOS]
    body = []
    for area, group in groupby(rows, key=lambda row: row[0].area):
        items = "".join(
            f'<li><input type="checkbox" id="{one.id}" aria-label="{escape(one.title)}">'
            f'<a href="{escape(dashboard + path)}" target="scenario">{escape(one.title)}</a><p>{escape(one.shows)}</p>'
            + (f'<p class="gap">Known gap: {escape(one.gap)}</p>' if one.gap else "") + "</li>"
            for one, path in group
        )
        body.append(f"<h2>{escape(area)}</h2><ul>{items}</ul>")
    clock = person.clock
    page = _PAGE.format(built=f"{clock.today:%A} {clock.today.day} {clock.today:%B}", stamp=clock.now.isoformat(),
                        body="".join(body))
    (folder / "index.html").write_text(page, encoding="utf-8")
    (folder / "scenarios.json").write_text(json.dumps([
        {"id": one.id, "area": one.area, "title": one.title, "path": path, "sees": list(one.sees), "gap": one.gap}
        for one, path in rows
    ], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
