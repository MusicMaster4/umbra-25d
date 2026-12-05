"""Shaped bodies: one example of every Mesh operator for real-object modelling (body, wing, hull, lathe curve= / arc=,
extrude round= / bevel=, slab, panel, paint_where, sweep, lattice, skin decals, projected decals) and of the outline
helpers (curve, fillet, arc_pts, mirror_pts, notch, rounded_rect), then composites built only from them: a small
business jet and a hatchback (glass, lamps and liveries are skin / projected decals), a 30 m lattice tower, three
wheels (car, rail, wire) and a row of skins carrying decals where they are hardest to place (a 6 m fuselage with a
drooped nose, a 0.3 m body, a hull, a lathe, a wing), then regression cases for tool faults found by testers
(:guitar - slab round= caps, thin strings, view framing, frame(over=) + orbit; :mast - thin lattice bars and ink;
:tips - skin decals to a tip): lint must stay at 0 flags.

    python -m umbra lint  tests/shapes.py
    python -m umbra sheet tests/shapes.py
    python -m umbra view  tests/shapes.py:jet          # any composite on its own (also :hatchback :tower :wheels :skins
                                                       # :guitar :mast :tips)
"""
from umbra import *

WHITE_PAINT = "#e9e9e4"
GLASS = "#1b232c"
DARK = "#2a2a2a"


# ---------------------------------------------------------------------------------------------------- the composites
def jet_mesh():
    """A small business jet (~16 m): fuselage body with a drooped nose, swept low wing, T-tail, two rear-mounted
    engines (lathe curve) on pylons (wings). Nose toward +Y, wheels-up, the fuselage axis at z = 0."""
    m = Mesh()
    m.body([dict(at=-8.3, w=0.14, h=0.30, z=0.62),             # tail cone, swept up
            dict(at=-6.6, w=0.80, h=1.00, z=0.30),
            dict(at=-4.2, w=1.62, h=1.78, z=0.06),
            dict(at=-1.5, w=1.86, h=1.96),
            dict(at=4.5, w=1.86, h=1.96),
            dict(at=6.1, w=1.62, h=1.66, z=-0.06),
            dict(at=7.3, w=1.04, h=1.02, z=-0.20)], nose=(1.05, -0.12), rings=62)
    # the cabin (-1.5 .. 4.5) gets 24 rings 0.25 m apart: a window = 2 rings, a pier = 1 (paint follows the faces)
    sk = m.skin()                                              # the fuselage skin: decals and attachment points
    sk.band(-7.6, 7.75, -0.34, -0.2, side=0, paint="#28507e")                                     # cheat line
    sk.band(-8.0, 7.9, None, -0.62, side=0, paint="#b8bcc2")                                      # grey belly
    sk.row(9, -1.1, 4.1, height=0.28, size=(0.27, 0.34), side=0, paint=GLASS)                     # cabin windows
    sk.line([(0.35, -0.42), (0.35, 0.56), (1.05, 0.56), (1.05, -0.42)], 0.025, side=-1, paint="#8d9399")  # door
    for a0, a1 in ((34, 86), (94, 146)):                                                         # windscreen panes
        sk.patch([(6.3, a0), (7.1, a0 + 6), (7.1, a1 - 6), (6.3, a1)], by="angle", paint=GLASS)
    sk.row(2, 5.55, 6.0, height=0.36, size=(0.32, 0.3), r=0.06, side=0, paint=GLASS)              # cockpit side
    m.wing((0.8, 1.8, -0.62), span=6.6, chord=2.7, tip_chord=1.05, sweep=24, dihedral=4, thickness=0.11,
           twist=-2, mirror=True)
    m.wing((0.0, -5.5, 0.78), span=2.55, chord=2.5, tip_chord=1.55, sweep=42, vertical=True, thickness=0.10)   # fin
    m.skin().band(1.55, 2.2, side=0, paint="#28507e")                                            # fin stripe
    m.wing((0.0, -7.55, 3.28), span=2.9, chord=1.45, tip_chord=0.7, sweep=30, thickness=0.09, camber=0,
           mirror=True)                                                                                  # T-tail
    m.wing((0.5, -3.0, 0.62), span=0.95, chord=1.7, tip_chord=1.4, sweep=20, thickness=0.16, camber=0,
           tip="flat", mirror=True)                                                                      # pylons
    nac = [(0, -0.35), (0.19, -0.02, "corner"), (0.30, 0.02, "corner"), (0.44, 0.45), (0.5, 1.45), (0.47, 2.55),
           (0.40, 2.98, "corner"), (0.31, 2.98, "corner"), (0.31, 2.86, "corner"), (0, 2.86)]
    for sx in (-1.6, 1.6):
        k = m.mark()
        m.lathe(nac, curve=True, seg=28, at=(sx, -5.55, 0.66), rot=(-90, 0, 0), paint="#b9bcc0")
        m.paint_where(lambda x, y, z: y > -2.75 and (x - sx) ** 2 + (z - 0.66) ** 2 < 0.33 ** 2, DARK, since=k)   # intake
    return m


