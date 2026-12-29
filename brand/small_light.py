"""The light at the height of a window's top bar, one pixel a square, still and moving.

The full drawing is as tall as the bar itself, so there he could neither walk nor hop. This is
the same light with fewer squares: every proportion is his, and every part is drawn at this size,
never shrunk to it. A `Pose` means the same here, with the lantern's place in this drawing's
squares.
"""

import math
from dataclasses import replace

import drawing
from drawing import ASLEEP, AWAKE, Picture, Pose, Square
from moving import BLINK, STEP, Clip, played

#: A frame's columns and rows, his middle column in it, and the row he stands on.
WIDTH, HEIGHT, MIDDLE, GROUND = 51, 42, 17, 39
#: The row where his tip ends and his round base begins.
WAIST = 30
TIP_ROWS, TIP_ROWS_ASLEEP = 15, 8
#: From this many tip rows up the small lick on his left stands out from his side.
LICK_ROWS = 11
_RIM = ((-2, 0), (2, 0), (-1, 0), (1, 0), (0, -1), (0, -2), (0, 1), (0, 2), (-1, -1), (1, -1), (-1, 1), (1, 1))


def _body_squares(tip: int) -> set[Square]:
    squares = set()
    for row in range(tip + 9):
        if row < tip:
            half, curl = 9 * ((row + 0.5) / tip) ** 0.62, ((tip - row) / tip) ** 2 * 2.6
        else:
            half, curl = 9 * math.sqrt(max(0, 1 - ((row + 0.5 - tip) / 8.6) ** 2)), 0
        squares |= {(column, row) for column in range(-13, 14) if abs(column + 0.5 - curl) <= half}
    if tip >= LICK_ROWS:
        for row in range(9):
            half, middle = 2.8 * ((row + 0.5) / 9) ** 0.7, -7.8 + row * 0.1 - ((9 - row) / 9) ** 2 * 1.3
            squares |= {(column, tip - 9 + row) for column in range(-13, 0) if abs(column + 0.5 - middle) <= half}
    return squares


def _draw_body(out: Picture, pose: Pose) -> None:
    tip, top = pose.tip, WAIST - pose.tip - pose.hop
    awake = tip >= LICK_ROWS
    edge, edge_shade, body, core, cheek = AWAKE if awake else ASLEEP
    squares = _body_squares(tip)
    for x, row in squares:
        rim = any((x + dx, row + dy) not in squares for dx, dy in _RIM)
        if awake and (row <= tip - 7 if x + 0.5 < -5.4 else row <= 3):
            colour = drawing.TIP if rim else drawing.TIP_LIGHT
        elif rim:
            colour = edge_shade if (x + 0.5 > 3.3 and row > tip - 6) or row > tip + 5 else edge
        elif ((x + 0.5) / 5.6) ** 2 + ((row + 0.5 - tip - 1.3) / 6.3) ** 2 <= 1:
            colour = core
        else:
            colour = body
        out[MIDDLE + x, top + row] = colour
    for x in (MIDDLE - 7, MIDDLE + 4):
        drawing.rect(out, x, top + tip + 4, 3, 2, cheek)
    _draw_eyes(out, top + tip - 5, pose)


def _draw_eyes(out: Picture, y: int, pose: Pose) -> None:
    for x in (MIDDLE - 7, MIDDLE + 2):
        if pose.eyes == "blink":
            drawing.rect(out, x, y + 3, 5, 2, drawing.EYE)
        elif pose.eyes == "shut":
            drawing.stamp(out, x, y + 3, ("#...#", ".###."), drawing.EYE)
        elif pose.eyes == "happy":
            drawing.stamp(out, x - 1, y + 2, ("..###..", ".##.##.", "##...##"), drawing.EYE)
        else:
            x += {"left": -1, "right": 1}.get(pose.look, 0)
            drawing.rect(out, x + 1, y, 3, 7, drawing.EYE)
            drawing.rect(out, x, y + 1, 5, 5, drawing.EYE)
            large, small = {"up": ((2, 1), (1, 5)), "down": ((1, 4), (3, 1))}.get(pose.look, ((1, 1), (3, 5)))
            drawing.rect(out, x + large[0], y + large[1], 2, 2, drawing.EYE_LIGHT)
            out[x + small[0], y + small[1]] = drawing.EYE_LIGHT


