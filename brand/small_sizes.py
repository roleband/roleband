"""The sizes too small for the drawing, set square by square: one character is one pixel.

A drawing of 60 squares shrunk to 16 or 32 pixels turns to blur, so each of these sizes is its
own. A picture is a list of parts stamped onto an empty square. He keeps one size and one place
in every state: only his eyes, the lantern and the sign beside him change, and asleep he settles
down with the lantern on the ground. In the menu bar he is solid and has no lantern.

Marks have one ink, `#`; an app or the system colours it. In the colour icons each letter
names a colour of the drawing (`COLOURS`). A `.` is empty in both.
"""

import drawing

Part = tuple[str, int, int]

# --- marks, 36 pixels: the menu bar on a Retina display ---

_AWAKE_36 = """
................###.......
..............######......
.............########.....
............#########.....
...........##########.....
..........############....
.........#############....
#........#############....
##......##############....
##.....################...
###...#################...
####.##################...
########################..
########################..
#########################.
#########################.
#########################.
##########################
#######...######...#######
######.....####.....######
######.....####.....######
######.....####.....######
######.....####.....######
######.....####.....######
######.....####.....######
######.....####.....######
.#####.....####.....#####.
.######...######...######.
.########################.
..######################..
...####################...
.....################.....
.......############.......
..........######..........
"""
#: The same shape; his eyes follow the light.
_LOOKING_36 = """
................###.......
..............######......
.............########.....
............#########.....
...........##########.....
..........############....
.........#############....
#........#############....
##......##############....
##.....################...
###...#################...
####.##################...
########################..
########################..
#########################.
#########################.
#########################.
##########################
#########...######...#####
########.....####.....####
########.....####.....####
########.....####.....####
########.....####.....####
########.....####.....####
########.....####.....####
########.....####.....####
.#######.....####.....###.
.########...######...####.
.########################.
..######################..
...####################...
.....################.....
.......############.......
..........######..........
"""
_ASLEEP_36 = """
#............####.........
##.........#######........
###.......#########.......
####....############......
#####..##############.....
######################....
#######################...
########################..
#########################.
#########################.
##########################
##########################
#####.####.####.####.#####
#####......####......#####
######....######....######
##########################
.########################.
.########################.
..######################..
...####################...
.....################.....
.......############.......
..........######..........
"""
_SPARKS_36 = """
....##
....##
......
......
......
###...
###...
###...
"""
#: The light of a scan: a ray up by his tip, one across and one level with his cheek.
_RAY_UP_36 = """
..##
..##
.##.
##..
##..
"""
_RAY_ACROSS_36 = """
...##
.####
###..
#....
"""
_RAY_LEVEL_36 = """
#####
#####
"""
_NEEDS_36 = """
####
####
####
####
####
####
####
####
####
####
####
####
####
####
####
####
####
####
####
####
....
....
....
....
####
####
####
####
####
"""
_Z_36 = """
#########
#########
.....###.
....###..
...###...
..###....
.###.....
#########
#########
"""
_UPDATE_36 = """
...###...
...###...
...###...
...###...
...###...
...###...
...###...
#########
.#######.
..#####..
...###...
....#....
"""

# --- marks, 18 pixels: the menu bar on a standard display ---

_AWAKE_18 = """
.......###...
......####...
.....#####...
#....######..
##..#######..
##.########..
############.
############.
#############
###..###..###
###..###..###
###..###..###
###..###..###
.###########.
.###########.
..#########..
....#####....
"""
_LOOKING_18 = """
.......###...
......####...
.....#####...
#....######..
##..#######..
##.########..
############.
############.
#############
####..###..##
####..###..##
####..###..##
####..###..##
.###########.
.###########.
..#########..
....#####....
"""
_ASLEEP_18 = """
#.....###....
##...#####...
###.#######..
############.
############.
#############
#############
##...###...##
.###########.
.###########.
..#########..
....#####....
"""
_SPARKS_18 = """
..#
...
...
##.
##.
"""
_RAY_UP_18 = """
.#
#.
"""
_RAY_ACROSS_18 = """
.##
#..
"""
_RAY_LEVEL_18 = """
###
"""
_NEEDS_18 = """
##
##
##
##
##
##
##
##
##
##
..
..
##
##
"""
_Z_18 = """
#####
...#.
..#..
.#...
#####
"""
_UPDATE_18 = """
..#..
..#..
..#..
#####
.###.
..#..
"""

