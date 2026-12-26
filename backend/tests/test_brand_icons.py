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

BRAND = Path(__file__).resolve().parents[2] / "brand"
ICONS = BRAND / "icons"
MENU_BAR = ICONS / "mac/menu-bar"
ICONSET = ICONS / "mac/RoleBandLauncher.iconset"
DASHBOARD = ICONS / "dashboard"
MOVING = ICONS / "moving"
STATES = ("calm", "looking", "needs-you", "asleep")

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


def drift(drawn: dict[str, bytes], folder: Path) -> list[str]:
    """What differs between the drawn files and a folder of committed ones."""
    committed = {path.relative_to(folder).as_posix(): path.read_bytes()
                 for path in folder.rglob("*") if path.is_file() and path.name != ".DS_Store"}
    problems = [f"{name}: not committed" for name in drawn.keys() - committed.keys()]
    problems += [f"{name}: no longer drawn" for name in committed.keys() - drawn.keys()]
    for name in drawn.keys() & committed.keys():
        read = read_png if name.endswith(".png") else bytes
        try:
            if drawn[name] != committed[name] and read(drawn[name]) != read(committed[name]):
                problems.append(f"{name}: differs from the drawing")
        except ValueError as reason:
            problems.append(f"{name}: {reason}")
    return sorted(problems)


def test_every_committed_icon_is_what_the_script_draws(drawn):
    assert drift(drawn, ICONS) == [], "run `python brand/write_icons.py` and look at the result"


def test_an_edited_a_missing_and_a_stray_icon_are_each_reported(drawn, tmp_path):
    """The control for the test above."""
    folder = tmp_path / "icons"
    shutil.copytree(ICONS, folder)
    shutil.copy(folder / "mac/menu-bar/calm-18.png", folder / "mac/menu-bar/asleep-18.png")
    (folder / "logo.svg").unlink()
    (folder / "dashboard/old.png").write_bytes(b"")
    assert drift(drawn, folder) == [
        "dashboard/old.png: no longer drawn", "logo.svg: not committed", "mac/menu-bar/asleep-18.png: differs from the drawing",
    ]


def test_a_damaged_png_is_reported_though_its_pixels_are_right(drawn, tmp_path):
    folder = tmp_path / "icons"
    shutil.copytree(ICONS, folder)
    whole = (folder / "mac/menu-bar/calm-18.png").read_bytes()
    checksum = 8 + 8 + 13  # the signature, then IHDR's length, name and 13 bytes
    damaged = {
        "calm-18.png": (whole[:checksum] + bytes([whole[checksum] ^ 1]) + whole[checksum + 1:], "chunk IHDR fails its checksum"),
        "looking-18.png": (drawn["mac/menu-bar/looking-18.png"][:-12], "no end chunk"),
        "needs-you-18.png": (drawn["mac/menu-bar/needs-you-18.png"][:-3], "a chunk is cut off"),
        "asleep-18.png": (drawn["mac/menu-bar/asleep-18.png"] + bytes(12), "data after the last chunk"),
    }
    for name, (data, _) in damaged.items():
        (folder / "mac/menu-bar" / name).write_bytes(data)
    assert drift(drawn, folder) == sorted(f"mac/menu-bar/{name}: {reason}" for name, (_, reason) in damaged.items())


def test_every_icon_has_the_pixel_size_its_name_promises():
    expected = {MENU_BAR / f"{state}-18{suffix}.png": size
                for state in STATES for suffix, size in (("", 18), ("@2x", 36))}
    expected |= {ICONSET / f"icon_{base}x{base}{suffix}.png": base * scale
                 for base in (16, 32, 128, 256, 512) for suffix, scale in (("", 1), ("@2x", 2))}
    expected |= {DASHBOARD / f"{name}-{size}.png": size for name in ("favicon", "favicon-light") for size in (16, 32, 48)}
    expected |= {DASHBOARD / "apple-touch-icon.png": 180, DASHBOARD / "icon-192.png": 192,
                 DASHBOARD / "icon-512.png": 512, DASHBOARD / "icon-maskable-512.png": 512}
    assert set(ICONS.rglob("*.png")) - set(MOVING.iterdir()) == set(expected)
    for path, size in expected.items():
        assert read_png(path.read_bytes())[:2] == (size, size), path.name