def _draw_lantern(out: Picture, x: int, y: int, glass: str) -> None:
    drawing.stamp(out, x - 2, y - 3, (".##.", "#..#", "#..#"), drawing.METAL_LIGHT)
    drawing.bar(out, x, y, 3, drawing.METAL)
    drawing.bar(out, x, y + 1, 4, drawing.METAL)
    side, bright = drawing.LANTERN_GLASS[glass]
    for row in range(y + 2, y + 9):
        drawing.bar(out, x, row, 4, side)
        drawing.bar(out, x, row, 2, bright)
        if glass != "out":
            out[x - 4, row] = out[x + 3, row] = drawing.GLASS_EDGE
    drawing.bar(out, x, y + 9, 4, drawing.METAL)
    drawing.bar(out, x, y + 10, 5, drawing.METAL_DARK)


def _draw_pole(out: Picture, pose: Pose) -> None:
    x, y = MIDDLE + pose.lantern[0], pose.lantern[1]
    x0, y0, x1, y1 = MIDDLE + 9, WAIST + 3 - pose.lift - pose.hop, x - 3, y - 5
    steps = max(abs(x1 - x0), abs(y1 - y0))
    for step in range(steps + 1):
        drawing.rect(out, round(x0 + (x1 - x0) * step / steps), round(y0 + (y1 - y0) * step / steps), 2, 1, drawing.METAL_LIGHT)
    drawing.rect(out, x1, y1 - 1, 4, 1, drawing.METAL_LIGHT)
    drawing.rect(out, x, y - 5, 1, 2, drawing.METAL_LIGHT)


