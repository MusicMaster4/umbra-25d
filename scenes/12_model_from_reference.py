"""A real object modelled from a reference drawing: the Piper PA-28-161 Warrior II, a four-seat light aircraft.

Reference: scenes/refs/pa28_warrior.png = "Piper PA-28-161 Cherokee Warrior II 3-view line drawing.png", Wikimedia
Commons (Piper Warrior II Pilot's Information Manual, 1976), public domain (published without a valid notice).
Dimensions printed on it: length 23 ft 9.6 in (7.25 m), span 35 ft (10.67 m), height 7 ft 3.6 in (2.22 m), tailplane
12 ft 11.75 in (3.96 m), wing chord 5 ft 3 in (1.60 m) / tip 3 ft 6.2 in (1.07 m), track 10 ft (3.05 m), wheelbase
6 ft 8 in (2.03 m). Dihedral about 7 deg (measured on the front view).
The fuselage and fin numbers below came from `python -m umbra trace` on that picture (the commands are next to
them); wing, tail and gear sizes are the printed dimensions.

    python -m umbra view scenes/12_model_from_reference.py:warrior --expect length=7.25 span=10.67
    python -m umbra view scenes/12_model_from_reference.py:warrior --against scenes/refs/pa28_warrior.png \
        --side side --box 270,1812,1405,2275 --facing left
    python -m umbra view scenes/12_model_from_reference.py:warrior --against scenes/refs/pa28_warrior.png \
        --side top --rotate 90 --box 60,195,1240,1850     # box in the turned picture
    python -m umbra lint scenes/12_model_from_reference.py

Height: the drawing's side elevation stands 2.8 m from the wheels to the fin top; its 2.22 m is measured square to a
"static ground line" drawn tilted by several degrees. The model follows the elevation (fuselage level, both wheels on
the floor), so only length and span are declared.
"""
import math

from umbra import *

WHITE_PAINT = "#e8e6e0"
TRIM = "#24426e"
GLASS = "#1b232c"
GROUND = 0.50          # wheel bottoms are 0.50 m below the row the traces were cut at (--ground 2180)

# python -m umbra trace scenes/refs/pa28_warrior.png --box 270,1812,1405,2275 --ground 2180 \
#     --scale 269,1794,1400,1794=7.254 --flip --profile 20          (side: x = station, nose +; bottom / top heights)
# python -m umbra trace scenes/refs/pa28_warrior.png --box 720,60,980,1262 --scale 9,1254,1683,1254=10.668 \
#     --vertical --profile 24                                       (top: widths; station s = 3.62 - x)
# stations where the fin, the wing or the gear is inside the outline were read past (the fuselage line continues)
FUSELAGE = [  # (at, width, bottom, top)  heights above the trace's cut row
    (-3.30, 0.14, 0.64, 0.98),
    (-2.60, 0.50, 0.47, 1.08),
    (-2.00, 0.68, 0.39, 1.19),
    (-1.00, 0.96, 0.24, 1.23),
    (0.00, 1.15, 0.14, 1.33),
    (0.95, 1.18, 0.10, 1.44),
    (1.70, 1.18, 0.10, 1.26),
    (2.10, 1.10, 0.13, 1.01),
    (2.90, 0.93, 0.18, 0.90),
    (3.15, 0.62, 0.45, 0.88),
]
# the fin: trace --points 40 (same box, --ground 2180), the points from the fuselage top round the fin
FIN = [(-1.985, 1.276), (-2.287, 1.392), (-2.498, 1.546), (-3.133, 2.303), (-3.624, 2.274), (-3.303, 0.985),
       (-2.6, 1.0)]