_STANDS_18, _STANDS_36 = (_AWAKE_18, 0, 1), (_AWAKE_36, 0, 1)
_LOOKS_18, _LOOKS_36 = (_LOOKING_18, 0, 1), (_LOOKING_36, 0, 1)
_LIES_18, _LIES_36 = (_ASLEEP_18, 0, 6), (_ASLEEP_36, 0, 12)

#: Menu bar marks: state, then pixel size, then parts. He is one solid shape at the left edge with
#: his eyes cut out, as tall as the square; the narrow space to his right is for the sign. He has no
#: lantern here: beside it he would be a third of the square, and an outline too thin to see.
#: "update" is the calm mark while an update can be installed.
MENU_BAR: dict[str, dict[int, list[Part]]] = {
    "calm": {18: [_STANDS_18, (_SPARKS_18, 13, 1)], 36: [_STANDS_36, (_SPARKS_36, 25, 3)]},
    "looking": {
        18: [_LOOKS_18, (_RAY_UP_18, 11, 0), (_RAY_ACROSS_18, 13, 3), (_RAY_LEVEL_18, 14, 7)],
        36: [_LOOKS_36, (_RAY_UP_36, 22, 0), (_RAY_ACROSS_36, 26, 6), (_RAY_LEVEL_36, 28, 13)],
    },
    "needs-you": {18: [_STANDS_18, (_NEEDS_18, 15, 3)], 36: [_STANDS_36, (_NEEDS_36, 29, 4)]},
    "asleep": {18: [_LIES_18, (_Z_18, 12, 0)], 36: [_LIES_36, (_Z_36, 24, 1)]},
    "update": {
        18: [_STANDS_18, (_SPARKS_18, 13, 1), (_UPDATE_18, 13, 12)],
        36: [_STANDS_36, (_SPARKS_36, 25, 3), (_UPDATE_36, 27, 22)],
    },
}

#: What the menu bar shows for a moment on the way into a state, before its mark: he looks round
#: and the light starts, he lies down, or he stands without a sign.
MENU_BAR_LEAD_IN: dict[str, list[dict[int, list[Part]]]] = {
    "calm": [{18: [_STANDS_18], 36: [_STANDS_36]}],
    "looking": [
        {18: [_LOOKS_18], 36: [_LOOKS_36]},
        {18: [_LOOKS_18, (_RAY_UP_18, 11, 0)], 36: [_LOOKS_36, (_RAY_UP_36, 22, 0)]},
    ],
    "needs-you": [{18: [_STANDS_18], 36: [_STANDS_36]}],
    "asleep": [{18: [_LIES_18], 36: [_LIES_36]}],
}

# --- marks, 32 and 16 pixels: the browser tab ---

_AWAKE_32 = """
..........###......
.........####......
........##.##......
.......##...##.....
......##....##.....
.#...##.....##.....
.##.##.......##....
.####........##....
.###.........##....
##...#....#...##...
##..###..###..##...
##..###..###..##...
##..###..###..##...
##..###..###..##...
##..###..###..##...
##...#....#...##...
.##..........##....
..##........##.....
...##########......
.....######........
"""
_POLE_32 = """
......######.
.....#######.
.....##...##.
....##....##.
....##.......
....##.......
...##........
...##........
...##........
...##........
..##.........
..##.........
..##.........
..##.........
.##..........
.##..........
.##..........
##...........
##...........
##...........
"""
_LANTERN_32 = """
...###...
.#######.
#########
.##...##.
.##...##.
.##...##.
.##...##.
.##...##.
.#######.
#########
"""
_SPARKS_32 = """
...##
...##
.....
.....
##...
##...
"""
_AWAKE_16 = """
.....##...
....#..#..
....#..#..
#..#....#.
###.....#.
#........#
#.##..##.#
#.##..##.#
#.##..##.#
.#......#.
..######..
"""
_POLE_16 = """
..###.
.#...#
.#....
.#....
.#....
.#....
#.....
#.....
"""
_LANTERN_16 = """
.##.
####
#..#
#..#
####
"""

#: The calm mark for a browser tab, by pixel size.
TAB: dict[int, list[Part]] = {
    16: [(_AWAKE_16, 0, 5), (_POLE_16, 9, 0), (_LANTERN_16, 12, 2)],
    32: [(_AWAKE_32, 0, 12), (_POLE_32, 17, 0), (_LANTERN_32, 23, 4), (_SPARKS_32, 13, 4)],
}

# --- marks, 16 to 32 pixels: the Windows notification area ---

# He stands here as in a browser tab. A sign stands beside his tip on the left, so the shape alone tells
# one state from another: an exclamation mark needs the person, a cross says the engine has stopped,
# and an arrow down is an update to install.

