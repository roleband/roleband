"""Write every icon file, and the sheet of his movements, from the drawing.

A file goes where the app that shows it reads it. The rest wait in `brand/icons/`, with the
icon set the Mac app's build turns into its icon.

Usage (from anywhere):
    python brand/write_icons.py

Standard library only, and no browser: every icon is squares on whole pixels, so there is
nothing to anti-alias but the round corners of a tile. `backend/tests/test_brand_icons.py`
draws the same files again and fails when a committed one differs.
"""

import json
import struct
import zlib
from collections.abc import Callable
from pathlib import Path

import drawing
import moving
import small_sizes

ROOT = Path(__file__).resolve().parents[1]
ICONS = "brand/icons"
MAC_RESOURCES = "launcher/macos/Sources/LauncherCore/Resources"
DASHBOARD_PUBLIC = "dashboard/public"
DASHBOARD_UI = "dashboard/src/ui"

RGBA = tuple[int, int, int, int]
#: The colour of one pixel, by column and row.
Paint = Callable[[int, int], RGBA]

CLEAR = (0, 0, 0, 0)
#: A menu bar mark is black with alpha, which macOS tints.
TEMPLATE_INK = (0, 0, 0, 255)
#: A tab mark's ink on a light and on a dark tab strip.
TAB_INK = {"favicon-light": (0x1B, 0x1A, 0x16, 255), "favicon": (255, 255, 255, 255)}

#: A tile's corner radius as a share of its side: Apple's icon grid has 185 on 824.
CORNER = 185 / 824

#: The Mac app icon by pixel size: the empty margin around the tile, and the pixels each square
#: of the drawing takes. The two smallest have a drawing of their own, one pixel a square.
#: A margin keeps to Apple's grid, 100 of 1024, rounded so the tile starts on a whole pixel.
MAC_APP = {16: (1, 1), 32: (3, 1), 64: (6, 1), 128: (12, 2), 256: (25, 4), 512: (50, 9), 1024: (100, 18)}
#: The names `iconutil` asks for, and the pixel size of each.
ICONSET = {f"icon_{base}x{base}{suffix}": base * scale
           for base in (16, 32, 128, 256, 512) for scale, suffix in ((1, ""), (2, "@2x"))}

#: Dashboard icons: file name, pixel size, pixels a square takes, and whether the corners are
#: round. A touch icon and a maskable one are cut to shape by the system, so they fill the
#: square; the maskable one draws him smaller, inside the circle every system keeps.
DASHBOARD = (("icon-192", 192, 4, True), ("icon-512", 512, 11, True),
             ("apple-touch-icon", 180, 4, False), ("icon-maskable-512", 512, 7, False))


def rgba(colour: str) -> RGBA:
    """A colour written #RRGGBB, or #RRGGBBAA when something shows through it."""
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16), int(colour[7:] or "FF", 16)


def png(width: int, height: int, paint: Paint) -> bytes:
    """An 8-bit RGBA picture as a PNG."""
    pixels = b"".join(b"\0" + bytes(value for x in range(width) for value in paint(x, y)) for y in range(height))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels, 9))
            + chunk(b"IEND", b""))


def _corner_alpha(x: int, y: int, side: int, radius: float) -> int:
    """How much of a pixel lies inside a square with round corners, from 0 to 255."""
    near_x, near_y = min(x, side - 1 - x), min(y, side - 1 - y)
    if near_x >= radius or near_y >= radius:
        return 255
    steps = 8
    inside = 0
    for i in range(steps):
        for j in range(steps):
            dx = max(0.0, radius - near_x - (i + 0.5) / steps)
            dy = max(0.0, radius - near_y - (j + 0.5) / steps)
            inside += dx * dx + dy * dy <= radius * radius
    return round(255 * inside / steps**2)


def _drawn_tile(side: int, scale: int) -> Paint:
    """The drawing on a tile, with the middle of `drawing.VIEW` on the tile's middle."""
    picture = drawing.picture()
    left, top, view = drawing.VIEW
    offset_x = round(side / 2 - (left + view / 2) * scale)
    offset_y = round(side / 2 - (top + view / 2) * scale)

    def paint(x: int, y: int) -> RGBA:
        square = (x - offset_x) // scale, (y - offset_y) // scale
        return rgba(picture.get(square) or drawing.background(square[1]))

    return paint


def _small_tile(side: int) -> Paint:
    lines = small_sizes.rows(small_sizes.TILE[side])
    return lambda x, y: rgba(drawing.NIGHT if lines[y][x] == "." else small_sizes.COLOURS[lines[y][x]])


def app_icon(size: int, scale: int, margin: int = 0, round_corners: bool = True) -> bytes:
    side = size - 2 * margin
    tile = _small_tile(side) if side in small_sizes.TILE else _drawn_tile(side, scale)

    def paint(x: int, y: int) -> RGBA:
        x, y = x - margin, y - margin
        if not (0 <= x < side and 0 <= y < side):
            return CLEAR
        alpha = _corner_alpha(x, y, side, side * CORNER) if round_corners else 255
        return (*tile(x, y)[:3], alpha) if alpha else CLEAR

    return png(size, size, paint)


def mark(size: int, ink: set[drawing.Square], colour: RGBA) -> bytes:
    return png(size, size, lambda x, y: colour if (x, y) in ink else CLEAR)


def tab_ink(size: int) -> set[drawing.Square]:
    """The calm mark for a browser tab. At 48 px the drawing itself fits, one pixel a square."""
    if size in small_sizes.TAB:
        return small_sizes.stamp(small_sizes.TAB[size], size)
    left, top, view = drawing.VIEW
    margin = (size - view) // 2
    return {(x - left + margin, y - top + margin) for x, y in drawing.mark()}