def warrior_mesh():
    """The airframe, nose toward +Y, wheels on z = 0."""
    m = Mesh()
    m.body([dict(at=a, w=w, h=t - b, z=GROUND + (b + t) / 2, shape="round") for a, w, b, t in FUSELAGE], rings=40)
    sk = m.skin()
    sk.band(-3.3, 3.15, GROUND + 0.62, GROUND + 0.72, side=0, paint=TRIM)                     # cheat line
    sk.band(1.2, 2.08, GROUND + 1.03, None, side=0, paint=GLASS)                               # windscreen
    sk.patch([fillet([(0.88, GROUND + 1.06), (1.52, GROUND + 1.06), (1.5, GROUND + 1.40), (0.88, GROUND + 1.42)], 0.05),
              fillet([(0.24, GROUND + 1.08), (0.72, GROUND + 1.08), (0.72, GROUND + 1.40), (0.24, GROUND + 1.40)], 0.05),
              fillet([(-0.36, GROUND + 1.08), (0.08, GROUND + 1.08), (0.08, GROUND + 1.34), (-0.36, GROUND + 1.36)], 0.05)],
             side=0, paint=GLASS)                                                              # side windows
    # wings: constant-chord inner panel, tapered outer panel, 7 deg dihedral; the root sunk into the belly
    root = sk.point(1.55, height=GROUND + 0.17, side=1)
    dz = math.tan(math.radians(7))
    m.wing((0.25, 1.55, root[2]), sections=[(0, 1.6, 0, 0), (2.4, 1.6, 0, 2.4 * dz), (4.99, 1.07, -0.22, 4.99 * dz)],
           thickness=0.15, mirror=True)
    m.wing((0.0, -2.81, GROUND + 0.81), span=1.98, chord=0.76, tip="flat", thickness=0.1, camber=0, mirror=True)  # stabilator
    m.slab([(y, GROUND + z) for y, z in FIN], 0.1, round=0.03)                                 # fin, traced outline
    # spinner and propeller (74 in = 1.88 m)
    m.lathe([(0.2, 0, "corner"), (0.17, 0.2), (0.08, 0.38), (0, 0.47)], curve=True, at=(0, 3.15, GROUND + 0.66),
            rot=(-90, 0, 0), paint="#c9c9c9")
    for sgn in (1, -1):
        m.wing((0.0, 3.32, GROUND + 0.66), span=0.94 * sgn, chord=0.16, tip_chord=0.09, thickness=0.12, vertical=True,
               paint="#2b2b2b")
    # gear: main track 3.05 m, wheelbase 2.03 m
    for x in (-1.525, 1.525):
        m.wheel(0.21, 0.15, kind="car", at=(x, 0.72, 0.21), rot=(0, 0, 180 if x < 0 else 0), paint="#1d1d1d")
        m.tube([(x * 0.97, 0.72, 0.3), (x * 0.9, 0.85, GROUND + 0.3)], r=0.04, paint="#9a9a9a")
    m.wheel(0.17, 0.12, kind="car", at=(0, 2.75, 0.17), paint="#1d1d1d")
    m.tube([(0, 2.75, 0.25), (0, 2.85, GROUND + 0.3)], r=0.04, paint="#9a9a9a")
    return m


def warrior(s, at=(0, 0), rot=0, color=WHITE_PAINT):
    """The PA-28-161 Warrior II as one node, base centre on `at`, nose toward +Y."""
    return s.add(warrior_mesh(), at=at, rot=rot, color=color, name="warrior").expect(
        length=7.25, span=10.67, src="scenes/refs/pa28_warrior.png (Piper POH 1976)")


class ModelFromReference(Scene):
    look = NOIR.but(fade=(60, 120))          # the default fade starts 14 m out: a 10 m aircraft would dissolve
    duration = 8

    def build(s):
        plane = warrior(s, at=(0, 0), rot=-30)
        s.person(at=(-3.4, 3.6), color=AMBER, face=(0, 0))                 # 1.75 m for scale
        s.cam.set(pos=(-9.5, 7.5, 3.4), look=(0, 0, 0.9), lens=32)
        s.cam.orbit(-35, t=0, dur=8)
        s.label(plane.anchor((0, -3.2, 2.5)), "PA-28-161 Warrior II", style="line", t=1, out=7)