def jet(s, at=(0, 0, 2.2), rot=0):
    """The jet as one node (for `view tests/shapes.py:jet`)."""
    return s.add(jet_mesh(), at=at, rot=rot, color=WHITE_PAINT, name="jet")


def car_mesh():
    """A hatchback (~4.2 m, VW Golf proportions): lower body = slab of the side profile with two wheel arches and a
    crowned top; greenhouse = body() on top of it with painted glass; four wheels = lathe curves with painted rims."""
    m = Mesh()
    side = curve([(-2.02, 0.20, "corner"), (-2.12, 0.42), (-2.10, 0.78), (-2.03, 0.99, "corner"), (-1.0, 1.0),
                  (0.62, 0.99, "corner"), (1.25, 0.92), (1.86, 0.80), (2.10, 0.68), (2.16, 0.45), (2.08, 0.22),
                  (1.98, 0.18, "corner")], closed=True)
    for axle in (1.27, -1.33):
        side = notch(side, (axle, 0.33), 0.375)
    m.slab(side, 1.78, bulge=0.11)
    k = m.mark()
    m.decal([rounded_rect(x, 0.63, 0.34, 0.13, 0.05) for x in (-0.6, 0.6)], view="+y", paint="#f6f1dc", emit=1)  # lamps
    m.decal([rounded_rect(x, 0.86, 0.3, 0.14, 0.03) for x in (-0.66, 0.66)], view="-y", paint="#c0201c", emit=1)
    m.decal(rounded_rect(0, 0.5, 0.7, 0.13, 0.02), view="+y", paint=DARK)                        # grille
    m.paint_where(lambda x, y, z: z < 0.30 and (y > 1.9 or y < -1.95), DARK)                             # bumpers
    tumble = dict(top=2.6, bottom="box")                       # round top that leans in: tumblehome
    m.body([dict(at=-1.98, w=1.34, h=0.30, z=1.03, **tumble),
            dict(at=-1.78, w=1.48, h=0.96, z=0.92, **tumble),
            dict(at=-1.2, w=1.54, h=1.10, z=0.90, **tumble),
            dict(at=-0.15, w=1.54, h=1.10, z=0.90, **tumble),
            dict(at=0.35, w=1.56, h=0.76, z=0.88, **tumble),
            dict(at=0.86, w=1.58, h=0.18, z=0.88, **tumble)], floor=0.9, rings=30, seg=32, tail=0.05)
    sk = m.skin()
    sk.patch([fillet([(-0.62, 1.0), (0.5, 1.0), (0.02, 1.33), (-0.62, 1.36)], 0.05),            # side glass
              fillet([(-1.6, 1.0), (-0.76, 1.0), (-0.76, 1.36), (-1.42, 1.34)], 0.05)], side=0, paint=GLASS)
    sk.band(0.14, 0.8, 1.0, None, side=0, paint=GLASS)                                             # windscreen
    sk.band(-1.97, -1.8, 1.02, None, side=0, paint=GLASS)                                         # rear window
    for x in (-0.76, 0.76):                                                                     # outer face out
        for y in (1.27, -1.33):
            m.wheel(0.318, 0.2, kind="car", at=(x, y, 0.318), rot=(0, 0, 180 if x < 0 else 0), paint="#1d1d1d",
                    hub_paint="#b8b8b8")
    return m