@pytest.mark.parametrize("name", [f"{state}-18{suffix}.png" for state in STATES for suffix in ("", "@2x")])
def test_a_menu_bar_mark_is_black_on_nothing_so_macos_can_tint_it(name):
    assert set(pixels(MENU_BAR / name).values()) == {(0, 0, 0, 0), (0, 0, 0, 255)}


@pytest.mark.parametrize("suffix", ["", "@2x"])
def test_no_two_states_can_be_mistaken_for_each_other(suffix):
    """At a glance the shape is all there is, so any two marks differ in a tenth of their ink or more."""
    marks = {state: ink(MENU_BAR / f"{state}-18{suffix}.png") for state in STATES}
    for one, other in combinations(STATES, 2):
        different = len(marks[one] ^ marks[other]) / len(marks[one] | marks[other])
        assert different >= 0.1, f"{one} and {other} differ in {different:.0%} of their ink"


@pytest.mark.parametrize("suffix", ["", "@2x"])
def test_only_the_needs_you_mark_has_ink_beside_his_tip_on_the_left(suffix):
    """That corner is where the exclamation mark stands, so no other state may light it."""
    size = 36 if suffix else 18
    for state in STATES:
        corner = {(x, y) for x, y in ink(MENU_BAR / f"{state}-18{suffix}.png") if x < size * 0.22 and y < size / 3}
        assert bool(corner) == (state == "needs-you"), state


@pytest.mark.parametrize("suffix", ["", "@2x"])
def test_every_mark_keeps_his_lantern_raised_and_on_the_ground_only_asleep(suffix):
    size = 36 if suffix else 18
    for state in STATES:
        right = {(x, y) for x, y in ink(MENU_BAR / f"{state}-18{suffix}.png") if x >= size * 0.7}
        raised, down = {y for _, y in right if y < size * 0.4}, {y for _, y in right if y >= size * 0.7}
        lantern, elsewhere = (down, raised) if state == "asleep" else (raised, down)
        assert len(lantern) >= size * 0.25 and not elsewhere, state


@pytest.mark.parametrize("size", [16, 32, 48])
def test_the_tab_marks_are_one_shape_in_dark_ink_and_in_white(size):
    dark, white = DASHBOARD / f"favicon-light-{size}.png", DASHBOARD / f"favicon-{size}.png"
    assert ink(dark) == ink(white)
    assert set(pixels(dark).values()) == {(0, 0, 0, 0), (0x1B, 0x1A, 0x16, 255)}
    assert set(pixels(white).values()) == {(0, 0, 0, 0), (255, 255, 255, 255)}


COLOUR_ICONS = sorted([*ICONSET.glob("*.png"), *DASHBOARD.glob("icon-*.png"), DASHBOARD / "apple-touch-icon.png"])
CORAL, EDGE, FACE, EYE = (0xEC, 0x5A, 0x48), (0xFF, 0x9A, 0x3C), (0xFF, 0xEC, 0x9A), (0x15, 0x12, 0x1B)
CHEEK, GLASS, POLE, NIGHT = (0xFF, 0x7A, 0x5C), (0xFF, 0xF3, 0xC4), (0x7C, 0x8E, 0xA6), (0x0C, 0x1B, 0x2A)


@pytest.mark.parametrize("path", COLOUR_ICONS, ids=lambda path: path.stem)
def test_every_colour_icon_shows_him_whole_with_his_lantern_lit(path):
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


def test_a_tile_has_round_corners_and_a_system_cut_icon_fills_its_square():
    for path in COLOUR_ICONS:
        size, _, value = read_png(path.read_bytes())
        corners = {value[x, y][3] for x in (0, size - 1) for y in (0, size - 1)}
        cut_by_the_system = path.stem in ("apple-touch-icon", "icon-maskable-512")
        assert corners == ({255} if cut_by_the_system else {0}), path.name
        if cut_by_the_system:
            assert all(alpha == 255 for *_, alpha in value.values()), path.name


