"""Write every icon file, and the sheet of his movements, from the drawing.

A file goes where the app that shows it reads it. `brand/icons/` holds the rest: him on a clear
background, which the README shows, the logo on its tile, which the Mac install guide copies, and
the icon set the Mac app's build turns into its icon.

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
import small_light
import small_sizes

ROOT = Path(__file__).resolve().parents[1]
ICONS = "brand/icons"
MAC_RESOURCES = "launcher/macos/Sources/LauncherCore/Resources"
DASHBOARD_PUBLIC = "dashboard/public"
DASHBOARD_UI = "dashboard/src/ui"
WINDOWS = "launcher/windows"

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

#: A Windows tile's corner radius as a share of its side: 2 on 40 in Windows' own icon grid.
WINDOWS_CORNER = 2 / 40
#: The Windows app icon by pixel size: the empty margin around the tile, the drawing on it (a tile
#: of `small_sizes.TILE` by its side, "small" for `small_light` and "full" for `drawing`), the pixels
#: each of its squares takes, and the rows of ground under his feet. The margin is near the 4 on 48
#: of Windows' grid where he fits at that, and less where he would not.
WINDOWS_APP: dict[int, tuple[int, int | str, int, int]] = {
    16: (1, 14, 1, 1), 20: (1, 18, 1, 1), 24: (1, 22, 1, 2), 30: (2, 26, 1, 2), 32: (3, 26, 1, 2), 36: (2, 26, 1, 4),
    40: (1, "small", 1, 3), 44: (2, "small", 1, 4), 48: (4, "small", 1, 3), 55: (4, "full", 1, 3), 60: (5, "full", 1, 4),
    64: (5, "full", 1, 6), 66: (6, "full", 1, 6), 72: (4, 26, 2, 8), 80: (2, "small", 2, 6), 88: (4, "small", 2, 8),
    96: (8, "small", 2, 6), 150: (7, "full", 3, 6), 176: (14, "full", 3, 12), 188: (15, "full", 3, 16),
    225: (18, "full", 4, 14), 256: (21, "full", 4, 24), 300: (20, "full", 5, 20), 600: (30, "full", 12, 40),
}
#: The sizes Windows asks for in the taskbar, Start, Alt+Tab and Settings, and the logos it asks
#: for by display scale. The forms without a plate show the same drawing: the icon brings its own.
WINDOWS_TARGETS = (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 256)
WINDOWS_FORMS = ("", "_altform-unplated", "_altform-lightunplated")
WINDOWS_LOGOS = {"Square44x44Logo": {100: 44, 125: 55, 150: 66, 200: 88, 400: 176},
                 "Square150x150Logo": {100: 150, 125: 188, 150: 225, 200: 300, 400: 600}}
#: What the app's windows show in the taskbar and Alt+Tab.
WINDOWS_ICO = (16, 20, 24, 32, 40, 48, 64, 256)
#: The light that lies on a tile of night around him: opaque, so off the tile it would be a dark patch.
NIGHT_LIGHT = {drawing.HALO, drawing.HALO_NEAR, drawing.LANTERN_HALO, drawing.LANTERN_HALO_NEAR, drawing.GROUND, drawing.POOL}
#: Him with no tile, in a title bar, by pixel size: the drawing, named as in `WINDOWS_APP`, and the
#: pixels each of its squares takes. Windows loads the size of a large icon for a title bar and draws
#: it at half that, so 32 to 56 are 16 to 28 doubled, square for square, and halving blurs nothing.
WINDOWS_TITLE_BAR: dict[int, tuple[int | str, int]] = {
    16: (14, 1), 20: (18, 1), 24: (22, 1), 28: (26, 1), 32: (14, 2), 40: (18, 2), 48: (22, 2), 56: (26, 2), 64: (26, 2),
}
#: The same inside the app's windows, which show it at 28 to 52: at 40 a square of the drawing is one
#: whole pixel, and at 200% two.
WINDOWS_MARK: tuple[int, int | str, int] = (80, "small", 2)
#: A notification area mark's ink by taskbar, which names its file.
TRAY_INK = {"light": (0x1A, 0x1A, 0x1A, 255), "dark": (255, 255, 255, 255)}
#: Larger scales of that mark: pixel size, then the size it is drawn at and the pixels a square
#: takes. Windows would stretch the nearest file instead, which blurs squares.
TRAY_SCALED = {28: (24, 1), 40: (20, 2), 48: (24, 2)}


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
    return _cut(size, margin, tile, CORNER if round_corners else 0)


def _cut(size: int, margin: int, tile: Paint, corner: float) -> bytes:
    """A tile inside its empty margin, with its corners cut round."""
    side = size - 2 * margin

    def paint(x: int, y: int) -> RGBA:
        x, y = x - margin, y - margin
        if not (0 <= x < side and 0 <= y < side):
            return CLEAR
        alpha = _corner_alpha(x, y, side, side * corner)
        return (*tile(x, y)[:3], alpha) if alpha else CLEAR

    return png(size, size, paint)


def _windows_art(art: int | str) -> tuple[drawing.Picture, float, int]:
    """A drawing for a tile, the column that goes to the tile's middle, and its first row of ground."""
    if art == "full":
        left, _, view = drawing.VIEW
        return drawing.picture(), left + view / 2, drawing.GROUND_ROW
    if art == "small":
        picture = small_light.icon()
        # Halfway from his far hand to the lantern's far side.
        him = [x for (x, _), colour in picture.items() if colour in (drawing.EDGE, drawing.METAL_DARK)]
        return picture, (min(him) + max(him) + 1) / 2, small_light.GROUND
    assert isinstance(art, int)
    lines = small_sizes.rows(small_sizes.TILE[art])
    picture = {(x, y): small_sizes.COLOURS[letter] for y, line in enumerate(lines) for x, letter in enumerate(line) if letter != "."}
    return picture, art / 2, next(y for y, line in enumerate(lines) if set(line) <= {"G", "P"})