def logo() -> bytes:
    """The app icon as a vector file: one rectangle for each run of squares of a colour."""
    left, top, view = drawing.VIEW
    picture = drawing.picture()
    ground = drawing.GROUND_ROW
    runs = []
    for y in range(top, top + view):
        x = left
        while x < left + view:
            start, colour = x, picture.get((x, y))
            while x < left + view and picture.get((x, y)) == colour:
                x += 1
            if colour:
                runs.append(f'    <rect x="{start}" y="{y}" width="{x - start}" height="1" fill="{colour}"/>')
    box = f'x="{left}" y="{top}" width="{view}" height="{view}"'
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="90" height="90" viewBox="{left} {top} {view} {view}" '
        'role="img" aria-label="RoleBand">',
        f'  <clipPath id="tile"><rect {box} rx="{view * CORNER:.2f}"/></clipPath>',
        '  <g clip-path="url(#tile)" shape-rendering="crispEdges">',
        f'    <rect {box} fill="{drawing.NIGHT}"/>',
        f'    <rect x="{left}" y="{ground}" width="{view}" height="{top + view - ground}" fill="{drawing.GROUND}"/>',
        *runs,
        "  </g>",
        "</svg>",
        "",
    ]
    return "\n".join(lines).encode()


def _picture(width: int, height: int, picture: drawing.Picture) -> bytes:
    return png(width, height, lambda x, y: rgba(picture[x, y]) if (x, y) in picture else CLEAR)


def moving_files() -> dict[str, bytes]:
    """The sheet of his frames side by side, what to play from it, his shadow, and the letters that
    land by him."""
    pictures, clips = moving.sheet()
    width, height = moving.WIDTH, moving.HEIGHT
    side_by_side = {(x + number * width, y): colour for number, picture in enumerate(pictures) for (x, y), colour in picture.items()}
    light = {"light.png": _picture(width * len(pictures), height, side_by_side),
             "light.json": (json.dumps(clips, indent=1) + "\n").encode(),
             "light-shadow.png": _picture(width, height, moving.shadow())}
    out = {f"{MAC_RESOURCES}/{name}": data for name, data in light.items()}
    # The dashboard reads what to play as it is built, and the pictures from its server.
    out |= {f"{DASHBOARD_UI if name.endswith('.json') else DASHBOARD_PUBLIC}/{name}": data for name, data in light.items()}
    for name, (wide, tall, lean) in moving.LETTERS.items():
        letter = drawing.letter(wide, tall, lean)
        out[f"{ICONS}/moving/{name}.png"] = _picture(max(x for x, _ in letter) + 1, tall, letter)
    return out


#: The dashboard's mark, columns and rows. An odd width centres on a whole pixel in the rail,
#: which is 71 wide inside its edge, and an even height in its row and in the top bar.
BRAND_MARK = (53, 48)


def brand_mark() -> dict[str, bytes]:
    """The app icon's light with nothing behind him, for the dashboard's own chrome, one pixel a
    square, and his shadow in a frame of the same size, which a light page lays under him."""
    light, shadow = drawing.figure(drawing.ICON, drawing.ICON_MIDDLE), drawing.shadow(drawing.ICON_MIDDLE)
    columns, rows = zip(*light, strict=True)
    left, top = min(columns), min(rows)
    if max(columns) - left >= BRAND_MARK[0] or max(rows) - top >= BRAND_MARK[1]:
        raise ValueError("The dashboard's mark leaves its frame")
    return {name: _picture(*BRAND_MARK, {(x - left, y - top): colour for (x, y), colour in picture.items()})
            for name, picture in (("brand-mark", light), ("brand-mark-shadow", shadow))}


def files() -> dict[str, bytes]:
    """Every file: its path from the repository's root, and its bytes."""
    app = {size: app_icon(size, scale, margin) for size, (margin, scale) in MAC_APP.items()}
    out = {f"{ICONS}/mac/RoleBandLauncher.iconset/{name}.png": app[size] for name, size in ICONSET.items()}
    marks = {f"menu-bar-{state}": sizes for state, sizes in small_sizes.MENU_BAR.items()}
    for state, moments in small_sizes.MENU_BAR_LEAD_IN.items():
        marks |= {f"menu-bar-{state}-from-{number}": sizes for number, sizes in enumerate(moments, 1)}
    for name, sizes in marks.items():
        for size, parts in sizes.items():
            suffix = "" if size == 18 else "@2x"
            out[f"{MAC_RESOURCES}/{name}-18{suffix}.png"] = mark(size, small_sizes.stamp(parts, size), TEMPLATE_INK)
    for name, colour in TAB_INK.items():
        for size in (16, 32, 48):
            out[f"{DASHBOARD_PUBLIC}/{name}-{size}.png"] = mark(size, tab_ink(size), colour)
    for name, size, scale, round_corners in DASHBOARD:
        out[f"{DASHBOARD_PUBLIC}/{name}.png"] = app_icon(size, scale, round_corners=round_corners)
    for name, picture in brand_mark().items():
        out[f"{DASHBOARD_PUBLIC}/{name}.png"] = picture
    out[f"{ICONS}/logo.svg"] = logo()
    return out | moving_files()


def main() -> None:
    written = files()
    for path, data in written.items():
        target = ROOT / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    print(f"Wrote {len(written)} files")


if __name__ == "__main__":
    main()
