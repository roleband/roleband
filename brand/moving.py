"""His movements: which poses follow each other, and for how long.

A clip is a list of poses with the milliseconds each stays. Every pose is drawn once onto one
sheet, one pixel a square and nothing behind him, and a clip names its frames by their place on
it. An app plays a clip by showing those frames in order, enlarged by a whole number with no
smoothing; it moves him across a screen by whole squares, and draws a plane where it flies.

A clip that loops lasts as long as its state does. Walking stands for work that is going on; at
rest he stays where he is, and only his eyelids move, or the letters over him while he sleeps.
The other clips play once and hold their last frame. `still` is the frame that says the same
without moving, for a person who asked for less motion.
"""

from dataclasses import dataclass, replace

import drawing
from drawing import TIP_ROWS, TIP_ROWS_ASLEEP, Pose

#: A frame's columns and rows, his middle column in it, and the picture's row at its top.
WIDTH, HEIGHT, MIDDLE, TOP_ROW = 60, 51, 19, 5

CALM = Pose()
LIT = Pose(lantern=(26, 17), glass="lit", lift=2)
ASLEEP = Pose(tip=TIP_ROWS_ASLEEP, eyes="shut", lantern=(22, 36), glass="out", grounded=True, sign="sleep")
RAISED = Pose(look="down", lantern=(26, 13), glass="lit", lift=3)

STEP = 90
BLINK = 130


@dataclass(frozen=True)
class Clip:
    frames: tuple[tuple[Pose, int], ...]
    loop: bool = False
    #: Which of the frames stands for the clip when nothing may move.
    still: int = -1


def _raise(end: Pose) -> list[tuple[Pose, int]]:
    """The lantern goes up a row at a time and lights halfway."""
    start = CALM.lantern[1]
    rows = range(start - 2, end.lantern[1], -2)
    return [(replace(end, lantern=(26, row), glass="low" if row > start - 4 else "lit", lift=(start - row) // 3), STEP)
            for row in rows] + [(end, STEP)]


def _wake() -> list[tuple[Pose, int]]:
    """He stretches, opens his eyes, then picks the lantern up and it lights."""
    down = replace(ASLEEP, sign="")
    stretch = [replace(down, tip=tip) for tip in (10, 12, 14, 16)]
    up = [replace(down, tip=TIP_ROWS, eyes="blink"), replace(down, tip=TIP_ROWS, eyes="open", look="right"),
          Pose(lantern=(24, 28), glass="out", lift=-2), Pose(lantern=(26, 23), glass="low", lift=0)]
    return [(down, 400), *((pose, STEP) for pose in stretch), *((pose, 160) for pose in up), (CALM, STEP)]


def _walk(look: str) -> list[tuple[Pose, int]]:
    side = replace(LIT, look=look)
    return [(replace(side, hop=hop, lantern=(26 + sway, 17), rise=rise), STEP * 2)
            for hop, sway, rise in ((1, 0, 0), (0, 0, 1), (1, 1, 1), (0, 1, 0))]


CLIPS: dict[str, Clip] = {
    # Nothing is happening: he stands, and blinks now and then.
    "calm": Clip(((CALM, 5200), (replace(CALM, eyes="blink"), BLINK)), loop=True, still=0),
    # An empty page opens: he lifts the lantern, is glad, and lowers it again.
    "greet": Clip((*_raise(replace(RAISED, look="ahead")), (replace(RAISED, eyes="happy"), 900),
                   *_raise(replace(RAISED, look="ahead"))[::-1], (CALM, STEP))),
    # The way out is pointed at: he holds the lantern over it.
    "point": Clip(tuple(_raise(RAISED))),
    "wake": Clip(tuple(_wake())),
    "settle": Clip((*_wake()[::-1], (ASLEEP, STEP))),
    # Work waits: he sleeps, and only the letters drift.
    "asleep": Clip(tuple((replace(ASLEEP, drift=drift), 800) for drift in (0, 1, 2)), loop=True, still=0),
    # Work goes on: he walks with the lantern lit, then stops and opens its light.
    "walk-left": Clip(tuple(_walk("left")), loop=True, still=1),
    "walk-right": Clip(tuple(_walk("right")), loop=True, still=1),
    "shine": Clip(tuple((replace(LIT, look="right", beam=beam / 4), STEP) for beam in range(1, 5))),
    # Something landed in his light.
    "found": Clip(((replace(LIT, beam=1, eyes="happy"), 1400), (replace(LIT, beam=1, look="right"), STEP))),
    # It is the person's turn: the lantern is out, and he does not move.
    "needs-you": Clip(((Pose(lantern=(24, 14), glass="out", lift=5, sign="needs"), 1000),)),
}

PLANES = {"plane": drawing.PAPER, "plane-gold": drawing.GOLD}


def sheet() -> tuple[list[drawing.Picture], dict[str, object]]:
    """Every different frame once, in the order the clips first show it, and what to play.

    A square of him that would fall outside the frame is refused, never cut off."""
    poses: list[Pose] = []
    clips = {}
    for name, clip in CLIPS.items():
        order = []
        for pose, duration in clip.frames:
            if pose not in poses:
                poses.append(pose)
            order.append([poses.index(pose), duration])
        clips[name] = {"frames": order, "loop": clip.loop, "still": order[clip.still][0]}
    pictures = []
    for pose in poses:
        picture = {(x, y - TOP_ROW): colour for (x, y), colour in drawing.figure(pose, MIDDLE).items()}
        outside = [square for square in picture if not (0 <= square[0] < WIDTH and 0 <= square[1] < HEIGHT)]
        if outside:
            raise ValueError(f"{pose} leaves its frame at {sorted(outside)[0]}")
        pictures.append(picture)
    return pictures, {
        "frame": {"width": WIDTH, "height": HEIGHT},
        "stands": {"column": MIDDLE, "row": drawing.GROUND_ROW - TOP_ROW},
        "clips": clips,
    }
