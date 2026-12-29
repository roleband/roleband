"""The icon files are what `brand/write_icons.py` draws, and each still says what it is for.

The first tests draw every file again and compare it with the committed one. They compare
pixels, not bytes, because two builds of zlib may pack the same pixels differently. The rest
read the committed files alone, so a mistake in the drawing cannot pass by being committed.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import sys
import zlib
from itertools import combinations
from pathlib import Path
from xml.etree import ElementTree

import pytest

ROOT = Path(__file__).resolve().parents[2]
BRAND = ROOT / "brand"
ICONS = BRAND / "icons"
#: The Mac app's resources: the drawn files, and its words, which come from the dashboard.
MAC = ROOT / "launcher/macos/Sources/LauncherCore/Resources"
ICONSET = ICONS / "mac/RoleBandLauncher.iconset"
#: Every PNG at the top of the dashboard's public folder is drawn here.
DASHBOARD = ROOT / "dashboard/public"
#: What the dashboard plays from its sheet, which it reads as it is built.
PLAY_LIST = ROOT / "dashboard/src/ui/light.json"
#: The same for the smaller sheet, whose first frame is the mark in the rail.
SMALL_PLAY_LIST = ROOT / "dashboard/src/ui/light-small.json"
MOVING = ICONS / "moving"
#: The Windows app's package logos, the icon of its windows, and its notification area marks.
WINDOWS = ROOT / "launcher/windows"
ASSETS, APP_ICO, TRAY = WINDOWS / "Assets", WINDOWS / "RoleBand.App/RoleBand.ico", WINDOWS / "RoleBand.App/Tray"
#: Him with no tile: the icon of a title bar, and the mark inside the app's windows.
TITLE_BAR_ICO, APP_MARK = WINDOWS / "RoleBand.App/TitleBar.ico", WINDOWS / "RoleBand.App/AppMark.png"
TRAY_STATES = ("ready", "scanning", "paused", "attention", "stopped", "update")
TRAY_SIZES = (16, 20, 24, 28, 32, 40, 48)
STATES = ("calm", "looking", "needs-you", "asleep")
#: How many marks lead into each state before its own rests.
LEAD_IN = {"calm": 1, "looking": 2, "needs-you": 1, "asleep": 1}

Pixels = dict[tuple[int, int], tuple[int, ...]]


def read_png(data: bytes) -> tuple[int, int, Pixels]:
    """Size and RGBA pixels of a PNG whose rows are stored unfiltered, as the script writes them.

    A file a viewer could refuse is refused here: every chunk whole and true to its checksum,
    and IEND the last thing in it."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    at, packed, header, kind = 8, b"", b"", b""
    while at < len(data):
        if kind == b"IEND" or len(data) < at + 12:
            raise ValueError("data after the last chunk" if kind == b"IEND" else "a chunk is cut off")
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        body, checksum = data[at + 8:at + 8 + length], data[at + 8 + length:at + 12 + length]
        if checksum != struct.pack(">I", zlib.crc32(kind + body)):
            raise ValueError(f"chunk {kind.decode('latin-1')} fails its checksum")
        header = body if kind == b"IHDR" else header
        packed += body if kind == b"IDAT" else b""
        at += 12 + length
    if kind != b"IEND":
        raise ValueError("no end chunk")
    width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", header)
    assert (depth, colour, interlace) == (8, 6, 0), "not 8-bit RGBA"
    raw, stride = zlib.decompress(packed), width * 4 + 1
    assert not any(raw[y * stride] for y in range(height)), "a filtered row"
    return width, height, {
        (x, y): tuple(raw[y * stride + 1 + x * 4:y * stride + 5 + x * 4]) for y in range(height) for x in range(width)
    }


def read_ico(data: bytes) -> dict[int, tuple[int, int, Pixels]]:
    """The pictures of a Windows icon file by the width its directory gives, which must be in order
    and point at PNGs that fill the rest of the file."""
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    if (reserved, kind) != (0, 1) or not count:
        raise ValueError("not an icon file")
    out, end = {}, 6 + 16 * count
    for at in range(6, end, 16):
        width, height, _, _, planes, depth, length, start = struct.unpack("<BBBBHHII", data[at:at + 16])
        if (width, planes, depth) != (height, 1, 32) or start != end:
            raise ValueError("a bad entry")
        end = start + length
        out[width or 256] = read_png(data[start:end])
    if end != len(data) or list(out) != sorted(out):
        raise ValueError("entries out of order, or data after the last picture")
    return out


def pixels(path: Path) -> Pixels:
    return read_png(path.read_bytes())[2]


def ink(path: Path) -> set[tuple[int, int]]:
    return {place for place, value in pixels(path).items() if value[3]}


@pytest.fixture(scope="module")
def drawn() -> dict[str, bytes]:
    """Every file as the script draws it now."""
    sys.path.insert(0, str(BRAND))
    try:
        import write_icons
        return write_icons.files()
    finally:
        sys.path.remove(str(BRAND))


def committed_files(root: Path) -> dict[str, bytes]:
    """The files the script owns: all of `brand/icons/`, the dashboard's pictures and what it plays
    from them, the Mac app's resources but for its words, and the Windows app's icons."""
    places = [*(root / ICONS.relative_to(ROOT)).rglob("*"), *(root / DASHBOARD.relative_to(ROOT)).glob("*.png"),
              root / PLAY_LIST.relative_to(ROOT), root / SMALL_PLAY_LIST.relative_to(ROOT),
              *(root / MAC.relative_to(ROOT)).glob("*"), *(root / ASSETS.relative_to(ROOT)).glob("*"),
              *(root / TRAY.relative_to(ROOT)).glob("*"), *(root / path.relative_to(ROOT) for path in (APP_ICO, TITLE_BAR_ICO, APP_MARK))]
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in places
            if path.is_file() and path.name != ".DS_Store" and not re.fullmatch(r"copy\.[\w-]+\.json", path.name)}


