"""The product's character, drawn in squares: a small warm light who carries a lantern on a pole.

This is the one drawing every icon and every moving picture comes from. A picture is a map from
a square's column and row to its colour, with rows counted downwards. A `Pose` says how he
stands: asleep or awake, where he looks, where the lantern is. `picture` is the pose of the app
icon, and `VIEW` the square of night an icon frames around it; `figure` draws any pose with
nothing behind him, for a page or a panel to stand him on.

The body is computed from a few curves because its outline has to stay smooth at one square a
step; everything else is placed by hand. Sizes too small for this drawing have their own in
`small_sizes.py`, and `moving.py` puts poses in order.
"""

import math
from dataclasses import dataclass

Square = tuple[int, int]
Picture = dict[Square, str]

NIGHT = "#0C1B2A"
GROUND = "#102338"
POOL = "#193350"
HALO, HALO_NEAR = "#1B2A30", "#2B3632"
LANTERN_HALO, LANTERN_HALO_NEAR = "#2A3430", "#4A4C36"

#: A body in one state: edge, edge in shade, body, core, cheeks.
Tone = tuple[str, str, str, str, str]
EDGE, EDGE_SHADE = "#FF9A3C", "#F4852B"
BODY, CORE = "#FFD84A", "#FFEC9A"
CHEEK = "#FF7A5C"
AWAKE: Tone = (EDGE, EDGE_SHADE, BODY, CORE, CHEEK)
ASLEEP: Tone = ("#D9602A", "#C25224", "#F58A3A", "#FFA64F", "#E0553A")
TIP, TIP_LIGHT = "#EC5A48", "#FF7A5C"
EYE, EYE_LIGHT = "#15121B", "#FFFFFF"

METAL, METAL_LIGHT, METAL_DARK = "#4B5B70", "#7C8EA6", "#2B3442"
GLASS, GLASS_BRIGHT = "#FFF3C4", "#FFFFFF"
#: The lantern's glass, edge and middle: out, burning low, and shining.
LANTERN_GLASS = {"out": ("#3A4658", "#46546A"), "low": ("#F7E3A1", "#FFF6C8"), "lit": (GLASS, GLASS_BRIGHT)}
#: The sides of burning glass away from the night, where pale glass would fade into a light page.
GLASS_EDGE = "#E3C06A"
SPARK, SPARK_LIGHT, SPARK_CORE = "#FF9A3C", "#FFD84A", "#FFF3B0"
#: The exclamation mark and the sleeper's letters say something, so both hold 3:1 on white and on black.
SIGN, SLEEP = "#CF7A00", "#8A7FD6"
#: The light a figure throws on the page behind it, which shows through: his own, further out and
#: near him, then the lantern's, then the beam's edge and middle.
GLOW, GLOW_NEAR = "#FFBE4621", "#FFC85A3D"
GLOW_ASLEEP, GLOW_ASLEEP_NEAR = "#FFBE4614", "#FFC85A26"
LAMPLIGHT, LAMPLIGHT_NEAR = "#FFD67829", "#FFE08C4D"
BEAM, BEAM_NEAR = "#FFDC8233", "#FFE8A061"
#: What he stands on where the page is lighter than he is.
SHADOW = "#08101E42"
#: A letter is a role that lands in his light. It has a dark edge, so it is a letter on any page, and
#: a coral seal, because the person has not read it yet.
LETTER, LETTER_EDGE, LETTER_FOLD = "#FBF3DC", "#5E4A2E", "#C9B88E"
SEAL, SEAL_LIGHT = "#FF7A5C", "#FFB09A"

#: The first row of the ground, and the row under his widest part, which no pose moves.
GROUND_ROW = 51
WAIST = 40
#: How many rows his tip takes to reach full width, awake and asleep.
TIP_ROWS, TIP_ROWS_ASLEEP = 18, 9
#: From this many tip rows up the small lick on his left stands out from his side.
LICK_ROWS = 14