_LOOKING_16 = """
.....##...
....#..#..
....#..#..
#..#....#.
###.....#.
#........#
#..##.##.#
#..##.##.#
#..##.##.#
.#......#.
..######..
"""
_LANTERN_LIT_16 = """
.##.
####
####
####
####
"""
_LIGHT_16 = """
#..#
#..#
"""
_ASLEEP_16 = """
....##....
..##..#...
.#.....#..
#.......#.
#.##.##.#.
.#.....#..
..#####...
"""
_LANTERN_DOWN_16 = """
.##.
.##.
####
#..#
#..#
####
"""
_Z_16 = """
####
..#.
.#..
####
"""
_NEEDS_16 = """
##
##
##
##
..
##
"""
_STOPPED_16 = """
#..#
.##.
.##.
#..#
"""
_UPDATE_16 = """
..#..
..#..
#.#.#
.###.
..#..
"""

_AWAKE_20 = """
......##....
.....#..#...
....#...#...
....#....#..
#..#.....#..
####......#.
#.........#.
#..........#
#..##..##..#
#..##..##..#
#..##..##..#
#..##..##..#
.#........#.
..#......#..
...######...
"""
_LOOKING_20 = """
......##....
.....#..#...
....#...#...
....#....#..
#..#.....#..
####......#.
#.........#.
#..........#
#...##..##.#
#...##..##.#
#...##..##.#
#...##..##.#
.#........#.
..#......#..
...######...
"""
_ASLEEP_20 = """
.....###....
...##...#...
.##......#..
#.........#.
#..........#
#.##...##..#
#..........#
.#........#.
..########..
"""
_POLE_20 = """
..####.
.#...#.
.#.....
.#.....
.#.....
.#.....
.#.....
#......
#......
#......
#......
"""
_LANTERN_20 = """
..#..
.###.
#####
#...#
#...#
#...#
#####
"""
_LANTERN_LIT_20 = """
..#..
.###.
#####
#####
#####
#####
#####
"""
_LANTERN_DOWN_20 = """
..#..
.#.#.
.###.
#####
#...#
#...#
#...#
#####
"""
_LIGHT_20 = """
#.#.#
#.#.#
"""
_Z_20 = """
#####
...#.
..#..
.#...
#####
"""
_NEEDS_20 = """
##
##
##
##
##
..
##
##
"""
_STOPPED_20 = """
##.##
.###.
..#..
.###.
##.##
"""
_UPDATE_20 = """
..#..
..#..
..#..
..#..
#####
.###.
..#..
"""

_AWAKE_24 = """
.......##.....
......####....
.....##.##....
.....##.##....
....##...##...
#...##...##...
##.##.....##..
####......##..
##.........##.
##..........##
##.###..###.##
##.###..###.##
##.###..###.##
##.###..###.##
.##........##.
..##......##..
...########...
"""
_LOOKING_24 = """
.......##.....
......####....
.....##.##....
.....##.##....
....##...##...
#...##...##...
##.##.....##..
####......##..
##.........##.
##..........##
##...##..##.##
##...##..##.##
##...##..##.##
##...##..##.##
.##........##.
..##......##..
...########...
"""
_ASLEEP_24 = """
......###.....
....######....
..###....##...
.##.......##..
##.........##.
##..........##
##.###..###.##
##..........##
.##........##.
..##########..
"""
_POLE_24 = """
...#####
..######
.##...##
.##.....
.##.....
##......
##......
##......
##......
##......
##......
##......
##......
##......
"""
_LANTERN_24 = """
..###..
.#####.
#######
##...##
##...##
##...##
##...##
#######
"""
_LANTERN_LIT_24 = """
..###..
.#####.
#######
#######
#######
#######
#######
#######
"""
_LANTERN_DOWN_24 = """
..###..
..#.#..
.#####.
#######
##...##
##...##
##...##
#######
"""
_LIGHT_24 = """
#..#..#
#..#..#
#..#..#
"""
_Z_24 = """
#####
...##
..##.
.##..
#####
"""
_NEEDS_24 = """
###
###
###
###
###
...
###
###
"""
_STOPPED_24 = """
##..##
######
.####.
.####.
######
##..##
"""
_UPDATE_24 = """
..##..
..##..
..##..
#.##.#
######
.####.
..##..
"""