def drift(drawn: dict[str, bytes], root: Path) -> list[str]:
    """What differs between the drawn files and the committed ones under a root."""
    committed = committed_files(root)
    problems = [f"{name}: not committed" for name in drawn.keys() - committed.keys()]
    problems += [f"{name}: no longer drawn" for name in committed.keys() - drawn.keys()]
    for name in drawn.keys() & committed.keys():
        read = {"png": read_png, "ico": read_ico}.get(name.rpartition(".")[2], bytes)
        try:
            if drawn[name] != committed[name] and read(drawn[name]) != read(committed[name]):
                problems.append(f"{name}: differs from the drawing")
        except ValueError as reason:
            problems.append(f"{name}: {reason}")
    return sorted(problems)


@pytest.fixture
def copied(tmp_path) -> Path:
    """A root holding a copy of the committed files, to damage."""
    for name, data in committed_files(ROOT).items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
    return tmp_path


def test_every_committed_icon_is_what_the_script_draws(drawn):
    assert drift(drawn, ROOT) == [], "run `python brand/write_icons.py` and look at the result"


def test_an_edited_a_missing_and_a_stray_icon_are_each_reported(drawn, copied):
    """The control for the test above."""
    mac = MAC.relative_to(ROOT).as_posix()
    shutil.copy(copied / mac / "menu-bar-calm-18.png", copied / mac / "menu-bar-asleep-18.png")
    (copied / mac / "roleband-mark.pdf").write_bytes(b"")
    (copied / "brand/icons/logo.svg").unlink()
    (copied / "dashboard/public/old.png").write_bytes(b"")
    tray = TRAY.relative_to(ROOT).as_posix()
    shutil.copy(copied / tray / "tray-dark-ready.ico", copied / tray / "tray-light-ready.ico")
    whole = (copied / tray / "tray-dark-paused.ico").read_bytes()
    (copied / tray / "tray-dark-paused.ico").write_bytes(whole + b"\0")
    assert drift(drawn, copied) == [
        "brand/icons/logo.svg: not committed", "dashboard/public/old.png: no longer drawn",
        f"{mac}/menu-bar-asleep-18.png: differs from the drawing", f"{mac}/roleband-mark.pdf: no longer drawn",
        f"{tray}/tray-dark-paused.ico: entries out of order, or data after the last picture",
        f"{tray}/tray-light-ready.ico: differs from the drawing",
    ]


def test_a_damaged_png_is_reported_though_its_pixels_are_right(drawn, copied):
    mac = MAC.relative_to(ROOT).as_posix()
    calm, looking, needs, asleep = (f"{mac}/menu-bar-{state}-18.png" for state in STATES)
    checksum = 8 + 8 + 13  # the signature, then IHDR's length, name and 13 bytes
    whole = drawn[calm]
    damaged = {
        calm: (whole[:checksum] + bytes([whole[checksum] ^ 1]) + whole[checksum + 1:], "chunk IHDR fails its checksum"),
        looking: (drawn[looking][:-12], "no end chunk"),
        needs: (drawn[needs][:-3], "a chunk is cut off"),
        asleep: (drawn[asleep] + bytes(12), "data after the last chunk"),
    }
    for name, (data, _) in damaged.items():
        (copied / name).write_bytes(data)
    assert drift(drawn, copied) == sorted(f"{name}: {reason}" for name, (_, reason) in damaged.items())


def test_every_icon_has_the_pixel_size_its_name_promises():
    marks = [f"{state}{lead}" for state in STATES
             for lead in ("", *(f"-from-{number}" for number in range(1, LEAD_IN[state] + 1)))] + ["update"]
    expected = {MAC / f"menu-bar-{mark}-18{suffix}.png": size
                for mark in marks for suffix, size in (("", 18), ("@2x", 36))}
    expected |= {ICONSET / f"icon_{base}x{base}{suffix}.png": base * scale
                 for base in (16, 32, 128, 256, 512) for suffix, scale in (("", 1), ("@2x", 2))}
    expected |= {DASHBOARD / f"tab-{size}.png": size for size in (16, 32, 48)}
    expected |= {DASHBOARD / "apple-touch-icon.png": 180, DASHBOARD / "icon-192.png": 192,
                 DASHBOARD / "icon-512.png": 512, DASHBOARD / "icon-maskable-512.png": 512}
    expected |= {ASSETS / f"Square44x44Logo.targetsize-{size}{form}.png": size
                 for size in (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 256)
                 for form in ("", "_altform-unplated", "_altform-lightunplated")}
    for name, sizes in (("Square44x44Logo", (44, 55, 66, 88, 176)), ("Square150x150Logo", (150, 188, 225, 300, 600))):
        expected |= {ASSETS / f"{name}.scale-{scale}.png": size for scale, size in zip((100, 125, 150, 200, 400), sizes, strict=True)}
        expected[ASSETS / f"{name}.png"] = sizes[0]
    # One unqualified file: App Installer draws a logo qualified by scale as a small picture in an accent tile.
    expected[ASSETS / "StoreLogo.png"] = 200
    expected[APP_MARK] = 80
    drawn = {ROOT / name for name in committed_files(ROOT) if name.endswith(".png")}
    assert drawn - set(MOVING.iterdir()) - {path for folder in (MAC, DASHBOARD) for path in folder.glob("l*.png")} == set(expected)
    for path, size in expected.items():
        assert read_png(path.read_bytes())[:2] == (size, size), path.name


@pytest.mark.parametrize("path", sorted(MAC.glob("menu-bar-*.png")), ids=lambda path: path.stem)
def test_a_menu_bar_mark_is_black_on_nothing_so_macos_can_tint_it(path):
    assert set(pixels(path).values()) == {(0, 0, 0, 0), (0, 0, 0, 255)}