@dataclass(frozen=True)
class Pose:
    """How he stands. Columns count from his middle; rows are the picture's own."""

    #: Rows of his tip: `TIP_ROWS_ASLEEP` settled down, `TIP_ROWS` upright.
    tip: int = TIP_ROWS
    #: "open", "blink", "shut" or "happy"; open eyes look "ahead", "left", "right", "up" or "down".
    eyes: str = "open"
    look: str = "ahead"
    #: Rows he is off the ground, in the middle of a step.
    hop: int = 0
    #: Where the lantern's cap hangs, how its glass burns, and whether it stands on the ground.
    lantern: Square = (26, 20)
    glass: str = "low"
    grounded: bool = False
    #: Rows the hand with the pole is higher than the other.
    lift: int = 0
    #: How far the light under the lantern has opened, from 0 to 1.
    beam: float = 0
    #: Steps the sparks have risen along their path.
    rise: int = 0
    #: "" for none, "needs" for the exclamation mark, "sleep" for the letters over a sleeper.
    sign: str = ""
    #: Rows the sleeper's letters have drifted up.
    drift: int = 0


#: The app icon: his column, and how he stands in it.
ICON_MIDDLE = 24
ICON = Pose(lantern=(21, 15), glass="lit", lift=6)
#: Column, row and side of the square an icon shows.
VIEW = (8, 7, 45)


def _rect(picture: Picture, x: int, y: int, width: int, height: int, colour: str) -> None:
    for row in range(y, y + height):
        for column in range(x, x + width):
            picture[column, row] = colour


def _disc(picture: Picture, x: float, y: float, rx: float, ry: float, colour: str, first_row: int = 0) -> None:
    for row in range(max(first_row, int(y - ry) - 1), int(y + ry) + 2):
        for column in range(int(x - rx) - 1, int(x + rx) + 2):
            if ((column + 0.5 - x) / rx) ** 2 + ((row + 0.5 - y) / ry) ** 2 <= 1:
                picture[column, row] = colour


def _bar(picture: Picture, x: int, y: int, half: float, colour: str) -> None:
    """One row of squares, `half` wide on each side of column edge `x`."""
    for column in range(int(x - half) - 1, int(x + half) + 2):
        if abs(column + 0.5 - x) <= half:
            picture[column, y] = colour


def _body_squares(tip: int = TIP_ROWS) -> set[Square]:
    """His outline, filled, by column from his middle and row from his top: a round base, a tip
    that curls to his right, and awake a short lick on his left."""
    squares = set()
    for row in range(tip + 10):
        if row < tip:
            half = 11 * ((row + 0.5) / tip) ** 0.62
            curl = ((tip - row) / tip) ** 2 * 3.2
        else:
            half = 11 * math.sqrt(max(0, 1 - ((row + 0.5 - tip) / 9.9) ** 2))
            curl = 0
        for column in range(-16, 17):
            if abs(column + 0.5 - curl) <= half:
                squares.add((column, row))
    if tip >= LICK_ROWS:
        for row in range(11):
            half = 3.4 * ((row + 0.5) / 11) ** 0.7
            middle = -9.5 + row * 0.12 - ((11 - row) / 11) ** 2 * 1.6
            for column in range(-16, 0):
                if abs(column + 0.5 - middle) <= half:
                    squares.add((column, tip - 11 + row))
    return squares


#: Neighbours that make a square part of the rim when any of them lies outside him. The rim is
#: a square thicker underneath, where he is in shade.
_RIM = ((-3, 0), (3, 0), (-2, 0), (2, 0), (0, -2), (0, 3), (-2, -2), (2, -2), (-2, 2), (2, 2))