def test_nothing_of_him_leaves_the_circle_a_maskable_icon_keeps():
    """A launcher may cut the icon to a circle of 80% of its side."""
    his = {CORAL, EDGE, FACE, EYE, CHEEK, GLASS, POLE, (0x4B, 0x5B, 0x70), (0x2B, 0x34, 0x42), (0xFF, 0xD8, 0x4A)}
    for (x, y), (*rgb, _) in pixels(DASHBOARD / "icon-maskable-512.png").items():
        if tuple(rgb) in his:
            assert (x + 0.5 - 256) ** 2 + (y + 0.5 - 256) ** 2 <= 204.8**2, (x, y)


def test_the_logo_is_the_app_icon_square_for_square():
    root = ElementTree.parse(ICONS / "logo.svg").getroot()
    svg = "{http://www.w3.org/2000/svg}"
    left, top, side, _ = (int(value) for value in root.attrib["viewBox"].split())
    painted: dict[tuple[int, int], str] = {}
    for rect in root.find(f"{svg}g"):
        x, y, width, height = (int(rect.attrib[key]) for key in ("x", "y", "width", "height"))
        painted |= {(column, row): rect.attrib["fill"] for row in range(y, y + height) for column in range(x, x + width)}
    assert len(painted) == side * side
    # The touch icon draws the same view at four pixels a square, with no corners cut.
    touch = pixels(DASHBOARD / "apple-touch-icon.png")
    for (column, row), fill in painted.items():
        *rgb, _ = touch[(column - left) * 4 + 1, (row - top) * 4 + 1]
        assert fill == "#{:02X}{:02X}{:02X}".format(*rgb), (column, row)


# --- his movements: one sheet of frames, and the clips an app plays from it ---

PLAYS = json.loads((MOVING / "light.json").read_text(encoding="utf-8"))
CLIPS = PLAYS["clips"]
#: Colours that say one thing: the burning glass, the exclamation mark, the sleeper's letters.
LOW_GLASS, SIGN, SLEEP = (0xF7, 0xE3, 0xA1), (0xFF, 0xB0, 0x20), (0xB9, 0xB2, 0xE8)


@pytest.fixture(scope="module")
def frames() -> list[Pixels]:
    width, height, sheet = read_png((MOVING / "light.png").read_bytes())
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


def test_only_his_light_lets_the_page_through(frames):
    """Whatever is not opaque is one warm colour, so the same frames sit on a dark page and on night blue. At least two fifths of the page shows."""
    for index, frame in enumerate(frames):
        through = {value for value in frame.values() if 0 < value[3] < 255}
        assert {value[:3] for value in through} == {(0xFF, 0xCD, 0x60)}, index
        assert max(value[3] for value in through) <= 0.6 * 255, index


def test_the_two_planes_are_one_shape_in_paper_and_in_gold():
    paper, gold = MOVING / "plane.png", MOVING / "plane-gold.png"
    assert ink(paper) == ink(gold) and ink(paper)
    assert set(pixels(paper).values()) & set(pixels(gold).values()) == {(0, 0, 0, 0)}


def test_a_part_that_would_be_cut_off_or_is_ragged_is_refused(drawn):
    from small_sizes import stamp
    assert stamp([("##\n.#", 0, 0)], 2) == {(0, 0), (1, 0), (1, 1)}
    with pytest.raises(ValueError, match="leaves the 2 px square"):
        stamp([("##", 1, 0)], 2)
    with pytest.raises(ValueError, match="differ in length"):
        stamp([("##\n#", 0, 0)], 2)


def test_the_generator_needs_nothing_installed_and_names_no_machine():
    """Anyone with Python can redraw the icons, on any checkout."""
    allowed = {"collections", "dataclasses", "json", "math", "pathlib", "struct", "zlib", "drawing", "moving", "small_sizes"}
    for source in BRAND.glob("*.py"):
        text = source.read_text(encoding="utf-8")
        assert set(re.findall(r"^(?:from|import) (\w+)", text, re.MULTILINE)) <= allowed, source.name
        assert "/Users/" not in text, source.name