def _draw_sparks(out: Picture, pose: Pose) -> None:
    top = WAIST - pose.tip - pose.hop
    (x, y), (x2, y2), (x3, y3) = ((MIDDLE + dx + (pose.rise * (order + 2) // 2) // 2, top - dy - pose.rise * (order + 2) // 2)
                                  for order, (dx, dy) in enumerate(((3, 4), (6, 8), (9, 10))))
    drawing.rect(out, x, y, 3, 3, drawing.SPARK)
    drawing.rect(out, x + 1, y, 1, 3, drawing.SPARK_LIGHT)
    drawing.rect(out, x, y + 1, 3, 1, drawing.SPARK_LIGHT)
    drawing.rect(out, x2, y2, 2, 2, drawing.SPARK_LIGHT)
    out[x3, y3] = drawing.SPARK


def figure(pose: Pose) -> Picture:
    """Him in a pose, with nothing behind him but his own light."""
    out: Picture = {}
    awake = pose.tip >= LICK_ROWS
    size, y = (1, 27) if awake else (0.75, 30)
    far, near = (drawing.GLOW, drawing.GLOW_NEAR) if awake else (drawing.GLOW_ASLEEP, drawing.GLOW_ASLEEP_NEAR)
    drawing.disc(out, MIDDLE, GROUND + 0.5, 12, 2.1, far, first_row=GROUND)
    drawing.disc(out, MIDDLE, y - pose.hop, 15 * size, 15 * size, far)
    drawing.disc(out, MIDDLE, y - pose.hop, 11 * size, 11 * size, near)
    column, row = MIDDLE + pose.lantern[0], pose.lantern[1]
    if pose.glass != "out":
        reach = 1.25 if pose.glass == "lit" else 1
        drawing.disc(out, column, row + 5, 8 * reach, 8 * reach, drawing.LAMPLIGHT)
        drawing.disc(out, column, row + 5, 5.6 * reach, 5.6 * reach, drawing.LAMPLIGHT_NEAR)
    _draw_him(out, pose)
    # His own light may reach past the frame, where the bar ends; nothing of him does.
    outside = sorted(place for place, colour in out.items()
                     if len(colour) == 7 and not (0 <= place[0] < WIDTH and 0 <= place[1] < HEIGHT))
    if outside:
        raise ValueError(f"A small picture leaves its frame at {outside[0]}: {pose}")
    return {(x, y): colour for (x, y), colour in out.items() if 0 <= x < WIDTH and 0 <= y < HEIGHT}


def _draw_him(out: Picture, pose: Pose) -> None:
    awake = pose.tip >= LICK_ROWS
    column, row = MIDDLE + pose.lantern[0], pose.lantern[1]
    tone = AWAKE if awake else ASLEEP
    hands = WAIST + 2 - pose.hop
    if pose.grounded:
        _draw_lantern(out, column, row, pose.glass)
    _draw_body(out, pose)
    drawing.draw_hand(out, MIDDLE - 11, hands, tone)
    if awake:
        _draw_sparks(out, pose)
    if not pose.grounded:
        _draw_pole(out, pose)
        _draw_lantern(out, column, row, pose.glass)
    drawing.draw_hand(out, MIDDLE + 8, hands - (0 if pose.grounded else pose.lift), tone)
    if pose.sign == "needs":
        drawing.rect(out, MIDDLE - 14, WAIST - pose.tip - 1, 2, 7, drawing.SIGN)
        drawing.rect(out, MIDDLE - 14, WAIST - pose.tip + 8, 2, 2, drawing.SIGN)
    elif pose.sign == "sleep":
        top = WAIST - pose.tip - pose.drift
        drawing.stamp(out, MIDDLE + 6, top - 5, ("####", "..#.", ".#..", "####"), drawing.SLEEP)
        drawing.stamp(out, MIDDLE + 11, top - 13, ("#####", "...#.", "..#..", ".#...", "#####"), drawing.SLEEP)


def icon() -> Picture:
    """The app icon's picture at this size: him with the lantern lit and closer in, on opaque light."""
    out: Picture = {}
    column, row = MIDDLE + ICON.lantern[0], ICON.lantern[1]
    drawing.disc(out, MIDDLE, 27, 15, 15, drawing.HALO)
    drawing.disc(out, MIDDLE, 27, 11, 11, drawing.HALO_NEAR)
    drawing.disc(out, column, row + 5, 10, 10, drawing.LANTERN_HALO)
    drawing.disc(out, column, row + 5, 7, 7, drawing.LANTERN_HALO_NEAR)
    drawing.disc(out, MIDDLE, GROUND + 0.5, 12, 2.1, drawing.POOL, first_row=GROUND)
    _draw_him(out, ICON)
    return out


def tab() -> Picture:
    """Him for a browser's tab: no lantern and no light around him, and two sparks beside his tip."""
    out: Picture = {}
    _draw_body(out, CALM)
    left, top = min(x for x, _ in out), min(y for _, y in out)
    drawing.rect(out, left + 19, top + 4, 3, 3, drawing.SPARK)
    drawing.rect(out, left + 22, top + 1, 2, 2, drawing.SPARK)
    return out


def shadow() -> Picture:
    out: Picture = {}
    drawing.disc(out, MIDDLE, GROUND + 0.5, 10, 1.4, drawing.SHADOW)
    return out


CALM = Pose(tip=TIP_ROWS, lantern=(21, 14))
LIT = replace(CALM, lantern=(21, 12), glass="lit", lift=2)
#: In an icon there is no room for him to swing the lantern, so it hangs nearer.
ICON = replace(LIT, lantern=(18, 12))
SLEEPS = Pose(tip=TIP_ROWS_ASLEEP, eyes="shut", lantern=(18, 28), glass="out", grounded=True, sign="sleep")
DUCKS = replace(CALM, tip=12, lantern=(21, 17), eyes="blink")
GLAD = replace(CALM, eyes="happy", lantern=(21, 9), glass="lit", lift=3)


def _wake() -> list[tuple[Pose, int]]:
    down = replace(SLEEPS, sign="")
    return [(down, 400), *((replace(down, tip=tip), STEP) for tip in (9, 11, 13)),
            (replace(down, tip=TIP_ROWS, eyes="blink"), 160), (replace(down, tip=TIP_ROWS, eyes="open", look="right"), 160),
            (Pose(tip=TIP_ROWS, lantern=(20, 20), glass="out"), 160), (CALM, STEP)]


def _walk(look: str) -> tuple[tuple[Pose, int], ...]:
    side = replace(CALM, look=look)
    return tuple((replace(side, hop=hop, lantern=(21 + sway, 14), rise=rise), STEP * 2)
                 for hop, sway, rise in ((1, 0, 0), (0, 0, 1), (1, 1, 1), (0, 1, 0)))


CLIPS: dict[str, Clip] = {
    "calm": Clip(((CALM, 4600), (replace(CALM, eyes="blink"), BLINK)), loop=True, still=0),
    "look": Clip(((replace(LIT, look="right"), 900), (LIT, 300), (replace(LIT, look="left"), 900), (LIT, 300)), loop=True, still=1),
    "walk-left": Clip(_walk("left"), loop=True, still=1),
    "walk-right": Clip(_walk("right"), loop=True, still=1),
    "wake": Clip(tuple(_wake())),
    "settle": Clip((*_wake()[::-1], (SLEEPS, STEP))),
    "asleep": Clip(tuple((replace(SLEEPS, drift=drift), 800) for drift in (0, 1, 2)), loop=True, still=0),
    "needs-you": Clip(((replace(CALM, lantern=(20, 11), glass="out", lift=3, sign="needs"), 1000),)),
    # He crouches, goes up with the lantern trailing under him, and comes down with it over him.
    "crouch": Clip(((DUCKS, STEP), (replace(DUCKS, eyes="open", look="up"), 260))),
    "rise": Clip(((replace(CALM, tip=17, look="up", lantern=(20, 18), lift=-2), STEP),)),
    "fall": Clip(((replace(CALM, tip=14, look="down", lantern=(20, 9), lift=3), STEP),)),
    "land": Clip(((DUCKS, 160), (replace(CALM, tip=16, look="ahead"), STEP), (CALM, STEP))),
    # The lantern goes up, he is glad, and it comes down.
    "greet": Clip(((LIT, STEP), (replace(GLAD, eyes="open"), STEP), (GLAD, 900), (LIT, STEP), (CALM, STEP))),
    # He swings the lantern from side to side.
    "swing": Clip(tuple((replace(GLAD, lantern=(column, row)), 140) for column, row in
                        ((21, 9), (24, 11), (21, 9), (17, 11), (21, 9), (24, 11), (21, 9), (17, 11))) + ((CALM, STEP),)),
    # A tickle, then a sneeze that throws his sparks up.
    "sneeze": Clip(((replace(CALM, eyes="blink", tip=16), 220), (replace(CALM, look="up", tip=17), 340),
                    (replace(DUCKS, eyes="shut", rise=2), STEP), (replace(DUCKS, eyes="shut", rise=4), 200),
                    (replace(CALM, eyes="blink"), 200), (replace(CALM, look="left"), 500), (CALM, STEP))),
}


def sheet() -> tuple[list[Picture], dict[str, object]]:
    """His frames, and what to play."""
    poses, clips = played(CLIPS)
    return [figure(pose) for pose in poses], {
        "frame": {"width": WIDTH, "height": HEIGHT},
        "stands": {"column": MIDDLE, "row": GROUND},
        "clips": clips,
    }