def hatchback(s, at=(0, 0), rot=0):
    """The hatchback as one node (for `view tests/shapes.py:hatchback`)."""
    return s.add(car_mesh(), at=at, rot=rot, color="#3a6a9a", name="hatchback")


# ---------------------------------------------------------------------------------------------------- the gallery
def gallery(s):
    """One labelled example of every new operator, in a row along X. Returns the nodes."""
    out = []

    def put(mesh, x, label, z=0.0, **kw):
        n = s.add(mesh, at=(x, 0, z), name=label.split()[0], **kw)
        top = mesh.bounds()[1][2] + z
        t0 = 0.0 if x < 0 else 2.0                                     # the left half is shown first, then the right
        s.label((x, 0, top + 0.15), label, offset=(-60, -70), size=24, t=t0 + 0.1, out=t0 + 1.9)
        out.append(n)
        return n
    # body: a torpedo-ish fuselage with a hard break at the cockpit, closed nose / tail domes
    f = Mesh().body([dict(at=-2.2, w=0.5, h=0.5, z=0.25), dict(at=-1.0, w=0.9, h=0.9), dict(at=0.8, w=0.9, h=0.9, sharp=True),
                     dict(at=1.6, w=0.62, h=0.55, z=-0.08)], nose=(0.5, -0.05), tail=0.25, axis="y")
    sk = f.skin()                                                  # skin queries: a mast exactly on the top, fins on
    f.cyl(0.03, 0.5, at=sk.point(0.2, angle=90, out=-0.01))        # the flanks (their roots sunk 1 cm into the skin)
    for sd in (1, -1):
        f.box((0.3, 0.12, 0.02), at=sk.point(-1.6, height=0.25, side=sd, out=0.13))
    sk.patch(arc_pts((0.6, 0.0), 0.12, 0, 360, 16)[:-1], side=0, paint="#c0392b")                 # roundels
    put(f, -15.0, "body + skin point / patch", z=0.6)
    # body with superellipse halves + floor: a bus / tram shell
    bus = Mesh().body([dict(at=-1.6, w=1.2, h=1.3, z=0.75, top="round", bottom="box"),
                       dict(at=1.3, w=1.2, h=1.3, z=0.75, top="round", bottom="box"),
                       dict(at=1.75, w=1.0, h=1.05, z=0.68, shape="round")], floor=0.2, nose=0.15, tail=0.1)
    sk = bus.skin()
    sk.row(5, -1.25, 0.75, height=1.05, size=(0.42, 0.36), r=0.06, side=0, paint=GLASS)               # windows
    sk.patch(fillet([(1.0, 0.25), (1.35, 0.25), (1.35, 1.2), (1.0, 1.2)], 0.04), side=1, paint=GLASS)   # door
    sk.line(fillet([(1.0, 0.25), (1.35, 0.25), (1.35, 1.2), (1.0, 1.2)], 0.04), 0.02, closed=True, paint="#ddd")
    sk.band(-1.75, 1.95, 0.32, 0.42, side=0, paint="#c9a227")                                        # stripe
    sk.band(1.4, 1.9, 0.9, None, side=0, paint=GLASS)                                                # windscreen
    put(bus, -12.0, "body floor= + row line band")
    # wing pair, swept, with dihedral and washout
    wg = Mesh().wing((0.15, 0.6, 0), span=1.6, chord=1.1, tip_chord=0.45, sweep=28, dihedral=6, twist=-3, mirror=True)
    wg.skin().patch(arc_pts((1.15, -0.2), 0.16, 0, 360, 16)[:-1], by="across", paint="#1d4f91")    # roundel, both wings
    put(wg, -8.8, "wing + skin patch", z=0.5)
    # hull with a painted boot-top, floated at z = 0.4 so the keel shows
    h = Mesh().hull(4.0, 1.2, 0.62, 0.35, stern="transom")
    sk = h.skin()
    sk.band(-2.0, 2.0, None, 0.0, side=0, paint="#7a2420")                                         # below the waterline
    sk.band(-2.0, 2.0, 0.0, 0.04, side=0, paint="#f2f2f2")                                         # boot-top line
    sk.patch(arc_pts((0.6, 0.0), 0.3, 0, 360, 20)[:-1], by="across", paint="#2f6b3a")             # deck patch
    put(h, -5.8, "hull + skin band", z=0.4)
    # lathe curve: a bottle, and lathe arc: a cut-away dome
    bottle = Mesh().lathe([(0, 0), (0.33, 0, "corner"), (0.35, 0.55), (0.16, 0.95), (0.12, 1.3), (0.13, 1.42, "corner"),
                           (0, 1.42)], curve=True, seg=32)
    bottle.skin().band(0.25, 0.6, -60, 240, by="angle", paint="#e8d9a8")                         # the label
    put(bottle, -3.6, "lathe curve= + band")
    dome = Mesh().lathe([(0.75, 0), (0.75, 0.3, "corner"), (0.55, 0.85), (0, 1.05)], curve=True, arc=240, start=-30)
    put(dome, -1.6, "lathe arc=")
    # extrude round= / bevel= with a hole
    tab = Mesh().extrude(fillet([(-0.6, -0.4), (0.6, -0.4), (0.6, 0.4), (-0.6, 0.4)], 0.15), 0.18, round=0.06)
    tab.extrude([(-0.5, -0.35), (0.5, -0.35), (0.5, 0.35), (-0.5, 0.35)], 0.12, bevel=0.03, at=(0, 0, 0.3),
                holes=[arc_pts((0, 0), 0.2, 0, 360, 24)[:-1]], rot=(70, 0, 0))
    put(tab, 0.6, "extrude round= bevel=")
    # slab: a guitar body from mirror_pts + curve, sound hole from arc_pts, stood up, crowned with bulge
    half = [(0, -0.5), (0.2, -0.47), (0.25, -0.25), (0.19, -0.03), (0.15, 0.1), (0.2, 0.3), (0.12, 0.45), (0, 0.47)]
    gtr = curve(mirror_pts(half, "x"), closed=True, n=60)
    put(Mesh().slab(gtr, 0.12, axis="y", bulge=0.025, holes=[arc_pts((0, 0.12), 0.07, 0, 360, 20)[:-1]], seg=3, rot=(0, 0, 0))
        .slab([(-.03, .47), (.03, .47), (.025, 1.15), (-.025, 1.15)], .04, axis="y", round=.008),
        2.6, "slab bulge= + curve mirror_pts", z=0.55)
    # slab: car side profile with notch wheel arches and rounded (not crowned) edges
    side = curve([(-1.0, 0.1, "corner"), (-1.05, 0.45), (-0.6, 0.62), (0.2, 0.75), (0.9, 0.45), (1.0, 0.1, "corner")], closed=True)
    side = notch(notch(side, (-0.62, 0.12), 0.2), (0.62, 0.12), 0.2)
    car = Mesh().slab(side, 0.8, round=0.08)
    for v in ("+x", "-x"):                                                                         # projected decals
        car.decal([fillet([(-0.55, 0.45), (-0.05, 0.45), (-0.05, 0.6), (-0.5, 0.58)], 0.03),
                   fillet([(0.05, 0.45), (0.6, 0.45), (0.1, 0.66), (0.05, 0.66)], 0.03)], view=v, paint=GLASS)
    car.decal(rounded_rect(0, 0.3, 0.5, 0.06), view="+y", paint="#f6f1dc", emit=1)
    put(car, 5.2, "slab round= notch + decal")
    # panel: a sail with billow and an awning
    sail = Mesh().panel([(0, 0.8, 0.3), (0, -1.0, 0.3), (0, 0.8, 2.4)], thickness=0.01, billow=0.14)
    sail.panel([(-0.5, 1.0, 0.2), (0.5, 1.0, 0.2), (0.5, 1.6, 0.05), (-0.5, 1.6, 0.05)], 0.01, billow=-0.08)
    put(sail, 7.8, "panel billow=")
    # sweep: a moulded handrail round a corner, a closed picture-frame moulding, a tapering horn
    rail = Mesh().sweep(fillet([(-0.04, -0.03), (0.04, -0.03), (0.04, 0.03), (-0.04, 0.03)], 0.02),
                        [(-0.8, -0.6, 0.9), (0.4, -0.6, 0.9), (0.4, 0.6, 1.2)])
    rail.sweep([(0, 0), (0.1, 0), (0.1, 0.03), (0.05, 0.05), (0.03, 0.1), (0, 0.1)],
               [(-0.6, 0, 0.1), (0.6, 0, 0.1), (0.6, 0, 0.7), (-0.6, 0, 0.7)], closed=True, up=(0, 1, 0))
    rail.sweep(arc_pts((0, 0), 0.05, 0, 360, 12)[:-1], curve([(-0.9, 0.5, 0.2), (-0.9, 0.5, 0.8), (-0.6, 0.5, 1.2)]),
               scale=lambda u: 1 + 2 * u ** 2)
    put(rail, 10.4, "sweep")
    # lattice: a bridge arch with spandrel bracing (two function chords), and a curved crane jib (3 point chords)
    arch = Mesh().lattice([lambda u: (3.2 * u - 1.6, 0, 0.1 + 1.2 * (1 - (2 * u - 1) ** 2)), lambda u: (3.2 * u - 1.6, 0, 1.4)],
                          bays=10, pattern="x", chord=0.035, lace=0.015, seg=4)
    jib = [curve([(-1.5, y, 2.0 + z), (0, y, 2.5 + z), (1.5, y, 2.2 + z)], n=8) for y, z in ((-0.12, 0), (0.12, 0), (0, 0.2))]
    arch.lattice(jib, bays=8, pattern="zigzag", chord=0.02, lace=0.01)
    put(arch, 13.8, "lattice (arch, curved jib)")
    return out