@pytest.mark.parametrize("suffix", ["", "@2x"])
def test_a_mark_on_the_way_into_a_state_never_shows_the_sign_before_the_mark_does(suffix):
    """The lead-in is on screen for a tenth of a second; its last picture lacks only the sign."""
    for state in ("needs-you", "asleep", "looking"):
        rests = ink(MAC / f"menu-bar-{state}-18{suffix}.png")
        last = ink(MAC / f"menu-bar-{state}-from-{LEAD_IN[state]}-18{suffix}.png")
        assert last < rests, state


def test_the_mac_app_and_the_dashboard_play_the_same_sheet():
    for name in ("light.png", "light-shadow.png"):
        assert (MAC / name).read_bytes() == (DASHBOARD / name).read_bytes(), name
    assert (MAC / PLAY_LIST.name).read_bytes() == PLAY_LIST.read_bytes()


@pytest.mark.parametrize("suffix", ["", "@2x"])
def test_no_two_states_can_be_mistaken_for_each_other(suffix):
    """At a glance the shape is all there is, so any two marks differ in a tenth of their ink or more."""
    marks = {state: ink(MAC / f"menu-bar-{state}-18{suffix}.png") for state in STATES}
    for one, other in combinations(STATES, 2):
        different = len(marks[one] ^ marks[other]) / len(marks[one] | marks[other])
        assert different >= 0.1, f"{one} and {other} differ in {different:.0%} of their ink"


def pieces(squares: set[tuple[int, int]]) -> list[set[tuple[int, int]]]:
    """The squares in groups that touch, a corner included, largest first."""
    left, out = set(squares), []
    while left:
        reached = [left.pop()]
        group = set(reached)
        while reached:
            x, y = reached.pop()
            near = {(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)} & left
            left -= near
            group |= near
            reached.extend(near)
        out.append(group)
    return sorted(out, key=len, reverse=True)


#: A mark where he is solid, taken apart: him, the holes in him, and the signs beside him.
Apart = tuple[set[tuple[int, int]], set[tuple[int, int]], set[tuple[int, int]]]


def apart(mark: set[tuple[int, int]], size: int) -> Apart:
    him = pieces(mark)[0]
    return him, enclosed(him, size), mark - him


def assert_solid_with_two_eyes(name: str, him: set[tuple[int, int]], holes: set[tuple[int, int]], size: int, asleep: bool,
                               narrowest: float) -> None:
    """As an outline he is too faint to find among the icons around him. `narrowest` is a share of the square."""
    wide = max(x for x, _ in him) + 1 - min(x for x, _ in him)
    tall = max(y for _, y in him) + 1 - min(y for _, y in him)
    assert len(holes) <= 0.25 * len(him), f"{name} is not solid"
    assert wide >= narrowest * size and tall >= (0.6 if asleep else 0.9) * size, f"{name} is small"
    eyes = pieces(holes)
    assert len(eyes) == 2 and len(eyes[0]) == len(eyes[1]), f"{name} has {len(eyes)} holes"
    assert len(holes) >= (0.02 if asleep else 0.09) * len(him), f"the eyes of {name} are too small to see"


def assert_he_keeps_his_place(marks: dict[str, Apart], calm: str, asleep: str) -> None:
    """One shape in one place, lower only asleep, with every sign to his right."""
    shapes = {name: him | holes for name, (him, holes, _) in marks.items()}
    for name, shape in shapes.items():
        assert shape == shapes[asleep if name.startswith(asleep) else calm], f"{name} moves him"
    assert min(y for _, y in shapes[asleep]) > min(y for _, y in shapes[calm]), "asleep he settles down"
    assert max(y for _, y in shapes[asleep]) == max(y for _, y in shapes[calm]), "he sleeps off the ground"
    middle = (min(x for x, _ in shapes[calm]) + max(x for x, _ in shapes[calm])) / 2
    for name, (_, _, sign) in marks.items():
        for x, y in sign:
            # His tip is narrower than he is, so a sign may stand over his side, never over or left of him.
            beside = max((column for column, row in shapes[name] if row == y), default=middle)
            assert x > beside, f"the sign of {name} at {x}, {y} is not to his right"
    assert len(marks[calm][2]) <= 0.05 * len(shapes[calm]), "at rest there is more than sparks beside him"


def menu_bar(suffix: str) -> dict[str, Apart]:
    """Each menu bar mark, the ones on the way in too."""
    return {path.stem.removeprefix("menu-bar-").removesuffix(f"-18{suffix}"): apart(ink(path), 36 if suffix else 18)
            for path in MAC.glob(f"menu-bar-*-18{suffix}.png")}


@pytest.mark.parametrize("suffix", ["", "@2x"])
def test_in_the_menu_bar_he_is_solid_with_two_eyes_cut_out(suffix):
    for name, (him, holes, _) in menu_bar(suffix).items():
        assert_solid_with_two_eyes(name, him, holes, 36 if suffix else 18, name.startswith("asleep"), narrowest=0.7)


@pytest.mark.parametrize("suffix", ["", "@2x"])
def test_in_the_menu_bar_he_keeps_his_shape_and_place_and_signs_stand_to_his_right(suffix):
    marks = menu_bar(suffix)
    assert_he_keeps_his_place(marks, "calm", "asleep")
    # He carries nothing there: on the way into a state he is alone.
    assert not any(marks[f"{state}-from-1"][2] for state in STATES)
    assert marks["calm"][2] < marks["update"][2], "the arrow is added to the calm mark"
    assert marks["calm"][1] == marks["needs-you"][1] == marks["update"][1] != marks["looking"][1], "only looking turns his eyes"


#: The forms of a Windows target size are one picture; `test_the_windows_forms_...` holds them to it.
COLOUR_ICONS = sorted([*ICONSET.glob("*.png"), *DASHBOARD.glob("icon-*.png"), DASHBOARD / "apple-touch-icon.png",
                       *(path for path in ASSETS.glob("*.png") if "_altform" not in path.stem)])