_LOOKING_32 = """
..........###......
.........####......
........##.##......
.......##...##.....
......##....##.....
.#...##.....##.....
.##.##.......##....
.####........##....
.###.........##....
##....#....#..##...
##...###..###.##...
##...###..###.##...
##...###..###.##...
##...###..###.##...
##...###..###.##...
##....#....#..##...
.##..........##....
..##........##.....
...##########......
.....######........
"""
_LANTERN_LIT_32 = """
...###...
.#######.
#########
.#######.
.#######.
.#######.
.#######.
.#######.
.#######.
#########
"""
_LIGHT_32 = """
##..##..##
##..##..##
##..##..##
"""
_ASLEEP_32 = """
.........####......
.......#######.....
.....####...##.....
...###.......##....
..##..........##...
.##............##..
##..............##.
##.#...#..#...#.##.
##.##.##..##.##.##.
##..###....###..##.
.##............##..
..##..........##...
...############....
.....########......
"""
_LANTERN_DOWN_32 = """
...###...
..#...#..
...###...
.#######.
#########
.##...##.
.##...##.
.##...##.
.##...##.
.#######.
#########
"""
_Z_32 = """
######
######
...##.
..##..
.##...
######
######
"""
_NEEDS_32 = """
###
###
###
###
###
###
...
...
###
###
"""
_STOPPED_32 = """
##....##
###..###
.######.
..####..
..####..
.######.
###..###
##....##
"""
_UPDATE_32 = """
...##...
...##...
...##...
...##...
##.##.##
########
.######.
..####..
...##...
"""

#: Him standing, by pixel size, for the signs to stand beside.
_STANDS: dict[int, list[Part]] = {
    16: TAB[16],
    20: [(_AWAKE_20, 0, 5), (_POLE_20, 11, 0), (_LANTERN_20, 14, 2)],
    24: [(_AWAKE_24, 0, 7), (_POLE_24, 13, 0), (_LANTERN_24, 17, 3)],
    32: TAB[32][:3],
}


def _beside(signs: dict[int, Part]) -> dict[int, list[Part]]:
    return {size: [*_STANDS[size], sign] for size, sign in signs.items()}


#: Notification area marks: state as `TrayArt.cs` names its file, then pixel size, then parts.
TRAY: dict[str, dict[int, list[Part]]] = {
    "ready": {**_STANDS, 32: TAB[32]},
    "scanning": {
        16: [(_LOOKING_16, 0, 5), (_POLE_16, 9, 0), (_LANTERN_LIT_16, 12, 2), (_LIGHT_16, 12, 8)],
        20: [(_LOOKING_20, 0, 5), (_POLE_20, 11, 0), (_LANTERN_LIT_20, 14, 2), (_LIGHT_20, 14, 10)],
        24: [(_LOOKING_24, 0, 7), (_POLE_24, 13, 0), (_LANTERN_LIT_24, 17, 3), (_LIGHT_24, 17, 12)],
        32: [(_LOOKING_32, 0, 12), (_POLE_32, 17, 0), (_LANTERN_LIT_32, 23, 4), (_LIGHT_32, 22, 16)],
    },
    "paused": {
        16: [(_ASLEEP_16, 0, 9), (_LANTERN_DOWN_16, 11, 10), (_Z_16, 8, 4)],
        20: [(_ASLEEP_20, 0, 11), (_LANTERN_DOWN_20, 14, 12), (_Z_20, 10, 5)],
        24: [(_ASLEEP_24, 0, 14), (_LANTERN_DOWN_24, 16, 16), (_Z_24, 13, 7)],
        32: [(_ASLEEP_32, 0, 18), (_LANTERN_DOWN_32, 22, 21), (_Z_32, 16, 8)],
    },
    "attention": _beside({16: (_NEEDS_16, 1, 0), 20: (_NEEDS_20, 1, 0), 24: (_NEEDS_24, 0, 0), 32: (_NEEDS_32, 3, 1)}),
    "stopped": _beside({16: (_STOPPED_16, 0, 0), 20: (_STOPPED_20, 0, 0), 24: (_STOPPED_24, 0, 0), 32: (_STOPPED_32, 0, 1)}),
    "update": _beside({16: (_UPDATE_16, 0, 0), 20: (_UPDATE_20, 0, 0), 24: (_UPDATE_24, 0, 0), 32: (_UPDATE_32, 0, 0)}),
}

# --- the app icon in colour, 26 to 14 pixels: the tile of an icon from 36 pixels down to 16 ---

COLOURS = {
    "o": drawing.EDGE, "O": drawing.EDGE_SHADE, "y": drawing.BODY, "g": drawing.CORE,
    "r": drawing.TIP, "p": drawing.CHEEK, "K": drawing.EYE, "w": drawing.EYE_LIGHT,
    "m": drawing.METAL_LIGHT, "M": drawing.METAL, "D": drawing.METAL_DARK,
    "l": drawing.GLASS, "W": drawing.GLASS_BRIGHT, "s": drawing.SPARK_LIGHT, "e": drawing.SPARK,
    "h": drawing.HALO, "H": drawing.HALO_NEAR, "k": drawing.LANTERN_HALO, "j": drawing.LANTERN_HALO_NEAR,
    "G": drawing.GROUND, "P": drawing.POOL,
}