def tower_mesh():
    """A 30 m tapered, curved four-leg lattice tower (one lattice() call for the legs + a platform and an antenna)."""
    def leg(sx, sy):
        return [(sx * (0.6 + 4.4 * (1 - u) ** 2.2), sy * (0.6 + 4.4 * (1 - u) ** 2.2), 0.25 + 29.75 * u) for u in (i / 16 for i in range(17))]
    us = [0, .1, .19, .27, .345, .415, .48, .54, .6, .655, .71, .76, .81, .855, .9, .94, .97, 1]
    m = Mesh().lattice([leg(1, 1), leg(-1, 1), leg(-1, -1), leg(1, -1)], bays=us, pattern="x", chord=(0.22, 0.07),
                       lace=(0.07, 0.03), seg=4)
    m.box((1.6, 1.6, 0.12), at=(0, 0, 30.06))
    m.cyl(0.05, 3.0, at=(0, 0, 30.12), seg=8)
    return m


def tower(s, at=(0, 0), rot=0):
    """The lattice tower as one node (for `view tests/shapes.py:tower`)."""
    return s.add(tower_mesh(), at=at, rot=rot, color="#7a6a58", name="tower")


def wheels_mesh():
    """Three wheels side by side, axles along X: car (whitewall), steam locomotive driver (spokes, crank,
    counterweight), bicycle (wire)."""
    m = Mesh()
    m.wheel(0.32, 0.2, kind="car", whitewall=True, at=(0, -2.2, 0.32), paint="#1d1d1d")
    m.wheel(0.94, 0.14, kind="rail", spokes=18, crank=0.33, counterweight=True, at=(0, 0, 1.01))   # flange below
    m.box((0.07, 1.6, 0.07), at=(0.025, 0, 0.035), paint="#8a8d91")                              # the rail head
    m.wheel(0.34, 0.035, kind="wire", spokes=32, at=(0, 2.0, 0.34), paint="#222222")
    return m