def windows_icon(size: int, margin: int, art: int | str, scale: int, ground: int, corner: float = WINDOWS_CORNER) -> bytes:
    """The app icon on a tile of any size: the night and the ground go on past the drawing."""
    picture, middle, ground_row = _windows_art(art)
    side = size - 2 * margin
    left, top = round(side / 2 - middle * scale), side - ground - ground_row * scale

    def tile(x: int, y: int) -> RGBA:
        square = (x - left) // scale, (y - top) // scale
        return rgba(picture.get(square) or (drawing.GROUND if square[1] >= ground_row else drawing.NIGHT))

    return _cut(size, margin, tile, corner)


def windows_mark(size: int, art: int | str, scale: int) -> bytes:
    """Him alone in the middle of a clear square, for a window's own grey. He has no glow either: these
    squares are too small to hold it, and a glow cut off at the edge reads as a plate."""
    picture = {place: colour for place, colour in _windows_art(art)[0].items() if colour not in NIGHT_LIGHT}
    if art in small_sizes.TILE:
        # Pale glass has only the night to stand out from in these, and a title bar can be light.
        picture = {place: drawing.GLASS_EDGE if colour == drawing.GLASS else colour for place, colour in picture.items()}
    columns, rows = {x for x, _ in picture}, {y for _, y in picture}
    left = (size // scale - (max(columns) + 1 - min(columns))) // 2 - min(columns)
    top = (size // scale - (max(rows) + 1 - min(rows))) // 2 - min(rows)

    def paint(x: int, y: int) -> RGBA:
        colour = picture.get((x // scale - left, y // scale - top))
        return rgba(colour) if colour else CLEAR

    return png(size, size, paint)


def mark(size: int, ink: set[drawing.Square], colour: RGBA, scale: int = 1, margin: int = 0) -> bytes:
    return png(size, size, lambda x, y: colour if ((x - margin) // scale, (y - margin) // scale) in ink else CLEAR)


def ico(pictures: dict[int, bytes]) -> bytes:
    """A Windows icon file of PNG pictures by pixel size, smallest first."""
    sizes = sorted(pictures)
    entries, images = b"", b""
    start = 6 + 16 * len(sizes)
    for size in sizes:
        # An entry's width and height are single bytes, and 0 stands for 256.
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(pictures[size]), start + len(images))
        images += pictures[size]
    return struct.pack("<HHH", 0, 1, len(sizes)) + entries + images


def tab_ink(size: int) -> set[drawing.Square]:
    """The calm mark for a browser tab. At 48 px the drawing itself fits, one pixel a square."""
    if size in small_sizes.TAB:
        return small_sizes.stamp(small_sizes.TAB[size], size)
    left, top, view = drawing.VIEW
    margin = (size - view) // 2
    return {(x - left + margin, y - top + margin) for x, y in drawing.mark()}


def _fill(colour: str) -> str:
    """A colour as an SVG fill. The part that shows through is an opacity, which every viewer reads."""
    *_, alpha = rgba(colour)
    return f'fill="{colour[:7]}"' + (f' fill-opacity="{alpha / 255:.3f}"' if alpha < 255 else "")


def _runs(picture: drawing.Picture, left: int, top: int, width: int, height: int) -> list[str]:
    """A part of a picture as vectors: one rectangle for each run of squares of a colour."""
    runs = []
    for y in range(top, top + height):
        x = left
        while x < left + width:
            start, colour = x, picture.get((x, y))
            while x < left + width and picture.get((x, y)) == colour:
                x += 1
            if colour:
                runs.append(f'    <rect x="{start}" y="{y}" width="{x - start}" height="1" {_fill(colour)}/>')
    return runs


def light() -> bytes:
    """Him as he stands in the app icon, with no tile: only his glow, which lets any page through."""
    picture = drawing.figure(drawing.ICON, drawing.ICON_MIDDLE)
    columns, rows = {x for x, _ in picture}, {y for _, y in picture}
    left, top = min(columns), min(rows)
    width, height = max(columns) + 1 - left, max(rows) + 1 - top
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{2 * width}" height="{2 * height}" '
        f'viewBox="{left} {top} {width} {height}" role="img" aria-label="RoleBand">',
        '  <g shape-rendering="crispEdges">',
        *_runs(picture, left, top, width, height),
        "  </g>",
        "</svg>",
        "",
    ]).encode()


def logo() -> bytes:
    """The app icon as a vector file."""
    left, top, view = drawing.VIEW
    ground = drawing.GROUND_ROW
    box = f'x="{left}" y="{top}" width="{view}" height="{view}"'
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="90" height="90" viewBox="{left} {top} {view} {view}" '
        'role="img" aria-label="RoleBand">',
        f'  <clipPath id="tile"><rect {box} rx="{view * CORNER:.2f}"/></clipPath>',
        '  <g clip-path="url(#tile)" shape-rendering="crispEdges">',
        f'    <rect {box} fill="{drawing.NIGHT}"/>',
        f'    <rect x="{left}" y="{ground}" width="{view}" height="{top + view - ground}" fill="{drawing.GROUND}"/>',
        *_runs(drawing.picture(), left, top, view, view),
        "  </g>",
        "</svg>",
        "",
    ]
    return "\n".join(lines).encode()


def _picture(width: int, height: int, picture: drawing.Picture) -> bytes:
    return png(width, height, lambda x, y: rgba(picture[x, y]) if (x, y) in picture else CLEAR)


def _sheet(name: str, pictures: list[drawing.Picture], plays: dict[str, object], shadow: drawing.Picture,
           width: int, height: int) -> dict[str, bytes]:
    """The frames side by side, what to play from them, and the shadow that lies under each."""
    side_by_side = {(x + number * width, y): colour for number, picture in enumerate(pictures) for (x, y), colour in picture.items()}
    return {f"{name}.png": _picture(width * len(pictures), height, side_by_side),
            f"{name}.json": (json.dumps(plays, indent=1) + "\n").encode(),
            f"{name}-shadow.png": _picture(width, height, shadow)}


def moving_files() -> dict[str, bytes]:
    """His sheet for a page or a panel, his small one for the top bar, and the letters that land by him."""
    light = _sheet("light", *moving.sheet(), moving.shadow(), moving.WIDTH, moving.HEIGHT)
    small = _sheet("light-small", *small_light.sheet(), small_light.shadow(), small_light.WIDTH, small_light.HEIGHT)
    out = {f"{MAC_RESOURCES}/{name}": data for name, data in light.items()}
    # The dashboard reads what to play as it is built, and the pictures from its server.
    out |= {f"{DASHBOARD_UI if name.endswith('.json') else DASHBOARD_PUBLIC}/{name}": data for name, data in (light | small).items()}
    for name, (wide, tall, lean) in moving.LETTERS.items():
        letter = drawing.letter(wide, tall, lean)
        # The dashboard flies the finished letter; the ones that grow as they fall wait for an app.
        folder = DASHBOARD_PUBLIC if name == "letter" else f"{ICONS}/moving"
        out[f"{folder}/{name}.png"] = _picture(max(x for x, _ in letter) + 1, tall, letter)
    return out


def windows_files() -> dict[str, bytes]:
    """The package's logos, the icons and the mark of the app's windows, and the notification area's marks."""
    app = {size: windows_icon(size, *how) for size, how in WINDOWS_APP.items()}
    out = {f"{WINDOWS}/RoleBand.App/RoleBand.ico": ico({size: app[size] for size in WINDOWS_ICO}),
           f"{WINDOWS}/RoleBand.App/TitleBar.ico": ico({size: windows_mark(size, *how) for size, how in WINDOWS_TITLE_BAR.items()}),
           f"{WINDOWS}/RoleBand.App/AppMark.png": windows_mark(*WINDOWS_MARK)}
    for size in WINDOWS_TARGETS:
        out |= {f"{WINDOWS}/Assets/Square44x44Logo.targetsize-{size}{form}.png": app[size] for form in WINDOWS_FORMS}
    for name, scales in WINDOWS_LOGOS.items():
        out[f"{WINDOWS}/Assets/{name}.png"] = app[scales[100]]
        out |= {f"{WINDOWS}/Assets/{name}.scale-{scale}.png": app[size] for scale, size in scales.items()}
    # App Installer shows this one on the accent colour, which would show through a margin or a corner.
    out[f"{WINDOWS}/Assets/StoreLogo.png"] = windows_icon(200, 0, "full", 4, 14, corner=0)
    for state, sizes in small_sizes.TRAY.items():
        drawn = {size: small_sizes.stamp(parts, size) for size, parts in sizes.items()}
        for taskbar, colour in TRAY_INK.items():
            frames = {size: mark(size, ink, colour) for size, ink in drawn.items()}
            for size, (base, scale) in TRAY_SCALED.items():
                frames[size] = mark(size, drawn[base], colour, scale, (size - base * scale) // 2)
            out[f"{WINDOWS}/RoleBand.App/Tray/tray-{taskbar}-{state}.ico"] = ico(frames)
    return out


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
    out[f"{ICONS}/logo.svg"] = logo()
    out[f"{ICONS}/light.svg"] = light()
    return out | windows_files() | moving_files()


def main() -> None:
    written = files()
    for path, data in written.items():
        target = ROOT / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    print(f"Wrote {len(written)} files")


if __name__ == "__main__":
    main()
