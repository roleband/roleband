"""The sizes too small for the drawing, set square by square: one character is one pixel.

A drawing of 60 squares shrunk to 16 or 32 pixels turns to blur, so each of these sizes is its
own. A picture is a list of parts stamped onto an empty square. He keeps one size and one place
in every state: only his eyes and the sign beside him change, and asleep he settles down. In the
Mac menu bar, by the Windows clock and in a browser's tab he has no lantern: the marks are solid,
and the tab shows him in his colours.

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

# --- marks, 16 to 32 pixels: the Windows notification area ---

# He is the shape of the menu bar, set again for each size. Beside him an exclamation mark needs the
# person, a cross says the engine has stopped, and an arrow down is an update to install.

_STANDING_16 = """
......##...
.....####..
....#####..
#...#####..
##.#######.
##########.
##########.
###########
##..###..##
##..###..##
##..###..##
##..###..##
.#########.
.#########.
...#####...
"""
_SPARKLES_16 = """
..#
...
...
##.
##.
"""
_WATCHING_16 = """
......##...
.....####..
....#####..
#...#####..
##.#######.
##########.
##########.
###########
###..###..#
###..###..#
###..###..#
###..###..#
.#########.
.#########.
...#####...
"""
_BEAM_UP_16 = """
.#
#.
"""
_BEAM_ACROSS_16 = """
.##
#..
"""
_BEAM_LEVEL_16 = """
###
"""
_LYING_16 = """
....##.....
#..#####...
##.######..
##########.
###########
###########
#...###...#
.#########.
.#########.
...#####...
"""
_SNORE_16 = """
#####
...#.
..#..
.#...
#####
"""
_ALERT_16 = """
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
_CROSS_16 = """
##.##
.###.
..#..
.###.
##.##
"""
_ARROW_16 = """
.##.
.##.
.##.
.##.
####
.##.
"""
_STANDING_20 = """
.......###....
......#####...
.....######...
....#######...
#...########..
##.#########..
############..
#############.
#############.
##############
##...####...##
##...####...##
##...####...##
##...####...##
##...####...##
.############.
.############.
..##########..
....######....
"""
_SPARKLES_20 = """
...#
....
....
##..
##..
"""
_WATCHING_20 = """
.......###....
......#####...
.....######...
....#######...
#...########..
##.#########..
############..
#############.
#############.
##############
###...####...#
###...####...#
###...####...#
###...####...#
###...####...#
.############.
.############.
..##########..
....######....
"""
_BEAM_UP_20 = """
..#
.#.
#..
"""
_BEAM_ACROSS_20 = """
..##
##..
"""
_BEAM_LEVEL_20 = """
####
"""
_LYING_20 = """
......###.....
#....#####....
##..#######...
############..
#############.
##############
##############
#....####....#
##############
.############.
.############.
..##########..
....######....
"""
_SNORE_20 = """
######
....#.
...#..
..#...
.#....
######
"""
_ALERT_20 = """
###
###
###
###
###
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
###
"""
_CROSS_20 = """
##..##
.####.
..##..
..##..
.####.
##..##
"""
_ARROW_20 = """
.###.
.###.
.###.
.###.
#####
.###.
..#..
"""
_STANDING_24 = """
.........###.....
........#####....
.......######....
......#######....
......#######....
#....#########...
##...#########...
##..##########...
###############..
###############..
################.
################.
#################
####..#####..####
###....###....###
###....###....###
###....###....###
###....###....###
####..#####..####
.###############.
.###############.
...###########...
.....#######.....
"""
_SPARKLES_24 = """
...##
...##
.....
.....
##...
##...
"""
_WATCHING_24 = """
.........###.....
........#####....
.......######....
......#######....
......#######....
#....#########...
##...#########...
##..##########...
###############..
###############..
################.
################.
#################
#####..#####..###
####....###....##
####....###....##
####....###....##
####....###....##
#####..#####..###
.###############.
.###############.
...###########...
.....#######.....
"""
_BEAM_UP_24 = """
..#
.##
##.
#..
"""
_BEAM_ACROSS_24 = """
..###
###..
"""
_BEAM_LEVEL_24 = """
#####
#####
"""
_LYING_24 = """
........###......
#.....#######....
##...#########...
###.###########..
################.
#################
#################
#################
##.##.#####.##.##
###..#######..###
#################
.###############.
.###############.
...###########...
.....#######.....
"""
_SNORE_24 = """
#######
#######
...##..
..##...
.##....
#######
#######
"""
_ALERT_24 = """
###
###
###
###
###
###
###
###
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
###
"""
_CROSS_24 = """
##...##
###.###
.#####.
..###..
.#####.
###.###
##...##
"""
_ARROW_24 = """
..##..
..##..
..##..
..##..
..##..
..##..
######
.####.
..##..
"""
_STANDING_32 = """
..............###......
............######.....
...........########....
..........#########....
.........##########....
........###########....
.......#############...
#......#############...
##....##############...
##...################..
###..################..
###.#################..
#####################..
#####################..
######################.
######################.
#######################
######...#####...######
#####.....###.....#####
#####.....###.....#####
#####.....###.....#####
#####.....###.....#####
#####.....###.....#####
#####.....###.....#####
#####.....###.....#####
######...#####...######
.#####################.
.#####################.
..###################..
....###############....
.......#########.......
"""
_SPARKLES_32 = """
....##
....##
......
......
......
###...
###...
###...
"""
_WATCHING_32 = """
..............###......
............######.....
...........########....
..........#########....
.........##########....
........###########....
.......#############...
#......#############...
##....##############...
##...################..
###..################..
###.#################..
#####################..
#####################..
######################.
######################.
#######################
########...#####...####
#######.....###.....###
#######.....###.....###
#######.....###.....###
#######.....###.....###
#######.....###.....###
#######.....###.....###
#######.....###.....###
########...#####...####
.#####################.
.#####################.
..###################..
....###############....
.......#########.......
"""
_BEAM_UP_32 = """
..##
..##
.##.
##..
##..
"""
_BEAM_ACROSS_32 = """
...##
.####
###..
#....
"""
_BEAM_LEVEL_32 = """
#####
#####
"""
_LYING_32 = """
...........####........
#........########......
##......##########.....
###....############....
####..##############...
####################...
#####################..
######################.
######################.
#######################
#######################
####.###.#####.###.####
####.....#####.....####
#####...#######...#####
#######################
.#####################.
.#####################.
..###################..
....###############....
.......#########.......
"""
_SNORE_32 = """
########
########
....##..
...##...
..##....
.##.....
########
########
"""
_ALERT_32 = """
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
####
####
####
####
"""
_CROSS_32 = """
###...###
####.####
.#######.
..#####..
...###...
..#####..
.#######.
####.####
###...###
"""
_ARROW_32 = """
..####..
..####..
..####..
..####..
..####..
..####..
########
.######.
..####..
...##...
"""

