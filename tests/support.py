"""Support and contact: things that hang, things that rest on thin or lattice parts, things carried while driving.
Correct stagings next to the matching mistakes, so that the checks are shown to pass the one and catch the other.

    python -m umbra lint    tests/support.py
    python -m umbra physics tests/support.py
    python -m umbra sheet   tests/support.py        # the flagged crates: the magenta circle rides with the forklift

Correct - lint and physics must say nothing about these:
  A  a load hanging 10 cm above the ground from a thin s.cable (r = 8 mm), its trolley moving along the jib
  B  that trolley hanging under the jib's bottom chords (a Mesh.truss): its top touches the chords between their
     vertices and its corners stick out beside them (trolley.hangs_from(jib))
  C  a slewing ring resting on the top rungs of a lattice mast, turning through 90 degrees (ring.rests_on(mast)):
     its rim crosses the rungs wherever it happens to be
  D  a crate 5 mm above two fork tines whose tips stick out past it, and a pallet with a crate on the same forks,
     both carried while the forklift drives and lifts (crate.rests_on(forks))
  I  carts driving around inside the corners of an L-shaped fence and of an L-shaped wall (each one mesh, so its
     box covers the empty corner), metres from them
Mistakes - each must be flagged (lint: "floating" / "clipping"; physics: FAIL rows):
  E  a cable that ends 5 cm short of its load (declared: load.hangs_from(cable)), and the same undeclared (physics
     catches it as a constant hover)
  F  a crate 6 cm above the tines it is declared to rest on
  G  a crate sunk 4 cm into the tines it is declared to rest on
  H  things hanging from nothing: a load on a cable whose top end is tied to a point in mid-air, a lamp declared
     to hang from a beam 30 cm above it, and one 30 cm under the open bottom of a canopy (a box without its bottom
     face: being under its roof is not being inside it - its nearest face, the roof, is 70 cm away)
  J  a cart driving into that wall
  K  a rower allowed in a boat GROUP (allow() covers the hull under it) whose feet still come out under the hull:
     allow() never covers going right through
"""
from umbra import *

STEEL, DARK = "#6a6a6a", "#3a3a3a"


def crane(s, x, name, short=0.0, declare=True):
    """A jib on two posts, a trolley under it, a thin cable down to a hook and a load 10 cm above the ground.
    short: how far above the load the cable ends (0 = on it)."""
    JZ = 3.6
    jib_m = Mesh().truss((-2.5, 0, 0), (2.5, 0, 0), width=1.155, section="triangle", bays=4, chord=0.05, lace=0.03)
    lo, hi = jib_m.bounds()
    for xx in (-2.4, 2.4):                                       # posts under the jib's bottom chords
        jib_m.box((0.12, 1.3, JZ + lo[2]), at=(xx, 0, lo[2] - (JZ + lo[2])), bottom=True)
    jib = s.add(jib_m, at=(x, 4, JZ), color=STEEL, name="jib_" + name)
    top = JZ + lo[2] - 0.002                                     # the trolley's top, 2 mm under the chords
    trolley = s.group("trolley_" + name, at=(x - 1.2, 4, top))
    tb = s.add(Mesh().box((0.9, 1.25, 0.25), at=(0, 0, -0.25), bottom=True), parent=trolley, color="#555555",
               name="trolley_box_" + name)
    trolley.move((x + 1.2, 4, top), t=0.5, dur=4.0, ease="inout")
    tb.hangs_from(jib)
    hook = s.group("hook_" + name, at=(0, 0, -0.25 - (top - 0.25 - 0.6)), parent=trolley)   # 0.6 m: load top
    cab = s.cable(tb.anchor((0, 0, -0.25)), hook.anchor((0, 0, short)), r=0.008, color="#9a9a9a", name="cable_" + name)
    load = s.add(Mesh().box((0.5, 0.5, 0.5)), at=(0, 0, -0.25), parent=hook, color=AMBER, mat="flat", name="load_" + name)
    if declare:
        load.hangs_from(cab)
    return load


def forklift(s, x, name, gap=0.005, pallet=False):
    """A forklift driving a curve, then lifting: a crate (or a pallet with a crate) rests on its tines, `gap` above."""
    fl = s.group("forklift_" + name, at=(x, -7, 0))
    s.add(Mesh().box((1.1, 2.1, 1.0), bottom=True, bevel=0.03), at=(0, 0.005, 0), parent=fl, color="#5e5e5e",
          name="body_" + name)                                   # (its front carries the backrest)
    carriage = s.group("carriage_" + name, at=(0, 1.08, 0.06), parent=fl)
    cm = Mesh().box((0.9, 0.05, 0.75), bottom=True)              # backrest and two tines
    for xx in (-0.24, 0.24):
        cm.box((0.11, 1.05, 0.045), at=(xx, 0.55, 0.0), bottom=True)
    forks = s.add(cm, parent=carriage, color="#7a7a7a", name="forks_" + name)
    if pallet:
        pl = Mesh()
        for xx in (-0.24, 0.24):
            pl.box((0.12, 0.9, 0.09), at=(xx, 0, 0), bottom=True)
        pl.box((0.9, 0.9, 0.03), at=(0, 0, 0.09), bottom=True).box((0.8, 0.8, 0.7), at=(0, 0, 0.125), bottom=True, bevel=0.02,
                                                                  paint="#8a8a8a")
        crate = s.add(pl, at=(0, 0.70, 0.045 + gap), parent=carriage, color="#555555", name="crate_" + name)
    else:
        crate = s.add(Mesh().box((0.8, 0.8, 0.7), bottom=True), at=(0, 0.66, 0.045 + gap), parent=carriage, color="#555555",
                      name="crate_" + name)
    crate.rests_on(forks)
    fl.follow([(x, -7), (x - 0.8, -4.0), (x - 2.0, -1.8), (x - 2.6, -0.6)], t=0.5, dur=4.0, ease="inout")
    carriage.move((0, 1.08, 1.0), t=4.8, dur=1.0, ease="inout")
    return crate