def wheels(s, at=(0, 0), rot=0):
    """The three wheels as one node (for `view tests/shapes.py:wheels`)."""
    return s.add(wheels_mesh(), at=at, rot=rot, color="#4a4c50", name="wheels")


def skins_mesh():
    """Skin decals where they are hardest: a 6 m-diameter fuselage with a drooped nose (windscreen band over the
    top, 40 windows, door outlines, the radome painted to its tip), a 0.3 m body (sharply curved: windows, a band all
    the way round by angle), a hull, a lathe (a label over 300 degrees), a swept wing (roundel, tip band), and a
    floor-clipped greenhouse with angle bands. Side by side along X, every one standing on z = 0."""
    m = Mesh()
    m.body([dict(at=-30, w=0.6, h=0.8, z=4.6), dict(at=-22, w=4.6, h=4.8, z=3.6), dict(at=-14, w=6, h=6, z=3.0),
            dict(at=18, w=6, h=6, z=3.0), dict(at=24, w=5.2, h=5.0, z=2.7)], nose=(4.5, -0.9), tail=1.0, rings=60, seg=40)
    sk = m.skin()
    sk.band(23.5, 27.2, 4.4, None, side=0, paint=GLASS)                                          # windscreen
    sk.row(40, -12, 16, height=4.2, size=(0.35, 0.5), side=0, paint=GLASS)                       # 40 windows
    for y0 in (-13.0, 17.0):                                                                       # doors
        sk.line(fillet([(y0, 2.4), (y0 + 1.1, 2.4), (y0 + 1.1, 4.6), (y0, 4.6)], 0.15), 0.03, closed=True, side=0,
                paint="#555b63")
    sk.band(-26, 26, 2.0, 2.4, side=0, paint="#1d4f91")                                            # cheat line
    sk.band(26.6, 28.5, paint="#333333")                                                           # radome to the tip
    small = Mesh().body([(-0.15, 0.04, 0.04, 0.15), (-0.08, 0.3, 0.3, 0.15), (0.08, 0.3, 0.3, 0.15), (0.15, 0.1, 0.1, 0.15)],
                        nose=(0.05, -0.02), tail=0.03, seg=24)
    sk = small.skin()
    sk.row(5, -0.07, 0.07, height=0.18, size=(0.025, 0.03), side=0, paint=GLASS)
    sk.band(0.1, 0.19, 0.15, None, side=0, paint=GLASS)
    sk.band(-0.1, -0.05, by="angle", paint="#2f6b3a")                                               # all the way round
    m.add(small, at=(-6, 0, 0))
    hull = Mesh().hull(8, 2.6, 1.3, 0.6, stern="round")
    sk = hull.skin()
    sk.band(-4, 4, None, 0.0, side=0, paint="#7a2420")
    sk.band(-4, 4, 0.0, 0.06, side=0, paint="#f2f2f2")
    sk.row(6, -2.5, 2.5, height=0.45, size=(0.25, 0.25), r=0.12, side=0, paint=GLASS)
    m.add(hull, at=(-10, 0, 0.6))
    bottle = Mesh().lathe([(0, 0), (0.33, 0, "corner"), (0.35, 0.55), (0.16, 0.95), (0.12, 1.3), (0.13, 1.42, "corner"),
                           (0, 1.42)], curve=True, seg=32)
    sk = bottle.skin()
    sk.band(0.25, 0.6, -60, 240, by="angle", paint="#e8d9a8")
    sk.band(1.0, 1.2, by="angle", paint="#c0392b")
    m.add(bottle, at=(-14, 0, 0))
    wg = Mesh().wing((0.3, 1.0, 1.0), span=4, chord=1.8, tip_chord=0.7, sweep=20, dihedral=5, mirror=True)
    sk = wg.skin()
    sk.patch(arc_pts((2.6, -0.3), 0.3, 0, 360, 20)[:-1], by="across", paint="#1d4f91")
    sk.band(3.5, 4.2, paint="#c0392b")
    m.add(wg, at=(-20, 0, 0))
    gh = Mesh().body([dict(at=-1.98, w=1.34, h=0.30, z=1.03, top=2.6, bottom="box"),
                      dict(at=-1.2, w=1.54, h=1.10, z=0.90, top=2.6, bottom="box"),
                      dict(at=0.35, w=1.56, h=0.76, z=0.88, top=2.6, bottom="box"),
                      dict(at=0.86, w=1.58, h=0.18, z=0.88, top=2.6, bottom="box")], floor=0.9, rings=24, seg=32)
    sk = gh.skin()
    sk.band(-1.6, -0.25, 20, 160, by="angle", paint=GLASS)                                         # floor-clipped
    sk.band(0.2, 0.7, 30, 150, by="angle", paint=GLASS)
    gh.box((1.6, 3.0, 0.9), at=(0, -0.5, 0.45))
    m.add(gh, at=(-26, 0, 0))
    return m