#: Notification area marks: state as `TrayArt.cs` names its file, then pixel size, then parts. As in
#: the Mac menu bar he is solid, alone and at the left edge, and signs stand to his right.
TRAY: dict[str, dict[int, list[Part]]] = {
    "ready": {
        16: [(_STANDING_16, 0, 1), (_SPARKLES_16, 12, 1)],
        20: [(_STANDING_20, 0, 1), (_SPARKLES_20, 15, 2)],
        24: [(_STANDING_24, 0, 1), (_SPARKLES_24, 18, 2)],
        32: [(_STANDING_32, 0, 1), (_SPARKLES_32, 22, 3)],
    },
    "scanning": {
        16: [(_WATCHING_16, 0, 1), (_BEAM_UP_16, 10, 0), (_BEAM_ACROSS_16, 12, 3), (_BEAM_LEVEL_16, 13, 7)],
        20: [(_WATCHING_20, 0, 1), (_BEAM_UP_20, 12, 0), (_BEAM_ACROSS_20, 14, 4), (_BEAM_LEVEL_20, 15, 9)],
        24: [(_WATCHING_24, 0, 1), (_BEAM_UP_24, 14, 0), (_BEAM_ACROSS_24, 17, 5), (_BEAM_LEVEL_24, 18, 10)],
        32: [(_WATCHING_32, 0, 1), (_BEAM_UP_32, 20, 0), (_BEAM_ACROSS_32, 23, 6), (_BEAM_LEVEL_32, 25, 13)],
    },
    "paused": {
        16: [(_LYING_16, 0, 6), (_SNORE_16, 11, 0)],
        20: [(_LYING_20, 0, 7), (_SNORE_20, 14, 0)],
        24: [(_LYING_24, 0, 9), (_SNORE_24, 17, 1)],
        32: [(_LYING_32, 0, 12), (_SNORE_32, 23, 1)],
    },
    "attention": {
        16: [(_STANDING_16, 0, 1), (_ALERT_16, 13, 2)],
        20: [(_STANDING_20, 0, 1), (_ALERT_20, 16, 3)],
        24: [(_STANDING_24, 0, 1), (_ALERT_24, 19, 3)],
        32: [(_STANDING_32, 0, 1), (_ALERT_32, 26, 4)],
    },
    "stopped": {
        16: [(_STANDING_16, 0, 1), (_CROSS_16, 11, 0)],
        20: [(_STANDING_20, 0, 1), (_CROSS_20, 14, 0)],
        24: [(_STANDING_24, 0, 1), (_CROSS_24, 17, 0)],
        32: [(_STANDING_32, 0, 1), (_CROSS_32, 23, 0)],
    },
    "update": {
        16: [(_STANDING_16, 0, 1), (_ARROW_16, 12, 8)],
        20: [(_STANDING_20, 0, 1), (_ARROW_20, 15, 11)],
        24: [(_STANDING_24, 0, 1), (_ARROW_24, 18, 14)],
        32: [(_STANDING_32, 0, 1), (_ARROW_32, 24, 19)],
    },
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


# --- a browser's tab, 32 and 16 pixels ---

# He is in colour with nothing behind him, so one picture serves a tab strip of any colour: his body
# is far brighter than a dark strip, and his eyes far darker than a light one. The two sparks of the
# menu bar mark are here too, both in the orange of his edge, which shows better on white than yellow.

_TAB_32 = """
...............rrr..............
..............rrrrr..........ee.
............rrrrrrr..........ee.
...........rrrrrprrr............
..........rrrrppprrr............
.........rrrrppppprrr...........
.........oooyyyyyyooo....eee....
........oooyyyyyyyooo....eee....
r......ooooyyyyyyyyooo...eee....
rr....ooooyyyyyyyyyooo..........
rrr...oooyyyyyyyyyyyooo.........
rrrr.oooyyyyyyyyyyyyooo.........
ooooooooyyyyyyyyyyyyyooo........
oooyyyyyyyggggyyyyyyyooo........
oooyKKKKyggggggggyKKKKOOO.......
oooKKKKKKggggggggKKKKKKOO.......
oooKwwKKKggggggggKwwKKKOOO......
oooKwwKKKggggggggKwwKKKOOO......
oooKKKKKKggggggggKKKKKKOOO......
oooKKKKKKggggggggKKKKKKOOO......
oooKKKKKKggggggggKKKKKKOOO......
oooKKKKwKggggggggKKKKwKOOO......
oooKKKKKKggggggggKKKKKKOOO......
oooyKKKKggggggggggKKKKyOOO......
oooyppggggggggggggggppyOOO......
.ooppppggggggggggggppppOO.......
.OOppppggggggggggggppppOO.......
..OOppyggggggggggggyppOO........
...OOOOOOggggggggOOOOOO.........
....OOOOOOOOOOOOOOOOOO..........
......OOOOOOOOOOOOOO............
.........OOOOOOOO...............
"""
_TAB_16 = """
........rr......
.......rrrr....e
......rrppr.....
.....ooyyoo..ee.
r...ooyyyyo..ee.
rr..oyyyyyoo....
ooooyyyyyyyo....
ooyyyygggyyoo...
oyKKKggggKKKyo..
oyKwKggggKwKyO..
oyKKKggggKKKyO..
oyKKKggggKKKyO..
oyKKKggggKKKyO..
opppggggggpppO..
.OppggggggppO...
...OOOOOOOO.....
"""

#: Him and two sparks for a browser's tab by pixel size, in the letters of `COLOURS`, as tall as the square.
TAB = {16: _TAB_16, 32: _TAB_32}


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