def _draw_body(picture: Picture, middle: int, pose: Pose) -> None:
    tip, top = pose.tip, WAIST - pose.tip - pose.hop
    awake = tip >= LICK_ROWS
    edge, edge_shade, body, core, cheek = AWAKE if awake else ASLEEP
    squares = _body_squares(tip)
    for x, row in squares:
        rim = any((x + dx, row + dy) not in squares for dx, dy in _RIM)
        lick = x + 0.5 < -6.5
        if awake and ((row <= tip - 9) if lick else (row <= 4)):
            colour = TIP if rim else TIP_LIGHT
        elif rim:
            shaded = (x + 0.5 > 4 and row > tip - 8) or row > tip + 6
            colour = edge_shade if shaded else edge
        elif ((x + 0.5) / 6.8) ** 2 + ((row + 0.5 - tip - 1.5) / 7.6) ** 2 <= 1:
            colour = core
        else:
            colour = body
        picture[middle + x, top + row] = colour
    _draw_eyes(picture, middle, top + tip - 6, pose)
    for x in (middle - 9, middle + 5):
        y = top + tip + 5
        _rect(picture, x, y, 4, 2, cheek)
        _rect(picture, x + 1, y - 1, 2, 4, cheek)


def _draw_eyes(picture: Picture, middle: int, y: int, pose: Pose) -> None:
    for x in (middle - 9, middle + 3):
        if pose.eyes == "blink":
            _rect(picture, x, y + 4, 6, 2, EYE)
        elif pose.eyes == "shut":
            _stamp(picture, x, y + 4, ("#....#", "##..##", ".####."), EYE)
        elif pose.eyes == "happy":
            _stamp(picture, x - 1, y + 2, ("..####..", ".##..##.", "##....##", "#......#"), EYE)
        else:
            x += {"left": -1, "right": 2}.get(pose.look, 0)
            _rect(picture, x + 1, y, 4, 9, EYE)
            _rect(picture, x, y + 1, 6, 7, EYE)
            # The large highlight sits where he looks; the small one across from it.
            large, small = {"up": ((3, 1), (1, 6)), "down": ((1, 5), (4, 2))}.get(pose.look, ((1, 1), (4, 6)))
            _rect(picture, x + large[0], y + large[1], 2, 2, EYE_LIGHT)
            picture[x + small[0], y + small[1]] = EYE_LIGHT


def _stamp(picture: Picture, x: int, y: int, rows: tuple[str, ...], colour: str) -> None:
    for row, line in enumerate(rows):
        for column, character in enumerate(line):
            if character == "#":
                picture[x + column, y + row] = colour


def _draw_hand(picture: Picture, x: int, y: int, tone: Tone) -> None:
    _rect(picture, x, y, 3, 3, tone[0])
    picture[x + 1, y + 1] = tone[2]


def _draw_pole(picture: Picture, middle: int, pose: Pose) -> None:
    x, y = middle + pose.lantern[0], pose.lantern[1]
    x0, y0 = middle + 11, WAIST + 3 - pose.lift - pose.hop
    x1, y1 = x - 4, y - 6
    steps = max(abs(x1 - x0), abs(y1 - y0))
    for step in range(steps + 1):
        _rect(picture, round(x0 + (x1 - x0) * step / steps), round(y0 + (y1 - y0) * step / steps), 2, 1, METAL_LIGHT)
    _rect(picture, x1, y1 - 1, 5, 1, METAL_LIGHT)
    _rect(picture, x, y - 6, 1, 3, METAL_LIGHT)


def _draw_lantern(picture: Picture, x: int, y: int, glass: str) -> None:
    for row in range(y - 6, y + 3):
        for column in range(x - 4, x + 5):
            if 1.2 <= math.hypot(column + 0.5 - x, row + 0.5 - (y - 1.5)) <= 2.6:
                picture[column, row] = METAL_LIGHT
    _bar(picture, x, y + 1, 3.5, METAL)
    _bar(picture, x, y + 2, 5.5, METAL)
    side, bright = LANTERN_GLASS[glass]
    for row in range(y + 3, y + 12):
        _bar(picture, x, row, 5, side)
        _bar(picture, x, row, 2, bright)
    _bar(picture, x, y + 12, 5.5, METAL)
    _bar(picture, x, y + 13, 6.5, METAL_DARK)