class Support(Scene):
    duration = 6
    look = NOIR.but(fade=(40, 80), dof=None)

    def build(s):
        # ---------------------------------------------------------------- A + B: correct
        crane(s, -12.0, "ok")
        # ---------------------------------------------------------------- E: the cable ends 5 cm short of the load
        crane(s, -6.0, "short", short=0.05)
        crane(s, 0.0, "short_undeclared", short=0.05, declare=False)
        # ---------------------------------------------------------------- C: correct
        MH = 2.5
        mast_m = Mesh().truss((0, 0, 0), (0, 0, MH), width=1.6, chord=0.07, lace=0.04)
        mast = s.add(mast_m, at=(6.0, 4, 0), color=STEEL, name="mast")
        ring = s.add(Mesh().cyl(1.0, 0.4, seg=20), at=(6.0, 4, mast_m.bounds()[1][2] + 0.002), color="#565656", name="ring")
        ring.rotate((0, 0, 90), t=0.5, dur=5.0, ease="linear")
        ring.rests_on(mast)
        # ---------------------------------------------------------------- H: hanging from nothing
        cab = s.cable((11.0, 4, 3.4), (11.0, 4, 1.5), r=0.008, color="#9a9a9a", name="cable_loose")
        s.add(Mesh().box((0.5, 0.5, 0.5)), at=(11.0, 4, 1.25), color=AMBER, mat="flat", name="load_loose").hangs_from(cab)
        beam = s.box((2.0, 0.2, 0.2), at=(14.0, 4, 3.0), color=DARK, name="beam")
        for xx in (13.1, 14.9):
            s.box((0.15, 0.15, 3.0), at=(xx, 4, 0), color=DARK, name="beam_post")
        s.add(Mesh().cyl(0.15, 0.25, seg=16), at=(14.0, 4, 2.45), color=AMBER, mat="flat", name="lamp").hangs_from(beam)
        canopy = Mesh()
        canopy._add([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0), (-1, -1, 0.4), (1, -1, 0.4), (1, 1, 0.4), (-1, 1, 0.4)],
                    [(4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])        # no bottom face
        canopy = s.add(canopy, at=(17.0, 4, 3.0), color=DARK, name="canopy")
        for xx in (16.05, 17.95):
            s.box((0.1, 0.1, 3.0), at=(xx, 4, 0), color=DARK, name="canopy_post")
        s.add(Mesh().cyl(0.15, 0.25, seg=16), at=(17.0, 4, 2.45), color=AMBER, mat="flat", name="lamp_open").hangs_from(canopy)
        # ---------------------------------------------------------------- D: correct; F, G: mistakes
        forklift(s, -9.0, "bare")
        forklift(s, -5.0, "pallet", gap=0.004, pallet=True)
        forklift(s, -1.0, "above", gap=0.06)
        forklift(s, 3.0, "sunk", gap=-0.04)
        # ---------------------------------------------------------------- I: correct; J: mistake
        s.fence([(20, 10), (32, 10), (32, -6)], h=2.0, name="fence")
        s.box((1.0, 1.6, 0.8), at=(24, 2), color="#5e5e5e", name="cart_in_fence").follow([(24, 2), (26, 4), (28, 2), (26, 0)],
                                                                                         t=0.5, dur=5.0)
        wall = Mesh().box((12, 1.0, 1.2), at=(42, 10, 0), bottom=True).box((1.0, 16, 1.2), at=(48, 2, 0), bottom=True)
        s.add(wall, color="#4a4a4a", name="wall_L")
        s.box((1.0, 1.6, 0.8), at=(42, 2), color="#5e5e5e", name="cart_in_wall").follow([(42, 2), (44, 4), (46, 2), (44, 0)],
                                                                                       t=0.5, dur=5.0)
        s.box((1.0, 1.6, 0.8), at=(40, 7), color="#5e5e5e", name="cart_into_wall").move((40, 13), t=1.0, dur=4.0)
        # ---------------------------------------------------------------- K: mistake (as in tests/safeguards.py, via a group)
        hull = Mesh()
        hull.box((0.9, 2.4, 0.03), at=(0, 0, 0.30)).box((0.03, 2.4, 0.35), at=(-0.45, 0, 0.47)).box((0.03, 2.4, 0.35), at=(0.45, 0, 0.47))
        hull.box((0.84, 0.25, 0.03), at=(0, -0.2, 0.62))
        boat = s.group("boat_group", at=(18.0, -4.0, 0))
        s.add(hull, parent=boat, color="#6a5f52", name="hull")
        rower = s.person(at=(18.0, -4.2, 0.18), color=GREEN, name="rower").sit(seat=0.46)
        rower.allow(boat)
        s.cam.set(pos=(14, -34, 16), look=(14, 1, 1.2), lens=24)