CORAL, EDGE, FACE, EYE = (0xEC, 0x5A, 0x48), (0xFF, 0x9A, 0x3C), (0xFF, 0xEC, 0x9A), (0x15, 0x12, 0x1B)
CHEEK, GLASS, POLE, NIGHT = (0xFF, 0x7A, 0x5C), (0xFF, 0xF3, 0xC4), (0x7C, 0x8E, 0xA6), (0x0C, 0x1B, 0x2A)
GLASS_SIDE, METAL, EDGE_SHADE = (0xE3, 0xC0, 0x6A), (0x4B, 0x5B, 0x70), (0xF4, 0x85, 0x2B)


@pytest.mark.parametrize("path", COLOUR_ICONS, ids=lambda path: path.stem)
def test_every_icon_on_a_tile_shows_him_whole_with_his_lantern_lit(path):
    places: dict[tuple[int, ...], list[tuple[int, int]]] = {}
    for place, (*rgb, alpha) in pixels(path).items():
        if alpha == 255:
            places.setdefault(tuple(rgb), []).append(place)
    for name, colour in (("coral tip", CORAL), ("edge", EDGE), ("face", FACE), ("eyes", EYE), ("cheeks", CHEEK),
                         ("lantern glass", GLASS), ("pole", POLE), ("night", NIGHT)):
        assert colour in places, f"no {name}"
    # Every pixel is a whole square of the drawing: a blended one would add colours to the palette.
    assert len(places) <= 24, "the drawing is blurred"
    assert min(x for x, _ in places[GLASS]) > min(x for x, _ in places[EYE]), "the lantern is on his other side"
    assert max(y for _, y in places[GLASS]) < min(y for _, y in places[EYE]), "the lantern hangs below his eyes"


@pytest.mark.parametrize("size", [16, 32, 48])
def test_in_a_browser_tab_he_is_in_his_colours_and_as_tall_as_the_square_with_two_sparks(size):
    shown = {place: tuple(rgb) for place, (*rgb, alpha) in pixels(DASHBOARD / f"tab-{size}.png").items() if alpha}
    assert {alpha for *_, alpha in pixels(DASHBOARD / f"tab-{size}.png").values()} == {0, 255}, "a tile, a glow or a blurred edge"
    colours = set(shown.values())
    assert {CORAL, EDGE, EDGE_SHADE, FACE, EYE, CHEEK, (255, 255, 255)} <= colours, "a part or the light in his eyes is missing"
    assert not {GLASS, POLE, METAL, NIGHT} & colours, "there is no room for the lantern or a tile"
    him, *sparks = pieces(set(shown))
    assert {y for _, y in him} == set(range(size)), "he is shorter than the square"
    assert max(x for x, _ in him) + 1 - min(x for x, _ in him) >= 0.75 * size, "the sparks took his room"
    assert not enclosed(him, size), "the strip shows through him"
    near, far = sparks
    assert len(near) > len(far), "each spark is smaller than the last"
    for spark in (near, far):
        wide, tall = (max(line) + 1 - min(line) for line in zip(*spark, strict=True))
        assert wide * tall == len(spark) and wide == tall, "a spark is cut off"
    assert min(x for x, _ in far) > max(x for x, _ in near) and max(y for _, y in far) < min(y for _, y in near), "they rise to his right"
    # A yellow spark is all but lost on a white strip.
    assert {shown[place] for place in near | far} == {EDGE}
    for x, y in near | far:
        assert x > max(column for column, row in him if row == y), "a spark lies over him"
    columns = {x for x, _ in shown}
    assert abs(min(columns) - (size - 1 - max(columns))) <= 1, "the picture is off the middle"
    eyes = pieces({place for place, colour in shown.items() if colour == EYE})
    assert len(eyes) == 2 and len(eyes[0]) == len(eyes[1])


#: Tab strips a browser draws: dark, light, the tab in front on each, and strips in a theme's colour.
TAB_STRIPS = [(0x20, 0x21, 0x24), (0x35, 0x36, 0x3A), (0xDE, 0xE1, 0xE6), (0xFF, 0xFF, 0xFF), (0x2C, 0x1C, 0x10), (0x6E, 0x38, 0x12)]


def seen_on(mark: Pixels, strip: tuple[int, int, int]) -> float:
    """The share of a picture's square that stands apart from the strip behind it."""
    return sum(alpha == 255 and contrast(tuple(rgb), strip) >= 3 for *rgb, alpha in mark.values()) / len(mark)


@pytest.mark.parametrize("strip", TAB_STRIPS, ids=lambda strip: "{:02X}{:02X}{:02X}".format(*strip))
@pytest.mark.parametrize("size", [16, 32, 48])
def test_one_tab_icon_can_be_seen_on_a_strip_of_any_colour(size, strip):
    """On a dark strip his body stands out. On a light one his orange differs in colour more than in
    brightness, so his eyes have to be large enough to find him by."""
    needed = 0.08 if luminance(strip) > 0.5 else 0.35
    assert seen_on(pixels(DASHBOARD / f"tab-{size}.png"), strip) >= needed


def test_a_mark_in_one_ink_would_be_lost_on_a_strip_of_its_own_shade():
    """Why the tab shows his colours: the solid marks by the Windows clock need a file for each shade."""
    for taskbar, strip in (("dark", (0xFF, 0xFF, 0xFF)), ("light", (0x20, 0x21, 0x24))):
        assert seen_on(read_ico((TRAY / f"tray-{taskbar}-ready.ico").read_bytes())[32][2], strip) == 0


def test_a_tile_has_round_corners_and_a_system_cut_icon_fills_its_square():
    for path in COLOUR_ICONS:
        size, _, value = read_png(path.read_bytes())
        corners = {value[x, y][3] for x in (0, size - 1) for y in (0, size - 1)}
        cut_by_the_system = path.stem in ("apple-touch-icon", "icon-maskable-512", "StoreLogo")
        assert corners == ({255} if cut_by_the_system else {0}), path.name
        if cut_by_the_system:
            assert all(alpha == 255 for *_, alpha in value.values()), path.name