_TILE_26 = """
..................mmmmkkk.
.................mmkjmjkkk
................kmjjMMMjjk
...............ekmjMMMMMjk
...............kmmjlWWWljj
.............s.kmjjlWWWljj
...............kmjjlWWWljj
.....hhhhhss...kmjjlWWWljj
...hhhhhhhsshh.mmkMMMMMMMk
..hhhhHHHHHhhhhmkkjjjjjjjk
.hhhHHHHrrrHHhhm.kkkjjjkkk
hhhHHHHrrprrHHmmh.kkkkkkk.
hhHHHHorpppoHHmhhh..kkk...
hhrHHooyyyyoHHmhhh........
hHrrooyyyyyoommHhh........
hHooooyyyyyyoooHhhh.......
hHoKKKKgggKKKKoohhh.......
hHoKwKKgggKwKKoHhhh.......
hHoKKKKgggKKKKoHhhh.......
hooKKKKgggKKKKOHhh........
hooKKKKgggKKKKOhhh........
hhoppggggggppOHhhh........
hhhoppggggppOHhhh.........
.hhhHOOOOOOOHhhh..........
GGPPPPPPPPPPPPPGGGGGGGGGGG
GGGGPPPPPPPPPGGGGGGGGGGGGG
"""
_TILE_22 = """
...............mmmkk..
..............mkkmkkkk
.............kmjMMMMjk
.............mjMMMMMMj
............kmjlWWWWlj
...hhhhhhhh.kmjlWWWWlj
..hhhhrrhhhhkmjlWWWWlj
.hhhHrrrHHhhmkjlWWWWlj
hhhHrrpprHHhmkkMMMMMMk
hrHHrpooorHHmhkkjjjjkk
hrrHooyyooHHmhhkkkkkk.
hrrooyyyyooHmhhh......
HoooyyyyyyomHHhh......
HooyyyggyyyooHhh......
HooKKKggKKKoOHhh......
hooKwKggKwKoOhhh......
hooKKKggKKKoOhh.......
hooKKKggKKKoOhh.......
hoppggggggppOh........
.hOOOooooOOOh.........
GPPPPPPPPPPPPGGGGGGGGG
GGGPPPPPPPPGGGGGGGGGGG
"""
_TILE_18 = """
............mmmk..
...........mkkmkkk
..........kmjMMMjk
..........kmMMMMMj
....hhhh..mjlWWWlj
..hhhrrhhhmjlWWWlj
.hhHrrrHHhmjlWWWlj
hrHHrporHHmkMMMMMk
hrrHoyooHmHkkjjjkk
hrooyyyoHmHhkkkkk.
HooyyyyoomHHh.....
HoyyyyyyooHHh.....
HoKKKggKKKOHh.....
hoKwKggKwKOhh.....
hoKKKggKKKOhh.....
hoppggggppOh......
.hOOooooOOh.......
GPPPPPPPPPPGGGGGGG
"""
_TILE_14 = """
.........mmm..
........m.kMk.
........mkMMMk
....r...mklWlk
..hrrrhhmklWlk
.hhoyohhmkMMMk
hrhoyyohmhkkk.
hooyyyyomh....
howKggwKoh....
hoKKggKKoh....
hoKKggKKoh....
hopggggpoh....
.hooooooh.....
GGPPPPPPGGGGGG
"""

#: The app icon's tile by pixel size, in the letters of `COLOURS`.
TILE = {14: _TILE_14, 18: _TILE_18, 22: _TILE_22, 26: _TILE_26}


def rows(part: str) -> list[str]:
    lines = part.strip("\n").split("\n")
    if len({len(line) for line in lines}) != 1:
        raise ValueError(f"The rows of a part differ in length:\n{part}")
    return lines


def stamp(parts: list[Part], size: int) -> set[drawing.Square]:
    """The inked pixels of a mark. A part that leaves the square is refused, never cut off."""
    ink = set()
    for part, left, top in parts:
        for y, line in enumerate(rows(part), top):
            for x, character in enumerate(line, left):
                if character == "#":
                    if not (0 <= x < size and 0 <= y < size):
                        raise ValueError(f"A part leaves the {size} px square at {x}, {y}")
                    ink.add((x, y))
    return ink