def skins(s, at=(0, 0), rot=0):
    """The decal test skins as one node (for `view tests/shapes.py:skins`)."""
    return s.add(skins_mesh(), at=at, rot=rot, color="#e2e0da", name="skins")


# ------------------------------------------------------------------------------- regression cases (tool faults)
def guitar_mesh():
    """[fix 2, 4, 1] A 1 m electric guitar lying flat: the body is slab(axis="z", round=) from a 60-point concave
    outline (two cutaway horns; a round= that the horn tips cannot take whole - its flat top must show no ink lines
    or shading breaks), a crowned bulge= pickguard, a neck, and six strings 0.5-1 mm thick (thin tubes: readable
    in the studio view, not swallowed by their outline). `view` must frame it without the scale figure."""
    body = [(0.0, -0.245), (0.09, -0.235), (0.155, -0.2), (0.175, -0.13), (0.16, -0.06), (0.13, 0.0), (0.14, 0.06),
            (0.16, 0.13), (0.15, 0.2), (0.12, 0.23), (0.095, 0.2), (0.075, 0.13), (0.045, 0.1), (0.0, 0.1),
            (-0.045, 0.1), (-0.065, 0.13), (-0.08, 0.17), (-0.1, 0.18), (-0.125, 0.15), (-0.13, 0.09), (-0.12, 0.03),
            (-0.15, -0.04), (-0.175, -0.12), (-0.16, -0.2), (-0.1, -0.236)]
    out = curve(body, closed=True, n=60)
    m = Mesh()
    m.slab(out, 0.045, axis="z", round=0.025, at=(0, 0, 0.0225))
    guard = curve([(-0.1, -0.12), (0.02, -0.16), (0.1, -0.08), (0.06, 0.07), (-0.03, 0.08), (-0.1, 0.02)], closed=True, n=40)
    m.slab(guard, 0.006, axis="z", bulge=0.002, at=(0, 0, 0.0475), paint="#f2efe6")
    m.slab([(-0.028, 0.08), (0.028, 0.08), (0.024, 0.72), (-0.024, 0.72)], 0.022, axis="z", round=0.006, at=(0, 0, 0.034),
           paint="#c89b5a")
    m.slab(rounded_rect(0, 0.79, 0.085, 0.18, 0.03), 0.014, axis="z", round=0.004, at=(0, 0, 0.034), paint="#c89b5a")
    for k in range(6):                                                             # strings, bridge to nut
        x0, x1 = -0.026 + 0.0104 * k, -0.018 + 0.0072 * k
        m.tube([(x0, -0.17, 0.052), (x1, 0.715, 0.047)], r=0.0005 + 0.0001 * k, seg=6, paint="#d8d8d8")
    return m