def test_no_edge_of_a_tile_cuts_him():
    """Only his light may run off a tile. A drawing set too large, or a margin too wide, loses the
    pole's top or a hand first."""
    his = {CORAL, EDGE, CHEEK, METAL}
    for path in COLOUR_ICONS:
        size, _, value = read_png(path.read_bytes())
        solid = {place for place, colour in value.items() if colour[3]}
        first, last = min(x for x, _ in solid), max(x for x, _ in solid)
        edge = {value[x, y][:3] for x, y in solid if x in (first, last)}
        assert not edge & his or size <= 32, path.name
        # The hook of the pole is over the lantern, so its top row is thin: never the lantern's cap.
        top = [value[x, first][:3] for x in range(first, last + 1)]
        assert METAL not in top and top.count(POLE) <= (last - first + 1) * 0.3, path.name


def test_the_windows_forms_and_the_icon_of_its_windows_are_the_same_pictures():
    for path in ASSETS.glob("*_altform-*.png"):
        assert path.read_bytes() == (ASSETS / f"{path.stem.partition('_')[0]}.png").read_bytes(), path.name
    icon = read_ico(APP_ICO.read_bytes())
    assert list(icon) == [16, 20, 24, 32, 40, 48, 64, 256]
    for size, picture in icon.items():
        assert picture == read_png((ASSETS / f"Square44x44Logo.targetsize-{size}.png").read_bytes()), size


def not_him_alone(size: int, value: Pixels) -> list[str]:
    """What keeps a picture from being him whole, in the middle of a clear square, with nothing behind him."""
    solid = {place: colour[:3] for place, colour in value.items() if colour[3]}
    problems = [] if {colour[3] for colour in value.values()} == {0, 255} else ["see-through"]
    problems += [f"no {name}" for name, colour in (("tip", CORAL), ("edge", EDGE), ("face", FACE), ("eyes", EYE), ("cheeks", CHEEK),
                                                   ("pole", POLE), ("glass sides", GLASS_SIDE)) if colour not in solid.values()]
    # Everything of him is bright, or one of these three darks. Night, ground and the light on them are none.
    if any(max(colour) < 0x70 and colour not in (EYE, METAL, (0x2B, 0x34, 0x42)) for colour in solid.values()):
        problems.append("night behind him")
    for axis in (0, 1):
        before, after = min(place[axis] for place in solid), size - 1 - max(place[axis] for place in solid)
        if before < 1 or after < 1:
            problems.append("cut at the edge")
        if abs(before - after) > 2:
            problems.append("out of the middle")
    return problems