def _draw_sparks(picture: Picture, middle: int, pose: Pose) -> None:
    """His three sparks, each smaller than the last. The smaller one rises further in a step."""
    top = WAIST - pose.tip - pose.hop
    places = []
    for order, (x, y) in enumerate(((5, 5), (8, 10), (12, 13))):
        risen = pose.rise * (order + 2) // 2
        places.append((middle + x + risen // 2, top - y - risen))
    (x, y), (x2, y2), (x3, y3) = places
    _rect(picture, x, y, 3, 3, SPARK)
    _rect(picture, x + 1, y, 1, 3, SPARK_LIGHT)
    _rect(picture, x, y + 1, 3, 1, SPARK_LIGHT)
    picture[x + 1, y + 1] = SPARK_CORE
    _rect(picture, x2, y2, 2, 2, SPARK_LIGHT)
    picture[x3, y3] = SPARK


def _draw_him(picture: Picture, middle: int, pose: Pose, edged: bool = False) -> None:
    """Him, his sparks, his lantern and his sign, over whatever the picture holds already. `edged`
    gives burning glass its amber sides."""
    awake = pose.tip >= LICK_ROWS
    tone = AWAKE if awake else ASLEEP
    hands = WAIST + 2 - pose.hop
    lantern = middle + pose.lantern[0], pose.lantern[1]
    if pose.grounded:
        _draw_lantern(picture, *lantern, pose.glass)
    _draw_body(picture, middle, pose)
    _draw_hand(picture, middle - 13, hands, tone)
    if awake:
        _draw_sparks(picture, middle, pose)
    if not pose.grounded:
        _draw_pole(picture, middle, pose)
        _draw_lantern(picture, *lantern, pose.glass)
    if edged and pose.glass != "out":
        for x in (lantern[0] - 5, lantern[0] + 4):
            _rect(picture, x, lantern[1] + 3, 1, 9, GLASS_EDGE)
    _draw_hand(picture, middle + 10, hands - (0 if pose.grounded else pose.lift), tone)
    if pose.sign == "needs":
        _rect(picture, middle - 17, WAIST - pose.tip - 2, 3, 8, SIGN)
        _rect(picture, middle - 17, WAIST - pose.tip + 8, 3, 3, SIGN)
    elif pose.sign == "sleep":
        y = WAIST - pose.tip - pose.drift
        _stamp(picture, middle + 8, y - 6, ("####", "..#.", ".#..", "####"), SLEEP)
        _stamp(picture, middle + 13, y - 16, ("######", "....#.", "...#..", "..#...", ".#....", "######"), SLEEP)


def picture() -> Picture:
    """The app icon's picture. Squares it leaves out are the plain night or the ground."""
    out: Picture = {}
    middle, (column, row) = ICON_MIDDLE, ICON.lantern
    _disc(out, middle, 37, 23 * 0.8, 23 * 0.8, HALO)
    _disc(out, middle, 37, 17 * 0.8, 17 * 0.8, HALO_NEAR)
    _disc(out, middle + column, row + 7, 13, 13, LANTERN_HALO)
    _disc(out, middle + column, row + 7, 7 * 1.3, 7 * 1.3, LANTERN_HALO_NEAR)
    _disc(out, middle, GROUND_ROW + 0.5, 15, 2.6, POOL, first_row=GROUND_ROW)
    _draw_him(out, middle, ICON)
    return out


def figure(pose: Pose, middle: int) -> Picture:
    """Him in any pose with nothing behind him but his own light, which lets the page through."""
    out: Picture = {}
    awake = pose.tip >= LICK_ROWS
    size, y = (0.8, 37) if awake else (0.6, 41)
    far, near = (GLOW, GLOW_NEAR) if awake else (GLOW_ASLEEP, GLOW_ASLEEP_NEAR)
    _disc(out, middle, GROUND_ROW + 0.5, 15, 2.6, far, first_row=GROUND_ROW)
    _disc(out, middle, y - pose.hop, 23 * size, 23 * size, far)
    _disc(out, middle, y - pose.hop, 17 * size, 17 * size, near)
    column, row = middle + pose.lantern[0], pose.lantern[1]
    if pose.glass != "out":
        reach = 1.3 if pose.glass == "lit" else 1
        _disc(out, column, row + 7, 10 * reach, 10 * reach, LAMPLIGHT)
        _disc(out, column, row + 7, 7 * reach, 7 * reach, LAMPLIGHT_NEAR)
    if pose.beam:
        for inset, colour in ((0, BEAM), (2, BEAM_NEAR)):
            for line in range(row + 14, GROUND_ROW):
                half = round((3 + (line - row - 14) * 0.42) * pose.beam) - inset
                if half > 0:
                    _rect(out, column - half, line, 2 * half, 1, colour)
    _draw_him(out, middle, pose, edged=True)
    return out


def shadow(middle: int) -> Picture:
    """What lies under him on a light page. On a dark one it would be a hole in his own light."""
    out: Picture = {}
    _disc(out, middle, GROUND_ROW + 0.5, 12, 1.6, SHADOW)
    return out


def letter(width: int, height: int, lean: int = 0) -> Picture:
    """A sealed letter. `lean` shifts its top against its foot, as it falls."""
    squares: Picture = {}
    middle = width // 2
    for y in range(height):
        for x in range(width):
            edge = x in (0, width - 1) or y in (0, height - 1)
            squares[x, y] = LETTER_EDGE if edge else LETTER
    for x in range(1, middle):
        y = 1 + round((x - 1) * (height / 2 - 1) / max(1, middle - 1))
        squares[x, y] = squares[width - 1 - x, y] = LETTER_FOLD
    seal = 3 if width >= 15 else 2 if width >= 11 else 1
    x, y = middle - seal // 2, round(height / 2) - 1
    _rect(squares, x, y, seal, seal, SEAL)
    if seal == 3:
        squares[x + 1, y + 1] = SEAL_LIGHT
    leant = {(x + round(lean * (y - height / 2) / 3), y): colour for (x, y), colour in squares.items()}
    left = min(x for x, _ in leant)
    return {(x - left, y): colour for (x, y), colour in leant.items()}


def background(row: int) -> str:
    """The colour of an empty square: the ground from its first row down, the night above it."""
    return GROUND if row >= GROUND_ROW else NIGHT


#: Neighbours that make a square part of the one-colour outline.
_OUTLINE = ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, -1), (-1, 1), (1, 1))


def mark() -> set[Square]:
    """The one-colour mark: his outline and solid eyes, the pole, the lantern's frame and two sparks.

    The third spark is a single square, which reads as dirt in one colour, so it is left out."""
    middle, top = ICON_MIDDLE, WAIST - TIP_ROWS
    body = _body_squares()
    ink = {(middle + x, top + y) for x, y in body if any((x + dx, y + dy) not in body for dx, dy in _OUTLINE)}
    solid: Picture = {}
    for x in (middle - 6, middle + 2):
        _rect(solid, x + 1, WAIST - 4, 2, 8, EYE)
        _rect(solid, x, WAIST - 3, 4, 6, EYE)
    column, row = middle + ICON.lantern[0], ICON.lantern[1]
    _draw_pole(solid, middle, ICON)
    _draw_lantern(solid, column, row, ICON.glass)
    _rect(solid, column - 4, row + 4, 8, 7, "")
    for x, y, side in ((middle + 5, top - 6, 3), (middle + 9, top - 11, 2)):
        _rect(solid, x, y, side, side, SPARK)
    return ink | {square for square, colour in solid.items() if colour}