def guitar(s, at=(0, 0), rot=0):
    """The flat-lying guitar as one node (for `view tests/shapes.py:guitar`)."""
    return s.add(guitar_mesh(), at=at, rot=rot, color="#b3271e", name="guitar")


def mast_mesh():
    """[fix 1] A 120 m guyed-style radio mast: a lattice of flat=True strips (chords) with tube-like round lacing
    above, a tube antenna on top - bars a few pixels wide in the studio sheet: they must read as clay bars, not as
    one black mass of outline (lattice bars keep their outline thinner than themselves)."""
    def leg(sx, sy, h0, h1, w0, w1):
        return [(sx * (w0 + (w1 - w0) * u), sy * (w0 + (w1 - w0) * u), h0 + (h1 - h0) * u) for u in (0, 0.5, 1)]
    m = Mesh()
    m.lattice([leg(1, 1, 0, 70, 6, 2.2), leg(-1, 1, 0, 70, 6, 2.2), leg(-1, -1, 0, 70, 6, 2.2), leg(1, -1, 0, 70, 6, 2.2)],
              bays=16, chord=0.35, lace=0.12, flat=True)
    m.lattice([leg(1, 1, 70, 112, 2.2, 1.2), leg(-1, 1, 70, 112, 2.2, 1.2), leg(-1, -1, 70, 112, 2.2, 1.2),
               leg(1, -1, 70, 112, 2.2, 1.2)], bays=14, pattern="zigzag", chord=0.16, lace=0.06, seg=6)
    m.tube([(0, 0, 112), (0, 0, 120)], r=0.18, r_end=0.06)
    return m


def mast(s, at=(0, 0), rot=0):
    """The lattice mast as one node (for `view tests/shapes.py:mast`, also `--look paper` / `--look blueprint`)."""
    return s.add(mast_mesh(), at=at, rot=rot, color="#8a8f96", name="mast")