def test_in_the_windows_of_the_windows_app_he_has_no_tile():
    icon = read_ico(TITLE_BAR_ICO.read_bytes())
    assert list(icon) == [16, 20, 24, 28, 32, 40, 48, 56, 64]
    for size, (width, height, value) in icon.items():
        assert (width, height) == (size, size)
        assert not_him_alone(size, value) == [], size
    # Windows draws a title bar's icon from the picture of twice its size.
    for size in (16, 20, 24, 28):
        half, double = icon[size][2], icon[2 * size][2]
        assert all(double[x, y] == half[x // 2, y // 2] for x, y in double), size
    assert not_him_alone(80, pixels(APP_MARK)) == []
    # The same check refuses the app icon, whose tile is what a grey window must not show.
    for size, (_, _, value) in read_ico(APP_ICO.read_bytes()).items():
        assert "night behind him" in not_him_alone(size, value), size


def test_nothing_of_him_leaves_the_circle_a_maskable_icon_keeps():
    """A launcher may cut the icon to a circle of 80% of its side."""
    his = {CORAL, EDGE, FACE, EYE, CHEEK, GLASS, POLE, (0x4B, 0x5B, 0x70), (0x2B, 0x34, 0x42), (0xFF, 0xD8, 0x4A)}
    for (x, y), (*rgb, _) in pixels(DASHBOARD / "icon-maskable-512.png").items():
        if tuple(rgb) in his:
            assert (x + 0.5 - 256) ** 2 + (y + 0.5 - 256) ** 2 <= 204.8**2, (x, y)


def vector_squares(name: str) -> tuple[list[int], dict[tuple[int, int], tuple[str, float]]]:
    """A vector file's view, and the colour and opacity of each square it paints."""
    root = ElementTree.parse(ICONS / name).getroot()
    painted: dict[tuple[int, int], tuple[str, float]] = {}
    for rect in root.find("{http://www.w3.org/2000/svg}g"):
        x, y, width, height = (int(rect.attrib[key]) for key in ("x", "y", "width", "height"))
        seen = rect.attrib["fill"], float(rect.attrib.get("fill-opacity", 1))
        painted |= {(column, row): seen for row in range(y, y + height) for column in range(x, x + width)}
    return [int(value) for value in root.attrib["viewBox"].split()], painted


def test_the_logo_is_the_app_icon_square_for_square():
    (left, top, side, _), painted = vector_squares("logo.svg")
    assert len(painted) == side * side
    # The touch icon draws the same view at four pixels a square, with no corners cut.
    touch = pixels(DASHBOARD / "apple-touch-icon.png")
    for (column, row), seen in painted.items():
        *rgb, _ = touch[(column - left) * 4 + 1, (row - top) * 4 + 1]
        assert seen == ("#{:02X}{:02X}{:02X}".format(*rgb), 1), (column, row)


def test_the_picture_in_the_readme_is_him_with_no_tile():
    """A tile would be a box on every page theme but its own."""
    (left, top, width, height), painted = vector_squares("light.svg")
    _, tile = vector_squares("logo.svg")
    solid = {square: colour for square, (colour, opacity) in painted.items() if opacity == 1}
    glow = {opacity for _, opacity in painted.values() if opacity < 1}
    # Every solid square is his, as in the app icon, but for the amber sides of the glass.
    assert {colour for square, colour in solid.items() if tile[square][0] != colour} == {"#E3C06A"}
    assert {EDGE, EYE, CORAL, CHEEK, GLASS, POLE} <= {tuple(bytes.fromhex(colour[1:])) for colour in solid.values()}
    assert glow and max(glow) < 0.5
    corners = {(x, y) for x in (left, left + width - 1) for y in (top, top + height - 1)}
    assert not corners & painted.keys()

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    shown = re.search(r'<img alt="" src="brand/icons/light\.svg" width="(\d+)" height="(\d+)">', readme)
    assert shown and (int(shown[1]), int(shown[2])) == (2 * width, 2 * height)


# --- the Windows notification area ---


def tray(taskbar: str, state: str) -> dict[int, set[tuple[int, int]]]:
    """The ink of each picture in a notification area file, which must have the taskbar's one ink."""
    colour = {"light": (0x1A, 0x1A, 0x1A, 255), "dark": (255, 255, 255, 255)}[taskbar]
    out = {}
    for size, (width, height, value) in read_ico((TRAY / f"tray-{taskbar}-{state}.ico").read_bytes()).items():
        assert (width, height) == (size, size)
        assert set(value.values()) == {(0, 0, 0, 0), colour}, f"{taskbar} {state} {size}"
        out[size] = {place for place, seen in value.items() if seen[3]}
    return out


def test_a_tray_mark_is_one_shape_in_dark_ink_and_in_white_at_every_scale():
    assert {path.name for path in TRAY.iterdir()} == {f"tray-{taskbar}-{state}.ico" for taskbar in ("dark", "light") for state in TRAY_STATES}
    for state in TRAY_STATES:
        dark, light = tray("dark", state), tray("light", state)
        assert dark == light and tuple(dark) == TRAY_SIZES, state


@pytest.mark.parametrize("size", TRAY_SIZES)
def test_no_two_tray_states_can_be_mistaken_for_each_other(size):
    marks = {state: tray("dark", state)[size] for state in TRAY_STATES}
    for one, other in combinations(TRAY_STATES, 2):
        different = len(marks[one] ^ marks[other]) / len(marks[one] | marks[other])
        assert different >= 0.1, f"{one} and {other} differ in {different:.0%} of their ink"


@pytest.mark.parametrize("size", TRAY_SIZES)
def test_a_tray_sign_stands_clear_of_him_and_says_what_it_should(size):
    """A sign that touched him would read as a part of him."""
    square = {40: 2, 48: 2}.get(size, 1)
    signs = {}
    for state in TRAY_STATES:
        him, _, signs[state] = apart(tray("dark", state)[size], size)
        near = {(x + dx * square, y + dy * square) for x, y in signs[state] for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
        assert signs[state] and not near & him, f"the {state} sign is missing or touches him"
    for state in ("attention", "stopped", "update"):
        sign = signs[state]
        rows = sorted({y for _, y in sign})
        gap = rows != list(range(rows[0], rows[-1] + 1))
        assert gap == (state == "attention"), f"{state}: only the exclamation mark has a dot apart"
        turned = {(x, rows[0] + rows[-1] - y) for x, y in sign}
        assert (turned == sign) == (state == "stopped"), f"{state}: only the cross is the same upside down"
        if state == "update":
            # The head is wider than the shaft, and it is the lower half.
            widths = [len({x for x, y in sign if y == row}) for row in rows]
            assert widths.index(max(widths)) >= len(rows) / 2 - 1 and widths[-1] < max(widths), "the arrow points down"


def enclosed(mark: set[tuple[int, int]], size: int) -> set[tuple[int, int]]:
    """The empty pixels that ink closes off from the edge of the picture."""
    empty = {(x, y) for x in range(-1, size + 1) for y in range(-1, size + 1)} - mark
    outside, reached = {(-1, -1)}, [(-1, -1)]
    while reached:
        x, y = reached.pop()
        found = {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)} & empty - outside
        outside |= found
        reached.extend(found)
    return empty - outside


@pytest.mark.parametrize("size", TRAY_SIZES)
def test_by_the_windows_clock_he_is_solid_and_keeps_his_place(size):
    marks = {state: apart(tray("dark", state)[size], size) for state in TRAY_STATES}
    for state, (him, holes, _) in marks.items():
        # At 28 pixels it is the drawing of 24 with a margin round it.
        assert_solid_with_two_eyes(state, him, holes, 24 if size == 28 else size, state == "paused", narrowest=0.65)
    assert_he_keeps_his_place(marks, "ready", "paused")
    awake = {state: holes for state, (_, holes, _) in marks.items() if state != "paused"}
    assert [state for state, eyes in awake.items() if eyes != awake["ready"]] == ["scanning"], "only looking turns his eyes"


# --- his movements: one sheet of frames, and the clips an app plays from it ---

PLAYS = json.loads(PLAY_LIST.read_text(encoding="utf-8"))
CLIPS = PLAYS["clips"]
#: Colours that say one thing: the burning glass, the exclamation mark, the sleeper's letters.
LOW_GLASS, SIGN, SLEEP = (0xF7, 0xE3, 0xA1), (0xCF, 0x7A, 0x00), (0x8A, 0x7F, 0xD6)


@pytest.fixture(scope="module")
def frames() -> list[Pixels]:
    width, height, sheet = read_png((DASHBOARD / "light.png").read_bytes())
    wide = PLAYS["frame"]["width"]
    assert height == PLAYS["frame"]["height"] and width % wide == 0
    out: list[Pixels] = [{} for _ in range(width // wide)]
    for (x, y), value in sheet.items():
        out[x // wide][x % wide, y] = value
    return out


def colours(frame: Pixels) -> set[tuple[int, ...]]:
    return {value[:3] for value in frame.values() if value[3] == 255}


def test_every_clip_plays_frames_the_sheet_has_and_every_frame_is_played(frames):
    played = {index for clip in CLIPS.values() for index, _ in clip["frames"]}
    assert played == set(range(len(frames)))
    for name, clip in CLIPS.items():
        assert clip["still"] in {index for index, _ in clip["frames"]}, name
        # Faster than this reads as a flicker; a loop of one frame would never move.
        assert all(duration >= 80 for _, duration in clip["frames"]), name
        assert not clip["loop"] or len(clip["frames"]) > 1, name


def test_he_stands_in_one_place_in_every_frame_and_nothing_is_cut_off(frames):
    """An app puts his feet on a line and swaps frames, so a frame that shifted would make him jump."""
    width, height = PLAYS["frame"]["width"], PLAYS["frame"]["height"]
    column, ground = PLAYS["stands"]["column"], PLAYS["stands"]["row"]
    for index, frame in enumerate(frames):
        solid = {place for place, value in frame.items() if value[3] == 255}
        him = {(x, y) for x, y in solid if abs(x - column) <= 11}
        assert ground - max(y for _, y in him) in (1, 2, 3), index
        base = [x for x, y in him if y == max(y for _, y in him)]
        assert (min(base) + max(base) + 1) / 2 == column, index
        edge = {(x, y) for (x, y), value in frame.items() if value[3] and (x in (0, width - 1) or y in (0, height - 1))}
        assert not edge, index


def test_a_frame_says_his_state_and_no_other(frames):
    for name, clip in CLIPS.items():
        for index in (clip["still"], clip["frames"][-1][0]):
            seen = colours(frames[index])
            state = {"sign": SIGN in seen, "sleep": SLEEP in seen, "burning": bool({GLASS, LOW_GLASS} & seen)}
            assert state == {
                "sign": name == "needs-you", "sleep": name in ("asleep", "settle"),
                "burning": name not in ("needs-you", "asleep", "settle"),
            }, name
    assert len(CLIPS["needs-you"]["frames"]) == 1, "he does not move while it is the person's turn"


def changed(frames: list[Pixels], clip: str) -> set[tuple[int, int]]:
    """The pixels that differ between any two frames of a clip."""
    first, *others = (frames[index] for index, _ in CLIPS[clip]["frames"])
    return {place for other in others for place in first if first[place] != other[place]}


def test_at_rest_he_stays_where_he_is_and_only_blinks_or_dreams(frames):
    """No work is going on, so nothing of him may move but his eyelids, or the letters while he sleeps."""
    column, ground = PLAYS["stands"]["column"], PLAYS["stands"]["row"]
    blink = changed(frames, "calm")
    assert blink and all(abs(x + 0.5 - column) < 9 and ground - 17 <= y <= ground - 9 for x, y in blink)
    letters = changed(frames, "asleep")
    sleepers = [frames[index] for index, _ in CLIPS["asleep"]["frames"]]
    assert letters and all(any(frame[place][:3] == SLEEP for frame in sleepers) for place in letters)
    # The controls: at work he does move.
    assert any(y > ground - 9 for _, y in changed(frames, "walk-right"))


def test_waking_and_settling_are_one_movement_both_ways():
    wake, settle = ([index for index, _ in CLIPS[name]["frames"]] for name in ("wake", "settle"))
    assert settle[:-1] == wake[::-1]
    assert wake[-1] == CLIPS["calm"]["frames"][0][0], "waking ends where standing begins"
    assert settle[-1] == CLIPS["asleep"]["frames"][0][0], "settling ends where sleep begins"


def luminance(rgb: tuple[int, ...]) -> float:
    red, green, blue = (value / 255 / 12.92 if value <= 10 else ((value / 255 + 0.055) / 1.055) ** 2.4 for value in rgb)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: tuple[int, ...], other: tuple[int, ...]) -> float:
    low, high = sorted((luminance(one), luminance(other)))
    return (high + 0.05) / (low + 0.05)


def over(value: tuple[int, ...], page: tuple[int, ...]) -> tuple[int, ...]:
    """A pixel as it looks on a page."""
    return tuple(round(below + (above - below) * value[3] / 255) for above, below in zip(value[:3], page, strict=True))


DARK_PAGE, LIGHT_PAGE = (0x1B, 0x1B, 0x1B), (0xF9, 0xF9, 0xF9)


def test_whatever_shows_the_page_through_is_his_light_and_can_be_seen_on_a_dark_page(frames):
    """The frames stand on any page with nothing behind them, so no dark see-through pixel may be in them."""
    for index, frame in enumerate(frames):
        through = {value for value in frame.values() if 0 < value[3] < 255}
        assert through and all(red >= green > blue and red == 0xFF for red, green, blue, _ in through), index
        assert max(value[3] for value in through) <= 0.6 * 255, index
    calm = frames[CLIPS["calm"]["still"]]
    near = max(contrast(over(value, DARK_PAGE), DARK_PAGE) for value in calm.values() if 0 < value[3] < 255)
    assert near > 1.7, f"his glow stands out {near:.2f}:1 from a dark page"


@pytest.mark.parametrize("page", [DARK_PAGE, LIGHT_PAGE], ids=["dark", "light"])
def test_what_he_says_can_be_read_on_a_dark_and_on_a_light_page(page):
    assert contrast(SIGN, page) >= 3 and contrast(SLEEP, page) >= 3


def test_burning_glass_has_amber_sides_so_it_holds_on_a_light_page(frames):
    amber = (0xE3, 0xC0, 0x6A)
    for name, burns in (("calm", True), ("look", True), ("asleep", False), ("needs-you", False)):
        assert (amber in colours(frames[CLIPS[name]["still"]])) == burns, name


def test_his_shadow_is_apart_from_him_and_lies_under_his_feet(frames):
    """On a dark page a shadow is a hole in his light, so it is a picture of its own that a light page adds."""
    width, height, shadow = read_png((DASHBOARD / "light-shadow.png").read_bytes())
    assert (width, height) == (PLAYS["frame"]["width"], PLAYS["frame"]["height"])
    dark = {place for place, value in shadow.items() if value[3]}
    column, ground = PLAYS["stands"]["column"], PLAYS["stands"]["row"]
    assert dark and all(ground - 2 <= y <= ground + 2 for _, y in dark)
    assert min(x for x, _ in dark) + max(x for x, _ in dark) + 1 == 2 * column
    assert all(value[3] < 128 and max(value[:3]) < 64 for value in shadow.values() if value[3])


def test_a_letter_grows_as_it_falls_and_is_sealed_and_edged_all_the_way():
    sizes = []
    for name in ("letter-far", "letter-near", "letter-low", "letter"):
        width, height, letter = read_png(((DASHBOARD if name == "letter" else MOVING) / f"{name}.png").read_bytes())
        solid = {place: value[:3] for place, value in letter.items() if value[3]}
        assert (0xFF, 0x7A, 0x5C) in solid.values(), f"{name} has no seal"
        rim = {(x, y) for x, y in solid if any((x + dx, y + dy) not in solid for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))}
        # A dark edge all round, or a pale letter fades into a light page.
        assert all(contrast(solid[place], LIGHT_PAGE) >= 3 for place in rim), name
        sizes.append((height, width))
    assert sizes[0] < sizes[1] < sizes[3] and sizes[2][0] == sizes[3][0]


def test_a_part_that_would_be_cut_off_or_is_ragged_is_refused(drawn):
    from small_sizes import stamp
    assert stamp([("##\n.#", 0, 0)], 2) == {(0, 0), (1, 0), (1, 1)}
    with pytest.raises(ValueError, match="leaves the 2 px square"):
        stamp([("##", 1, 0)], 2)
    with pytest.raises(ValueError, match="differ in length"):
        stamp([("##\n#", 0, 0)], 2)


def test_the_generator_needs_nothing_installed_and_names_no_machine():
    """Anyone with Python can redraw the icons, on any checkout."""
    allowed = {"collections", "dataclasses", "json", "math", "pathlib", "struct", "zlib", "drawing", "moving", "small_light", "small_sizes"}
    for source in BRAND.glob("*.py"):
        text = source.read_text(encoding="utf-8")
        assert set(re.findall(r"^(?:from|import) (\w+)", text, re.MULTILINE)) <= allowed, source.name
        assert "/Users/" not in text, source.name


# --- the small sheet, for the rail's mark and the top bar ---

SMALL = json.loads(SMALL_PLAY_LIST.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def small_frames() -> list[Pixels]:
    width, height, sheet = read_png((DASHBOARD / "light-small.png").read_bytes())
    wide = SMALL["frame"]["width"]
    assert height == SMALL["frame"]["height"] and width % wide == 0
    return [{(x, y): sheet[number * wide + x, y] for x in range(wide) for y in range(height)} for number in range(width // wide)]


def test_the_small_sheet_plays_every_frame_it_has_and_none_too_fast(small_frames):
    played = {index for clip in SMALL["clips"].values() for index, _ in clip["frames"]}
    assert played == set(range(len(small_frames)))
    assert all(duration >= 80 for clip in SMALL["clips"].values() for _, duration in clip["frames"])
    # The rail's mark is a page's first look at him: he stands there calm.
    assert SMALL["clips"]["calm"]["still"] == 0


def test_the_small_light_is_the_same_light_in_every_frame(small_frames):
    sleeping = {index for name in ("asleep", "settle", "wake") for index, _ in SMALL["clips"][name]["frames"]}
    for number, frame in enumerate(small_frames):
        solid = colours(frame)
        assert {METAL, POLE} <= solid, f"frame {number} has no lantern"
        if number not in sleeping:
            assert {CORAL, EDGE, FACE, EYE, CHEEK} <= solid, f"frame {number} lacks a part of him"
        # Pale glass fades into a light page, so wherever it burns it has amber sides.
        assert (GLASS_SIDE in solid) == bool(solid & {GLASS, LOW_GLASS}), number
    # As in the full drawing: the lantern to the right of his eyes, and its glass above them.
    calm = {place: value[:3] for place, value in small_frames[0].items() if value[3] == 255}
    eyes, glass = ([place for place, colour in calm.items() if colour == wanted] for wanted in (EYE, LOW_GLASS))
    assert min(x for x, _ in glass) > max(x for x, _ in eyes)
    assert min(y for _, y in glass) < min(y for _, y in eyes)


def test_the_small_light_keeps_his_place_and_his_feet_on_the_ground(small_frames):
    """He is moved by whole frames, so in one he may not slide; only a step or a jump lifts him."""
    column, ground = SMALL["stands"]["column"], SMALL["stands"]["row"]
    for name, clip in SMALL["clips"].items():
        for index, _ in clip["frames"]:
            his = [(x, y) for (x, y), value in small_frames[index].items() if value[:3] in (EDGE, EDGE_SHADE) and value[3] == 255]
            if not his:
                continue
            assert ground - 2 <= max(y for _, y in his) <= ground, name
            left, right = (sorted(x for x, _ in his)[end] for end in (0, -1))
            assert abs(left + right + 1 - 2 * column) <= 4, name


def test_the_small_shadow_lies_under_his_feet():
    width, height, shadow = read_png((DASHBOARD / "light-small-shadow.png").read_bytes())
    assert (width, height) == (SMALL["frame"]["width"], SMALL["frame"]["height"])
    dark = {place for place, value in shadow.items() if value[3]}
    assert dark and all(abs(y - SMALL["stands"]["row"]) <= 2 for _, y in dark)