def tips_mesh():
    """[fix 3, 6] Skin decals right up to the tips: a drooped, rounded nose with a windscreen band by angle that runs
    into the nose dome, a black nose cap all the way round to the tip (no seam, no bare speck at the tip), a
    patch on the tail dome, a low height patch to the tip; a lathe dome with a painted cap to its pole. Edges must
    be smooth curves (no staircase), the faces under them never poke through (coarse rings= : bent faces)."""
    m = Mesh()
    m.body([dict(at=-3, w=1.6, h=1.7, z=1.2), dict(at=0, w=1.8, h=1.9, z=1.2), dict(at=2.0, w=1.6, h=1.6, z=1.1)],
           nose=(1.4, -0.35), tail=0.6, rings=18, seg=28)
    sk = m.skin()
    sk.band(1.6, 3.2, 25, 155, by="angle", paint="#1b232c")                                     # windscreen
    sk.band(3.25, 3.4, by="angle", paint="#111111")                                              # cap to the tip
    sk.patch([(2.6, 0.55), (3.4, 0.55), (3.4, 0.8), (2.6, 0.8)], side=0, paint="#c0392b")      # low, to the tip
    sk.patch([(-3.2, 200), (-3.6, 220), (-3.6, 320), (-3.2, 340)], by="angle", paint="#1d4f91")  # tail dome
    dome = Mesh().lathe([(0, 0), (0.6, 0, "corner"), (0.6, 0.5), (0.45, 0.95), (0, 1.15)], curve=True, seg=24)
    sk = dome.skin()
    sk.band(0.95, 1.15, by="angle", paint="#c0392b")                                             # cap to the pole
    sk.patch([(0.55, 20), (0.9, 40), (0.9, 100), (0.55, 120)], by="angle", paint="#1d4f91")
    m.add(dome, at=(3.0, -4.5, 0))
    return m


def tips(s, at=(0, 0), rot=0):
    """The decal-to-the-tip cases as one node (for `view tests/shapes.py:tips`)."""
    return s.add(tips_mesh(), at=at, rot=rot, color="#e2e0da", name="tips")


class Shapes(Scene):
    duration = 28
    look = CLAY.but(fade=(400, 700), dof=None, miniature=0.0, vignette=0.15)

    def build(s):
        items = gallery(s)
        left = [n for n in items if n.world(0)[0] < 0]
        right = [n for n in items if n.world(0)[0] >= 0]
        s.cam.frame(left, az=-14, el=18, lens=40, margin=1.05)
        s.cam.frame(right, az=-14, el=18, lens=40, margin=1.05, t=2)
        for n in items:
            n.hide(4)
        J = (0, -60, 2.4)
        j = jet(s, at=J)
        j.hide(0).show(4).hide(8)
        s.cam.frame([j], az=-38, el=22, lens=40, t=4, margin=1.05)
        s.cam.orbit(70, t=4, dur=4)
        c = hatchback(s, at=(0, -120))
        c.hide(0).show(8).hide(12)
        s.cam.frame([c], az=-32, el=14, lens=40, t=8, margin=1.1)
        s.cam.orbit(-90, t=8, dur=4)
        tw = tower(s, at=(0, -200))
        tw.hide(0).show(12).hide(16)
        s.cam.frame([tw], az=-30, el=12, lens=40, t=12, margin=1.1)
        s.cam.orbit(45, t=12, dur=4)
        wh = wheels(s, at=(0, -260))
        wh.hide(0).show(16).hide(20)
        s.cam.frame([wh], az=60, el=14, lens=40, t=16, margin=1.15)
        s.cam.orbit(-40, t=16, dur=4)
        sk = skins(s, at=(0, -340))
        sk.hide(0).show(20).hide(24)
        s.cam.frame([sk], az=-30, el=18, lens=40, t=20, margin=1.05)
        s.cam.orbit(40, t=20, dur=4)
        # [fix 5] frame(over=) + orbit: one object turned round 60 degrees fills ~3/4 of the frame all the way
        g = guitar(s, at=(0, -400))
        g.hide(0).show(24)
        s.cam.frame([g], az=-30, el=30, lens=40, t=24, over=(24, 28))
        s.cam.orbit(60, t=24, dur=4)
