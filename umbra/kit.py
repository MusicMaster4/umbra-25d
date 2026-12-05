"""Ready-made props. Every function returns a Node (or a group Node with named `.parts`), sits on z=0 at
`at`, faces +Y, and accepts rot (yaw degrees), color, mat, name. Metres everywhere.

    s.table(at=(0, 0)); s.chair(at=(0, -0.7)); s.chair(at=(0, 0.7), rot=180)
    heli = s.helicopter(at=(0, 0, 30)); heli.follow([...], t=0, dur=8, bank=1)
"""
import math
import numpy as np
from .geom import Mesh
from .shape import curve, notch, fillet, rounded_rect, arc_pts
from .xform import norm, v3 as _v3
from .track import noise1
from . import _check

# the kind= / walls= options of the props (`python -m umbra api kind`)
# car kinds: (length, width, H) - the roof anchor is at 0.3 + H + 0.5
CAR_KINDS = dict(sedan=(4.4, 1.8, 0.62), van=(5.0, 1.95, 1.25), truck=(6.6, 2.3, 1.2), police=(4.5, 1.8, 0.62), taxi=(4.4, 1.8, 0.62),
                 hatch=(4.3, 1.8, 0.65), suv=(4.6, 1.86, 0.89), pickup=(5.3, 1.86, 1.0))
LAMP_KINDS = ("pendant", "floor", "desk", "street", "gas")
BOAT_KINDS = ("fishing", "ship", "sail")
TREE_KINDS = ("round", "pine", "palm", "bare")
ROOM_SIDES = ("n", "e", "s", "w")
CABIN_WALLS = {"left": (-1,), "right": (1,), "both": (-1, 1), "": ()}


def v3(p, z=0.0):
    """xform.v3 with the point checked (props are made once, while the scene is built)."""
    return _v3(_check.point(p), z)


def _slab(pts, n, th):
    """Thin solid from a 3D outline (convex) extruded +-th/2 along n."""
    pts = [v3(p) for p in pts]
    n = norm(v3(n)) * th / 2
    return Mesh().loft([[p - n for p in pts], [p + n for p in pts]])


def _wall(m, a, b, h, th, openings=(), z0=0.0, **kw):
    """Wall from a to b with rectangular holes: openings = [(centre_dist, width, bottom, top), ...]."""
    a, b = v3(a), v3(b)
    L = float(np.linalg.norm(b - a))
    d = (b - a) / L
    yaw = math.degrees(math.atan2(d[1], d[0]))

    def seg(s0, s1, zb, zt):
        if s1 - s0 < 1e-4 or zt - zb < 1e-4:
            return
        c = a + d * (s0 + s1) / 2
        m.box((s1 - s0, th, zt - zb), at=(c[0], c[1], z0 + (zb + zt) / 2), rot=(0, 0, yaw), **kw)
    cur = 0.0
    for c, w, zb, zt in sorted(openings):
        s0, s1 = max(c - w / 2, 0), min(c + w / 2, L)
        seg(cur, s0, 0, h)
        seg(s0, s1, 0, zb)
        seg(s0, s1, zt, h)
        cur = s1
    seg(cur, L, 0, h)
    return m


# ====================================================================== vehicle meshes
# Pure Mesh builders (no Blender): one per vehicle kind, cached by their arguments - a street of identical cars
# builds the geometry once, and KitMixin._shared() lets them share one Blender mesh as well.
GLASS = "#1b232c"            # windows, windscreens
TYRE = "#1d1d1d"
TRIM = "#2c2c2c"             # grilles, bumpers, rubbing strakes
HUB = "#a9acb0"
LAMP = "#f6f1dc"
TAIL = "#ff2a1a"
LIT = "#ffe6a8"              # lit passenger windows
_MESHES = {}


_SRC = []


def _src_hash():
    """Hash of the code that shapes the vehicles (this file and the modelling operators): the disk cache key."""
    if not _SRC:
        import hashlib, os
        h = hashlib.sha1()
        here = os.path.dirname(os.path.abspath(__file__))
        for f in ("kit.py", "geom.py", "shape.py", "xform.py"):
            try:
                with open(os.path.join(here, f), "rb") as fh:
                    h.update(fh.read())
            except OSError:
                h.update(f.encode())
        _SRC.append(h.hexdigest()[:16])
    return _SRC[0]


def _cached(key, make):
    """make() once per process, and once per machine: every render worker builds the same vehicles, and their decals
    are slow Python, so the finished Mesh (without its skins) is kept on disk, keyed by the key and the code's hash."""
    m = _MESHES.get(key)
    if m is not None:
        return m
    import hashlib, os, pickle, tempfile
    path = os.path.join(tempfile.gettempdir(), "umbra_cache",
                        "kit_" + hashlib.sha1((repr(key) + _src_hash()).encode()).hexdigest()[:24] + ".pkl")
    try:
        with open(path, "rb") as fh:
            m = pickle.load(fh)
    except Exception:
        m = None
    if m is None:
        from . import geom as _geom
        _geom._QUIET.append(1)
        try:
            m = make()
        finally:
            _geom._QUIET.pop()
        try:
            def strip(x):
                if isinstance(x, Mesh):
                    y = Mesh.__new__(Mesh)
                    y.__dict__.update({k: v for k, v in x.__dict__.items() if k != "_skins"})
                    y._skins = []
                    return y
                return tuple(strip(v) for v in x) if isinstance(x, tuple) else x
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".%d.tmp" % os.getpid()
            with open(tmp, "wb") as fh:
                pickle.dump(strip(m), fh, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, path)
        except Exception:
            pass
    _MESHES[key] = m
    return m


def _lathe_pts(prof):
    """A straight-segment lathe profile with true axis points (the corner tag routes it through lathe's new path)."""
    return [(p[0], p[1], "corner") for p in prof]


def _car_wheel(m, r, w, x, y, rim=0.62, seg=14, outer=None):
    """A light road wheel (~420 triangles): tyre with a true sidewall + a dished rim and hubcap, axle along X,
    centred at (x, y, r) so it stands on z = 0; the rim faces outward (+X on the right side, -X on the left)."""
    sub = Mesh()
    rr = r * rim
    H = r - rr
    side = [(rr, 0.40), (rr + 0.5 * H, 0.50), (rr + 0.88 * H, 0.45), (r, 0.33)]
    sub._revolve([(a, -b * w) for a, b in side] + [(a, b * w) for a, b in reversed(side)], seg, paint=TYRE)
    hc = r * 0.22
    sub.lathe(_lathe_pts([(0, -0.25 * w), (rr * 0.99, -0.25 * w), (rr * 0.99, 0.42 * w), (rr * 0.84, 0.28 * w),
                          (hc, 0.22 * w), (hc * 0.7, 0.34 * w), (0, 0.36 * w)]), seg=seg, paint=HUB)
    sgn = (1 if x >= 0 else -1) if outer is None else outer
    m.add(sub, at=(x, y, r), rot=(0, 90 * sgn, 0))
    return m


def _rail_wheel(m, r, w, x, y, seg=10):
    """A light railway wheel (~200 triangles): coned tread, flange on the inner (track) side, disc web and boss."""
    sub = Mesh()
    fl, ti = r * 0.03, r * 0.84
    sub._revolve([(ti, -0.5 * w), (r * 0.99, -0.5 * w), (r, 0.1 * w), (r + fl, 0.3 * w), (r + fl * 0.7, 0.5 * w), (ti, 0.5 * w)],
                 seg, paint=TRIM)                                               # flange toward +z = inboard
    sub.lathe(_lathe_pts([(0, -0.3 * w), (ti * 1.01, -0.3 * w), (ti * 1.01, 0.3 * w), (r * 0.2, 0.3 * w), (r * 0.2, 0.6 * w),
                          (0, 0.6 * w)]), seg=seg, paint=TRIM)
    m.add(sub, at=(x, y, r), rot=(0, -90 if x >= 0 else 90, 0))
    return m


# ---------------------------------------------------------------------------------------------- cars
def _threebox(m, sy=1.0):
    """Saloon body (sedan / police / taxi) - proportions of a compact saloon (Corolla / Civic / Jetta class: 4.4-4.6 m
    long, 1.78-1.80 m wide, 1.42-1.45 m tall, 2.6-2.7 m wheelbase, 205/55 R16 tyres = 0.316 m rolling radius).
    sy stretches the length (police: 4.5 m)."""
    R, AF, AR = 0.316, 1.32 * sy, -1.30 * sy
    side = curve([(-2.06 * sy, 0.22, "corner"), (-2.18 * sy, 0.3), (-2.22 * sy, 0.5), (-2.2 * sy, 0.78), (-2.14 * sy, 0.93),
                  (-2.02 * sy, 0.99), (-1.6 * sy, 1.01), (-1.3 * sy, 1.0), (1.1 * sy, 0.975), (1.6 * sy, 0.93), (1.95 * sy, 0.86),
                  (2.16 * sy, 0.76), (2.23 * sy, 0.6), (2.22 * sy, 0.42), (2.14 * sy, 0.27), (2.0 * sy, 0.21, "corner")], closed=True, n=44)
    for ax in (AF, AR):
        side = notch(side, (ax, 0.33), 0.38, n=12)
    m.slab(side, 1.8, bulge=0.09, seg=3)
    m.decal([rounded_rect(x, 0.69, 0.38, 0.12, 0.05) for x in (-0.6, 0.6)], view="+y", paint=LAMP, emit=1)        # headlamps
    m.decal([rounded_rect(0, 0.6, 0.62, 0.11, 0.03), rounded_rect(0, 0.36, 0.95, 0.12, 0.04)], view="+y", paint=TRIM)  # grilles
    m.decal([rounded_rect(x, 0.84, 0.36, 0.12, 0.03) for x in (-0.62, 0.62)], view="-y", paint=TAIL, emit=1)       # tail lamps
    m.decal(rounded_rect(0, 0.5, 0.46, 0.13, 0.02), view="-y", paint=TRIM)                                     # plate recess
    for v in ("+x", "-x"):                                                                                     # door shut lines
        m.decal([[(y0 - 0.006, 0.33), (y0 + 0.006, 0.33), (y0 + 0.006, 0.97), (y0 - 0.006, 0.97)] for y0 in (0.98 * sy, -0.02 * sy, -0.88 * sy)],
                view=v, paint=TRIM)
    _greenhouse(m, [(-1.38, 1.30, 0.04), (-1.12, 1.40, 0.56), (-0.84, 1.48, 0.86), (-0.4, 1.52, 0.93), (0.2, 1.54, 0.93),
                    (0.56, 1.55, 0.80), (0.86, 1.57, 0.50), (1.16, 1.58, 0.04)], 0.96, 0.9, sy,
                front=(0.58, 1.13), rear=(-1.34, -0.86), split=0.0, z_lo=1.04, z_top=1.35)
    for sx in (-1, 1):
        _mirror(m, sx, 0.74, 0.93 * sy, 1.04)
        for ax in (AF, AR):
            _car_wheel(m, R, 0.205, sx * 0.772, ax)
    _wells(m, (AF, AR), 0.33, 0.38, 2 * (0.772 - 0.11), 0.3)
    return m


def _greenhouse(m, secs, zc, floor, sy, front, rear, split, z_lo, z_top, top=2.6, pillar=0.15, gap=0.05, b_pillar=0.12,
                tailgate=None):
    """The cabin over a car's slab body: a tumblehome `body` through secs = [(at, w, h)] (at in metres of the 4.4 m
    saloon, stretched by sy), centred at zc and clipped flat at `floor`, then its glass as skin decals that never
    overlap: the windscreen and the rear window (station ranges front / rear, painted over the top between pillars
    `pillar` m wide), and the side glass from z_lo to z_top, two panes split by a B-pillar at station `split`, their
    outer edges following the windscreen's / rear window's edges `gap` m away (the A- and C-pillars). tailgate = an
    (x, z) outline projected from behind instead of the rear band (a near-upright hatch glass)."""
    k = m.mark()
    m.body([dict(at=a * sy, w=w, h=h, z=zc, top=top, bottom="box") for a, w, h in secs], floor=floor, rings=22, seg=24)
    sk = m.skin()

    def edge(a):                                       # the angle where the skin is `pillar` in from its side
        x_to = sk.width(a) / 2 - pillar
        lo, hi = 0.0, 90.0
        for _ in range(18):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if sk.point(a, angle=mid)[0] > x_to else (lo, mid)
        return lo
    panes = []
    for ab, sgn in ((front, 1), (rear, -1)):
        a0, a1 = ab[0] * sy, ab[1] * sy
        if sgn < 0 and tailgate:
            m.decal(tailgate, view="-y", paint=GLASS, since=k)
        else:
            sk.band(a0, a1, edge, lambda a: 180.0 - edge(a), by="angle", paint=GLASS, steps=12)
        line = sorted((sk.point(a, angle=edge(a))[2], a - sgn * gap) for a in np.linspace(a0, a1, 14))   # (height, station)
        zs, as_ = [p[0] for p in line], [p[1] for p in line]
        at = lambda z: float(np.interp(z, zs, as_))                                                     # noqa: E731
        inner = split * sy + sgn * b_pillar / 2
        pillar_pts = [(at(z_lo), z_lo)] + [(a, z) for z, a in line if z_lo < z < z_top] + [(at(z_top), z_top)]
        pane = [(inner, z_lo)] + pillar_pts + [(inner, z_top)]
        panes.append(fillet(pane if sgn > 0 else pane[::-1], 0.02))
    sk.patch(panes, side=0, paint=GLASS)
    return sk


def _mirror(m, sx, x, y, z, s=1.0):
    """A door mirror: a small rounded housing on a short arm out of the door's top front corner (sx = side)."""
    m.box((0.08 * s, 0.04 * s, 0.03 * s), at=(sx * (x + 0.04 * s), y, z), paint=TRIM)
    m.sphere(0.065 * s, at=(sx * (x + 0.1 * s), y - 0.01 * s, z + 0.03 * s), scale=(1.0, 0.45, 0.7), seg=6)


def _wells(m, axles, zc, r, w, z0):
    """Dark wheel wells: a D-shaped block filling each arch (axle stations, arch centre height, radius) down to z0
    (just above the sill) between the tyres' inner faces (width w), so the arch reads as a deep housing and the side
    silhouette is one piece."""
    a = math.degrees(math.asin(max(-1.0, min(1.0, (z0 - zc) / r))))
    for ax in axles:
        m.prism([(ax + p[0], p[1]) for p in arc_pts((0, zc), r, a, 180 - a, 10)], w, axis="x", paint=TYRE)


def _twobox(m, sx=1.0, sy=1.0, sz=1.0):
    """Hatchback (VW Golf class: 4.26 m long, 1.80 m wide, 1.45 m tall, 2.64 m wheelbase, 0.318 m wheels); scaled up
    it is a compact SUV (RAV4 / Tiguan class: 4.6 x 1.86 x 1.69 m, 2.69 m wheelbase, 0.36-0.37 m wheels)."""
    R, AF, AR = 0.318 * sz, 1.27 * sy, -1.33 * sy
    side = curve([(-2.02 * sy, 0.21 * sz, "corner"), (-2.12 * sy, 0.3 * sz), (-2.15 * sy, 0.5 * sz), (-2.13 * sy, 0.8 * sz),
                  (-2.08 * sy, 0.95 * sz), (-1.98 * sy, 1.0 * sz), (-1.0 * sy, 1.0 * sz), (0.62 * sy, 0.99 * sz), (0.95 * sy, 0.965 * sz),
                  (1.4 * sy, 0.9 * sz), (1.86 * sy, 0.8 * sz), (2.08 * sy, 0.7 * sz), (2.16 * sy, 0.5 * sz), (2.12 * sy, 0.3 * sz),
                  (1.98 * sy, 0.2 * sz, "corner")], closed=True, n=44)
    for ax in (AF, AR):
        side = notch(side, (ax, 0.34 * sz), 0.39 * sz, n=12)
    m.slab(side, 1.8 * sx, bulge=0.09, seg=3)
    m.decal([rounded_rect(x * sx, 0.66 * sz, 0.36, 0.13, 0.05) for x in (-0.6, 0.6)], view="+y", paint=LAMP, emit=1)
    m.decal([rounded_rect(0, 0.54 * sz, 0.66, 0.12, 0.03), rounded_rect(0, 0.33 * sz, 0.9, 0.11, 0.04)], view="+y", paint=TRIM)
    m.decal([rounded_rect(x * sx, 0.86 * sz, 0.3, 0.15, 0.03) for x in (-0.66, 0.66)], view="-y", paint=TAIL, emit=1)
    m.decal(rounded_rect(0, 0.52 * sz, 0.46, 0.13, 0.02), view="-y", paint=TRIM)
    for v in ("+x", "-x"):
        m.decal([[(y0 - 0.006, 0.36 * sz), (y0 + 0.006, 0.36 * sz), (y0 + 0.006, 0.99 * sz), (y0 - 0.006, 0.99 * sz)]
                 for y0 in (0.62 * sy, -0.7 * sy)], view=v, paint=TRIM)
    if sz > 1.05:                                                       # SUV: dark sills and bumper skirts
        for v in ("+x", "-x"):
            m.decal([[(AR + 0.42 * sz, 0.2 * sz), (AF - 0.42 * sz, 0.2 * sz), (AF - 0.42 * sz, 0.32 * sz), (AR + 0.42 * sz, 0.32 * sz)]],
                    view=v, paint=TRIM)
        for v in ("+y", "-y"):
            m.decal([[(-0.8 * sx, 0.21 * sz), (0.8 * sx, 0.21 * sz), (0.8 * sx, 0.3 * sz), (-0.8 * sx, 0.3 * sz)]], view=v, paint=TRIM)
    zb = 0.9 * sz
    H = 1.10 * sz - 0.2 * (sz - 1)                                      # cabin height above the belt (an SUV's is not 1.17x)
    zg = 1.0 * sz
    _greenhouse(m, [(-2.04, 1.30 * sx, 0.2), (-1.96, 1.42 * sx, 0.62 * H), (-1.8, 1.48 * sx, 0.9 * H), (-1.2, 1.54 * sx, H),
                    (-0.15, 1.54 * sx, H), (0.3, 1.55 * sx, 0.9 * H), (0.62, 1.57 * sx, 0.5 * H), (0.92, 1.58 * sx, 0.04)], zb, zb, sy,
                front=(0.3, 0.9), rear=(-2.02, -1.8), split=-0.69, z_lo=zg + 0.04, z_top=zb + H / 2 - 0.08,
                tailgate=fillet([(-0.52 * sx, zg + 0.06), (0.52 * sx, zg + 0.06), (0.47 * sx, zb + 0.43 * H), (-0.47 * sx, zb + 0.43 * H)], 0.04))
    for s in (-1, 1):
        _mirror(m, s, 0.74 * sx, 0.7 * sy, zg + 0.04)
        for ax in (AF, AR):
            _car_wheel(m, R, 0.205 * sx + 0.02 * (sz - 1), s * 0.772 * sx, ax)
    _wells(m, (AF, AR), 0.34 * sz, 0.39 * sz, 2 * (0.772 * sx - 0.11 * sx - 0.01 * (sz - 1)), 0.3 * sz)
    if sz > 1.05:                                                       # roof rails, on the tumblehome roof at x = +-0.5
        hh = (1.10 * sz - 0.2 * (sz - 1)) / 2
        zr = zb + hh * (1 - (0.5 / 0.77) ** 2.6) ** (1 / 2.6)
        for s in (-1, 1):
            m.pipe([(s * 0.5 * sx, -1.45 * sy, zr - 0.06), (s * 0.5 * sx, -1.35 * sy, zr + 0.05), (s * 0.5 * sx, -0.15 * sy, zr + 0.05),
                    (s * 0.5 * sx, -0.05 * sy, zr - 0.03)], r=0.018, seg=6, paint=TRIM)
    return m


def _pickup(m):
    """Double-cab pickup (Hilux / Ranger class: 5.3 m long, 1.86 m wide, 1.80 m tall, 3.09 m wheelbase, 0.38 m wheels),
    load bed under a flat tonneau cover."""
    R, AF, AR = 0.38, 1.62, -1.47
    side = curve([(-2.58, 0.48, "corner"), (-2.66, 0.62), (-2.66, 1.14, "corner"), (-0.55, 1.15, "corner"), (1.15, 1.13, "corner"),
                  (2.2, 1.04), (2.6, 0.96), (2.66, 0.7), (2.58, 0.42), (2.4, 0.36, "corner")], closed=True, n=40)
    for ax in (AF, AR):
        side = notch(side, (ax, 0.42), 0.46, n=12)
    m.slab(side, 1.86, bulge=0.08, seg=3)
    m.decal([[(-0.82, -2.6), (0.82, -2.6), (0.82, -0.6), (-0.82, -0.6)]], view="+z", paint=TRIM)                 # tonneau
    m.decal([rounded_rect(x, 0.86, 0.36, 0.14, 0.04) for x in (-0.66, 0.66)], view="+y", paint=LAMP, emit=1)
    m.decal(rounded_rect(0, 0.74, 0.9, 0.3, 0.05), view="+y", paint=TRIM)
    m.decal([rounded_rect(x, 0.95, 0.14, 0.32, 0.03) for x in (-0.84, 0.84)], view="-y", paint=TAIL, emit=1)
    m.paint_where(lambda x, y, z: z < 0.62 and (y > 2.3 or y < -2.45), TRIM)                                    # bumpers
    for v in ("+x", "-x"):
        m.decal([[(y0 - 0.006, 0.5), (y0 + 0.006, 0.5), (y0 + 0.006, 1.13), (y0 - 0.006, 1.13)] for y0 in (1.1, 0.25, -0.6)], view=v,
                paint=TRIM)
    _greenhouse(m, [(-0.62, 1.5, 0.08), (-0.56, 1.56, 1.2), (-0.45, 1.57, 1.36), (0.45, 1.58, 1.36), (0.78, 1.6, 1.1),
                    (1.05, 1.61, 0.62), (1.32, 1.62, 0.08)], 1.12, 1.05, 1.0, front=(0.5, 1.3), rear=(-0.62, -0.47), split=0.25,
                z_lo=1.2, z_top=1.7, top=3.0, tailgate=fillet([(-0.55, 1.34), (0.55, 1.34), (0.55, 1.64), (-0.55, 1.64)], 0.05))
    for s in (-1, 1):
        _mirror(m, s, 0.8, 1.02, 1.22, 1.25)
        for ax in (AF, AR):
            _car_wheel(m, R, 0.26, s * 0.79, ax)
    _wells(m, (AF, AR), 0.42, 0.46, 2 * (0.79 - 0.14), 0.46)
    return m


def _van(m):
    """Panel van (Transit Custom / Vito class: 5.0 m long, 1.95-2.0 m wide, 1.95-2.0 m tall, 2.93-3.2 m wheelbase,
    215/65 R16 = 0.34 m wheels): one-box body, short bonnet, cab glass only."""
    R, AF, AR = 0.34, 1.62, -1.48
    side = curve([(-2.46, 0.28, "corner"), (-2.52, 0.4), (-2.51, 1.85), (-2.38, 1.97, "corner"), (0.9, 1.97, "corner"), (1.3, 1.85),
                  (1.95, 1.14, "corner"), (2.38, 1.0), (2.5, 0.8), (2.52, 0.45), (2.42, 0.26, "corner")], closed=True, n=44)
    for ax in (AF, AR):
        side = notch(side, (ax, 0.36), 0.41, n=12)
    m.slab(side, 1.95, bulge=0.1, seg=3)
    m.decal(fillet([(-0.8, 1.2), (0.8, 1.2), (0.74, 1.82), (-0.74, 1.82)], 0.08), view="+y", paint=GLASS)      # windscreen
    for v in ("+x", "-x"):
        m.decal(fillet([(0.82, 1.2), (1.78, 1.2), (1.24, 1.8), (0.82, 1.8)], 0.05), view=v, paint=GLASS)        # cab door glass
        m.decal([[(y0 - 0.006, 0.34), (y0 + 0.006, 0.34), (y0 + 0.006, 1.86), (y0 - 0.006, 1.86)] for y0 in (1.9, 0.78, -0.25)]
                + [[(-0.25, 0.24 + 1.6), (0.75, 0.24 + 1.6), (0.75, 0.252 + 1.6), (-0.25, 0.252 + 1.6)]], view=v, paint=TRIM)   # doors
    m.decal([rounded_rect(x, 0.95, 0.38, 0.16, 0.05) for x in (-0.66, 0.66)], view="+y", paint=LAMP, emit=1)
    m.decal([rounded_rect(0, 0.84, 0.8, 0.2, 0.04), rounded_rect(0, 0.42, 1.4, 0.18, 0.04)], view="+y", paint=TRIM)
    m.decal([rounded_rect(x, 1.0, 0.14, 0.46, 0.04) for x in (-0.86, 0.86)], view="-y", paint=TAIL, emit=1)
    m.decal([[(-0.006, 0.4), (0.006, 0.4), (0.006, 1.86), (-0.006, 1.86)]], view="-y", paint=TRIM)              # rear doors
    m.paint_where(lambda x, y, z: z < 0.5 and (y > 2.3 or y < -2.4), TRIM)
    for s in (-1, 1):
        _mirror(m, s, 0.86, 1.84, 1.2, 1.3)
        for ax in (AF, AR):
            _car_wheel(m, R, 0.215, s * 0.83, ax)
    _wells(m, (AF, AR), 0.36, 0.41, 2 * (0.83 - 0.12), 0.34)
    return m


def _truck(m):
    """Medium box truck, cab-over (Isuzu N / Mitsubishi Canter / Hino 300 class, 7.5 t: 6.6 m long, 2.0 m cab, 2.3 m
    box, 3.1 m tall, 4.0 m wheelbase, 0.40 m wheels, twin rear tyres)."""
    R, AF, AR = 0.4, 2.35, -1.65
    cab = curve([(1.6, 0.62, "corner"), (1.6, 2.3, "corner"), (2.9, 2.32), (3.22, 2.12), (3.28, 1.5), (3.32, 0.62, "corner")],
                closed=True, n=30)
    cab = notch(cab, (AF, 0.44), 0.48, n=12)
    m.slab(cab, 2.04, bulge=0.1, seg=3)
    m.decal(fillet([(-0.86, 1.42), (0.86, 1.42), (0.82, 2.12), (-0.82, 2.12)], 0.08), view="+y", paint=GLASS)
    for v in ("+x", "-x"):
        m.decal(fillet([(2.2, 1.42), (3.08, 1.42), (3.0, 2.1), (2.2, 2.1)], 0.05), view=v, paint=GLASS)
        m.decal([[(y0 - 0.006, 0.9), (y0 + 0.006, 0.9), (y0 + 0.006, 2.18), (y0 - 0.006, 2.18)] for y0 in (2.08,)], view=v, paint=TRIM)
    m.decal([rounded_rect(x, 0.86, 0.34, 0.18, 0.04) for x in (-0.7, 0.7)], view="+y", paint=LAMP, emit=1)
    m.decal(rounded_rect(0, 1.08, 1.0, 0.26, 0.04), view="+y", paint=TRIM)
    m.box((2.06, 0.22, 0.26), at=(0, 3.25, 0.5), bevel=0.03, paint=TRIM)                                     # bumper
    m.box((2.3, 4.9, 2.1), at=(0, -0.85, 1.0), bottom=True, bevel=0.035)                                      # cargo box
    m.decal([[(x - 0.006, 1.06), (x + 0.006, 1.06), (x + 0.006, 3.04), (x - 0.006, 3.04)] for x in (0.0,)], view="-y", paint=TRIM)
    m.box((0.86, 5.3, 0.22), at=(0, -0.55, 0.74), paint=TRIM)                                                # chassis frame
    m.box((1.1, 4.8, 0.16), at=(0, -0.85, 0.92), paint=TRIM)                                                 # box subframe
    m.box((2.2, 0.12, 0.3), at=(0, -3.24, 0.72), paint=TRIM)                                                 # under-run bar
    m.decal([rounded_rect(x, 0.72, 0.3, 0.12, 0.03) for x in (-0.8, 0.8)], view="-y", paint=TAIL, emit=1)    # tail lamps on it
    for s in (-1, 1):                                                                                        # rear mudguards
        m.box((0.5, 1.0, 0.05), at=(s * 0.8, AR, 0.88), paint=TRIM)
    for s in (-1, 1):
        m.cyl(0.24, 0.9, at=(s * 0.7, 0.45, 0.62), rot=(-90, 0, 0), seg=12, paint=TRIM)                       # tanks
        m.pipe([(s * 1.0, 2.95, 1.62), (s * 1.12, 2.9, 1.66), (s * 1.12, 2.86, 2.0)], r=0.015, seg=6, paint=TRIM)   # mirror arm
        m.box((0.06, 0.09, 0.36), at=(s * 1.13, 2.84, 1.78), bevel=0.015, paint=TRIM)                          # tall mirror
        _car_wheel(m, R, 0.22, s * 0.82, AF)
        _car_wheel(m, R, 0.22, s * 0.9, AR)
        _car_wheel(m, R, 0.22, s * 0.66, AR, outer=-s)
    _wells(m, (AF,), 0.44, 0.48, 2 * (0.82 - 0.12), 0.66)
    return m


def _car_mesh(kind):
    m = Mesh()
    if kind in ("sedan", "taxi", "police"):
        _threebox(m, CAR_KINDS[kind][0] / 4.4)
        if kind == "police":
            m.box((0.96, 0.24, 0.05), at=(0, -0.05 * 4.5, 1.44), paint="#101010")
        if kind == "taxi":
            m.box((0.4, 0.16, 0.14), at=(0, -0.05 * 4.4, 1.49), paint="#ffd84a", emit=1.0)
    elif kind == "hatch":
        _twobox(m)
    elif kind == "suv":
        _twobox(m, 1.86 / 1.8, 4.6 / 4.29, 1.69 / 1.45)
    elif kind == "pickup":
        _pickup(m)
    elif kind == "van":
        _van(m)
    else:
        _truck(m)
    return m


# ---------------------------------------------------------------------------------------------- airliner
# Real proportions per class: fuselage length / width / height, span, LE sweep, dihedral, engine count + span stations,
# nacelle radius / length, fin height above the fuselage axis (in fuselage widths), winglets.
AIRLINER_KINDS = dict(
    narrow=dict(L=38.0, d=3.95, hf=4.10, span=34.4, sweep=27.5, dih=5.0, eng=(0.349,), rn=1.0, ln=4.4, fin=1.77, winglet=False,
                src="A320ceo class: 37.6 m long, 34.1 m span, 3.95 m fuselage, 2 x CFM56"),
    wide=dict(L=63.7, d=5.64, hf=5.64, span=60.3, sweep=31.5, dih=5.5, eng=(0.31,), rn=1.5, ln=6.6, fin=2.0, winglet=True,
              src="A330-300 class: 63.7 m long, 60.3 m span, 5.64 m fuselage, 2 x Trent 700"),
    jumbo=dict(L=70.7, d=6.5, hf=6.5, span=64.4, sweep=37.5, dih=7.0, eng=(0.37, 0.655), rn=1.25, ln=5.6, fin=1.95, winglet=True,
               hump=True, src="747-400 class: 70.7 m long, 64.4 m span, 6.5 m fuselage, upper deck, 4 x CF6/PW4000"),
    regional=dict(L=31.7, d=3.01, hf=3.35, span=26.0, sweep=23.0, dih=5.0, eng=(0.33,), rn=0.72, ln=3.4, fin=2.3, winglet=True,
                  src="E175 class: 31.7 m long, 26.0 m span, 3.0 m fuselage, 2 x CF34-8E"))


def _airliner_mesh(kind="narrow", length=None, span=None, engines=None):
    P = dict(AIRLINER_KINDS[kind])
    Lf = float(length or P["L"])
    b = float(span or P["span"]) / 2
    d, hf = P["d"], P["hf"]
    k = d / 3.95                                     # the narrow-body numbers below scale with the fuselage width
    yn, yt = Lf / 2, -Lf / 2
    m = Mesh()
    # ---- fuselage: tail cone swept up, constant barrel, drooped nose (stations counted from each end, in widths)
    hump = P.get("hump")
    tail = [dict(at=yt, w=0.3 * k, h=0.55 * k, z=1.35 * k), dict(at=yt + 0.56 * d, w=1.5 * k, h=2.0 * k, z=0.95 * k),
            dict(at=yt + 1.32 * d, w=3.0 * k, h=3.4 * k * hf / d / 1.04, z=0.35 * k), dict(at=yt + 2.08 * d, w=d, h=hf, z=0.0)]
    nose = [dict(at=yn - 2.03 * d, w=d, h=hf, z=0.0), dict(at=yn - 1.22 * d, w=0.91 * d, h=0.94 * hf, z=-0.1 * k),
            dict(at=yn - 0.68 * d, w=0.72 * d, h=0.73 * hf, z=-0.3 * k), dict(at=yn - 0.405 * d, w=0.53 * d, h=0.54 * hf, z=-0.45 * k)]
    secs = tail + nose
    if hump:                                         # 747: the upper deck raises the crown over the front third
        up = 0.24 * d

        def raise_(sc, f):
            return dict(sc, h=sc["h"] + up * f, z=sc["z"] + up * f / 2)
        y_h = yn - 0.3 * Lf
        secs = tail + [dict(at=y_h - 0.18 * Lf, w=d, h=hf, z=0.0), raise_(dict(at=y_h, w=d, h=hf, z=0.0), 1.0),
                       raise_(nose[0], 1.0), raise_(nose[1], 0.95), raise_(nose[2], 0.7), raise_(nose[3], 0.35)]
    k_body = m.mark()
    m.body(secs, nose=(0.405 * d - 0.02, -0.05 * k), seg=32, rings=36)
    sk = m.skin()
    s1, s2 = (hf / 2 * math.sin(math.radians(a)) for a in (11.25, 22.5))   # facet seams of the 32-sided skin: a window
    zw, wh = (s1 + s2) / 2, min(0.32, 0.85 * (s2 - s1))                 # between two of them (a decal across one trips
                                                                        # the z-fight check); window line ~0.14 h up
    n_win = int((yn - 2.0 * d - (yt + 2.15 * d)) / 0.53)

    def win_row(n, a, b_, z, size):                                  # projected from the sides, lifted 8 mm: skin decals on
        ys = [a + (b_ - a) * i / max(n - 1, 1) for i in range(n)]      # a skin this big trip the z-fight check
        for v in ("+x", "-x"):
            m.decal([rounded_rect(y, z, size[0], size[1], 0.07) for y in ys], view=v, paint=GLASS, since=k_body, lift=0.008)
    win_row(n_win, yt + 2.15 * d, yn - 2.0 * d, zw, (0.24 * min(k, 1.0) ** 0.5, wh))
    if hump:
        win_row(max(int(0.12 * Lf / 0.53), 2), yn - 0.3 * Lf + 2.0, yn - 1.4 * d, 0.5 * d + 0.24 * d * 0.4, (0.24, 0.3))
    zs = 0.06 * d if hump else 0.0                                   # windscreen: projected from the front onto the upper
    m.decal([(-0.25 * d, 0.215 * d + zs), (0.25 * d, 0.215 * d + zs), (0.19 * d, 0.34 * d + zs), (-0.19 * d, 0.34 * d + zs)],
            view="+y", paint=GLASS, since=k_body, lift=0.008)        # nose (a skin band there comes out partly inside-out)
    sk.patch([(yn - 0.88 * d, 0.2 * d + zs), (yn - 0.7 * d, 0.2 * d + zs), (yn - 0.62 * d, 0.265 * d + zs), (yn - 0.88 * d, 0.29 * d + zs)],
             side=0, paint=GLASS)                                    # cockpit side windows
    y_d1 = max(yn - 0.12 * Lf, yn - 2.0 * d + 1.2)                   # passenger doors (0.85 x 1.9 m): L1 behind the cockpit,
    y_d2 = yt + 2.15 * d - 1.0                                       # the aft pair behind the last window
    for yd in (y_d1, y_d2):
        sk.line(fillet([(yd - 0.42, zw - 1.2), (yd + 0.42, zw - 1.2), (yd + 0.42, zw + 0.7), (yd - 0.42, zw + 0.7)], 0.16),
                0.035, closed=True, side=0, paint=TRIM)
    # ---- wing: straight trailing edge inboard of the kink, swept outboard; root buried in the fuselage
    tl = math.tan(math.radians(P["sweep"]))
    td = math.tan(math.radians(P["dih"]))
    c0 = 0.204 * 2 * b
    y_le = yn - 0.408 * Lf
    z_root = -0.266 * d
    xs = sk.point(y_le - c0 * 0.4, height=z_root, side=1)[0]          # side of body at the wing root
    xk = 0.36 * b
    ct = 0.045 * 2 * b
    rows = [(0.0, c0, 0.0, 0.0), (xs, c0 - xs * tl, -xs * tl, xs * td), (xk, c0 - xk * tl, -xk * tl, xk * td),
            (b, ct, -b * tl, b * td)]
    m.wing((0, y_le, z_root), sections=rows, thickness=0.13, twist=0, mirror=True, steps=6, n=12)
    if P["winglet"]:
        h_wl = 0.07 * b
        for sx in (-1, 1):
            m.wing((sx * (b - 0.05), y_le - b * tl - 0.1 * ct, z_root + b * td - 0.02), span=h_wl, chord=ct * 0.9, tip_chord=ct * 0.35,
                   sweep=38, vertical=True, thickness=0.09, dihedral=sx * 12, tip="flat", steps=2, n=8)
    # belly fairing over the wing box
    yb0, yb1 = y_le - c0 - 1.0 * k, y_le + 1.2 * k
    m.body([dict(at=yb0, w=0.3 * d, h=0.12 * d, z=-0.38 * d), dict(at=yb0 + 0.3 * (yb1 - yb0), w=0.9 * d, h=0.3 * d, z=-0.4 * d),
            dict(at=yb0 + 0.75 * (yb1 - yb0), w=0.9 * d, h=0.3 * d, z=-0.4 * d), dict(at=yb1, w=0.3 * d, h=0.12 * d, z=-0.38 * d)],
           seg=20, rings=10)
    # ---- tail: fin and tailplane
    fc = 0.158 * Lf * 38.0 / max(Lf, 1e-6) * (Lf / 38.0) ** 0.85
    fin_root = 0.38 * d
    fin_top = P["fin"] * d
    m.wing((0, yt - 0.008 * Lf + 0.35 * fc + (fin_top - fin_root) * math.tan(math.radians(40)), fin_root), span=fin_top - fin_root, chord=fc, tip_chord=0.35 * fc, sweep=40,
           vertical=True, thickness=0.1, steps=3, n=12)
    hc = 0.105 * 38.0 * (Lf / 38.0) ** 0.85
    hb = 0.186 * 2 * b
    m.wing((0, yt + 0.121 * 38.0 * (Lf / 38.0) ** 0.9, 0.23 * d), span=hb, chord=hc, tip_chord=hc * 0.33, sweep=29, dihedral=6,
           thickness=0.1, camber=0, mirror=True, steps=3, n=10)
    # ---- engines: curved-lathe nacelles hung on pylons under the wing
    stations = P["eng"]
    if engines is not None and engines != 2 * len(stations):
        stations = (0.349,) if engines == 2 else (0.37, 0.655)
    rn, ln = P["rn"], P["ln"]
    nac = [(0, -0.07 * ln), (0.36 * rn, 0.0, "corner"), (0.62 * rn, 0.02 * ln, "corner"), (0.9 * rn, 0.18 * ln), (1.0 * rn, 0.5 * ln),
           (0.95 * rn, 0.86 * ln), (0.85 * rn, ln, "corner"), (0.75 * rn, ln, "corner"), (0.75 * rn, 0.97 * ln, "corner"), (0, 0.97 * ln)]
    eng_pts = []
    for f in stations:
        xe = f * b
        le = y_le - xe * tl
        ce = c0 - xe * tl if xe < xk else ct + (c0 - xk * tl - ct) * (b - xe) / (b - xk)
        zwing = z_root + xe * td
        zc = -1.75 if (kind == "narrow" and f == 0.349 and span is None) else zwing - 0.07 * ce - 0.02 - rn * 1.05
        yf = le + 0.89 * ln
        for sx in (-1, 1):
            k0 = m.mark()
            m.lathe(nac, curve=True, n=15, seg=20 if len(stations) > 1 else 24, at=(sx * xe, yf - ln, zc), rot=(-90, 0, 0))
            m.paint_where(lambda x, y, z, cx=sx * xe: y > yf - 0.06 * ln and (x - cx) ** 2 + (z - zc) ** 2 < (0.74 * rn) ** 2, TRIM, since=k0)
            zt = zc + rn * 0.9
            m.slab(fillet([(yf - 0.35 * ln, zt - 0.1), (le + 0.15, zwing), (le - 0.8 * ce, zwing), (le - 0.95 * ce, zwing - 0.32 * rn),
                           (yf - 0.95 * ln, zt - 0.1)], 0.12), 0.32 * rn, axis="x", at=(sx * xe, 0, 0), round=0.06 * rn)
        eng_pts.append((xe, yf - ln / 2, zc))
    return m, dict(y_le=y_le, c0=c0, b=b, eng=eng_pts, tl=tl, td=td, z_root=z_root, d=d)


# ---------------------------------------------------------------------------------------------- helicopter
def _heli_body():
    """Light single-engine helicopter (AS350 / Bell 206 class: 10.4-10.7 m rotor, ~1.8 m wide cabin, 3.1-3.3 m tall,
    ~1.6 m tail rotor), skids on z = 0."""
    m = Mesh()
    m.body([dict(at=-1.6, w=1.2, h=1.2, z=1.8), dict(at=-1.0, w=1.68, h=1.66, z=1.55, bottom="round"),
            dict(at=0.4, w=1.84, h=1.84, z=1.48, bottom="round"), dict(at=1.25, w=1.66, h=1.56, z=1.38, bottom="round")],
           nose=(0.75, -0.12), tail=(0.45, 0.12), seg=28, rings=18)
    sk = m.skin()
    sk.band(1.05, 1.99, 1.3, None, side=0, paint=GLASS)                                         # bubble windscreen
    sk.patch([fillet([(0.05, 1.3), (0.92, 1.3), (1.0, 2.05), (0.05, 2.12)], 0.06),
              fillet([(-0.95, 1.38), (-0.08, 1.3), (-0.08, 2.12), (-0.8, 2.08)], 0.06)], side=0, paint=GLASS)
    sk.patch(fillet([(1.2, 0.72), (1.62, 0.8), (1.62, 1.18), (1.25, 1.2)], 0.05), side=0, paint=GLASS)    # chin windows
    m.body([dict(at=-2.0, w=0.9, h=0.5, z=2.42), dict(at=-1.3, w=1.1, h=0.75, z=2.38), dict(at=0.4, w=1.0, h=0.7, z=2.3),
            dict(at=0.9, w=0.6, h=0.35, z=2.24)], seg=20, rings=10, tail=0.2)                     # engine / gearbox cowling
    m.body([dict(at=-6.0, w=0.2, h=0.26, z=2.12), dict(at=-3.0, w=0.36, h=0.42, z=2.0), dict(at=-1.4, w=0.62, h=0.72, z=1.92)],
           seg=16, rings=10, tail=0.06)                                                          # tail boom
    m.cyl(0.1, 0.42, at=(0, 0.1, 2.6), seg=10)                                                    # mast
    m.wing((0, -5.15, 1.55), span=1.45, chord=1.0, tip_chord=0.6, sweep=35, vertical=True, thickness=0.12, steps=2, n=8)  # fin
    m.wing((0.08, -4.3, 2.0), span=0.95, chord=0.5, tip_chord=0.34, sweep=10, thickness=0.12, camber=0, tip="flat",
           mirror=True, steps=2, n=8)                                                            # stabiliser
    for sx in (-1, 1):
        m.wing((sx * 1.05, -4.4, 2.0), span=0.4, chord=0.4, tip_chord=0.3, sweep=20, vertical=True, thickness=0.1, steps=1, n=6) \
            if False else None
        m.pipe([(sx * 0.95, -1.2, 0.055), (sx * 0.95, 1.55, 0.055), (sx * 0.95, 1.95, 0.25)], r=0.055, bend=0.25, seg=8)   # skids
        for y in (-0.55, 0.95):
            m.pipe([(sx * 0.95, y, 0.055), (sx * 0.9, y, 0.42), (sx * 0.5, y, 0.72)], r=0.042, bend=0.15, seg=6)
    return m


# ---------------------------------------------------------------------------------------------- boats
def _boat_mesh(kind, L):
    """Returns (mesh, deck_z). z = 0 is the waterline."""
    m = Mesh()
    if kind == "fishing":
        # inshore trawler / crabber (9-12 m class: beam ~0.3 L, freeboard ~0.5 m, aft wheelhouse? no - wheelhouse forward
        # of a working aft deck, gantry over the stern)
        B, dz, T = 0.3 * L, 0.055 * L, 0.09 * L
        m.hull(L, B, dz + T, T, stern="transom", bow="raked", sheer=0, bow_fullness=0.9, seg=28, rings=26)
        sk = m.skin()
        sk.band(-0.4975 * L, 0.4975 * L, dz - 0.035 * L, dz - 0.022 * L, side=0, paint=TRIM)                     # rubbing strake
        _bulwark(m, sk, L, dz, 0.045 * L, 0.075 * L, 0.012 * L)
        hy, hl, hh = -L * 0.15, L * 0.23, L * 0.2                                                  # wheelhouse
        k = m.mark()
        m.extrude(fillet([(-B * 0.26, hy - hl / 2), (B * 0.26, hy - hl / 2), (B * 0.26, hy + hl / 2), (-B * 0.26, hy + hl / 2)], 0.06 * L),
                  hh, at=(0, 0, dz - 0.01), taper=0.93, round=0.01 * L)
        m.decal(rounded_rect(0, dz + hh * 0.7, B * 0.42, L * 0.06, 0.012 * L), view="+y", paint="#ffd89a", emit=1.0, since=k)
        for v in ("+x", "-x"):
            m.decal([rounded_rect(hy + hl * f, dz + hh * 0.7, hl * 0.24, L * 0.055, 0.01 * L) for f in (-0.28, 0.0, 0.28)], view=v, paint="#ffd89a", emit=1.0, since=k)
        m.decal(rounded_rect(0, dz + hh * 0.45, B * 0.18, hh * 0.7, 0.01 * L), view="-y", paint=TRIM, since=k)   # aft door
        m.extrude(fillet([(-B * 0.3, hy - hl * 0.6), (B * 0.3, hy - hl * 0.6), (B * 0.3, hy + hl * 0.6), (-B * 0.3, hy + hl * 0.6)], 0.06 * L),
                  L * 0.014, at=(0, 0, dz + hh - 0.01), round=0.005 * L)                             # roof
        my = hy - hl * 0.25
        m.cyl(L * 0.008, L * 0.2, at=(0, my, dz + hh), seg=8)                                       # mast + derrick boom
        m.tube([(0, my, dz + hh + L * 0.06), (0, L * 0.2, dz + L * 0.16)], r=L * 0.005, seg=6)
        m.tube([(0, L * 0.2, dz + L * 0.16), (0, my, dz + hh + L * 0.19)], r=L * 0.0015, seg=4)    # topping lift to the masthead
        m.sphere(L * 0.012, at=(0, my, dz + hh + L * 0.21), paint="#ffe2b0", emit=1.0, seg=8)
        m.box((L * 0.18, L * 0.01, L * 0.01), at=(0, my, dz + hh + L * 0.15))                       # yard
        for sx in (-1, 1):                                                                        # stern A-frame gantry
            m.pipe([(sx * B * 0.36, -L * 0.45, dz - 0.01), (sx * B * 0.3, -L * 0.45, dz + L * 0.17), (0, -L * 0.45, dz + L * 0.17)],
                   r=L * 0.007, bend=L * 0.02, seg=8)
        m.lathe(_lathe_pts([(L * 0.03, 0), (L * 0.03, B * 0.22)]), seg=12, at=(-B * 0.11, L * 0.13, dz + L * 0.035), rot=(0, 90, 0))
        m.box((B * 0.3, L * 0.05, L * 0.03), at=(0, L * 0.13, dz - 0.01), bottom=True)              # winch drum on its bed
        _keel(m, sk, L, T, (-0.44 * L, 0.3 * L), 0.035 * L, 0.012 * L, rudder=(-0.462 * L, 0.05 * L))
    elif kind == "ship":
        # small general-cargo coaster (beam ~0.17 L, aft accommodation + funnel, hatch covers, raised forecastle)
        B, dz, T = 0.17 * L, 0.055 * L, 0.065 * L
        m.hull(L, B, dz + T, T, stern="round", bow="raked", sheer=0.6, seg=28, rings=28)
        sk = m.skin()
        _bulwark(m, sk, L, dz, 0.012 * L, 0.03 * L, 0.003 * L, y0=0.3)
        m.extrude(fillet([(-B * 0.42, L * 0.36), (B * 0.42, L * 0.36), (B * 0.2, L * 0.47), (-B * 0.2, L * 0.47)], 0.01 * L),
                  L * 0.03, at=(0, 0, dz - 0.01), round=0.002 * L)                                    # forecastle
        for i in range(4):                                                                        # hatch covers
            m.extrude(rounded_rect(0, -L * 0.17 + i * L * 0.12, B * 0.74, L * 0.105, 0.004 * L), L * 0.022, at=(0, 0, dz - 0.01),
                      bevel=0.003 * L)
        m.box((B * 0.08, B * 0.08, L * 0.1), at=(0, L * 0.3, dz), bottom=True)                       # cargo masts
        m.box((B * 0.06, B * 0.06, L * 0.12), at=(0, -L * 0.25, dz), bottom=True)
        ay = -L * 0.36                                                                            # accommodation
        k = m.mark()
        for j, (w, l, h) in enumerate(((0.92, 0.17, 0.05), (0.78, 0.13, 0.04), (0.7, 0.11, 0.04))):
            m.extrude(rounded_rect(0, ay + (0.01 * j) * L, B * w, L * l, 0.004 * L), L * h + 0.01, at=(0, 0, dz - 0.01 + L * (0, 0.05, 0.09)[j]),
                      bevel=0.002 * L)
        m.box((B * 1.0, L * 0.025, L * 0.005), at=(0, ay + L * 0.045, dz + L * 0.13), bottom=True)   # bridge wings
        m.decal([rounded_rect(x, dz + L * 0.115, B * 0.1, L * 0.014, 0.002 * L) for x in [(-0.27 + 0.135 * i) * B for i in range(5)]],
                view="+y", paint=GLASS, since=k)
        for v in ("+x", "-x"):
            m.decal([rounded_rect(ay + (-0.06 + 0.024 * i) * L, dz + L * z, L * 0.012, L * 0.012, 0.002 * L)
                     for i in range(6) for z in (0.025, 0.07)], view=v, paint=GLASS, since=k)
        m.lathe(_lathe_pts([(L * 0.024, 0), (L * 0.022, L * 0.15), (L * 0.02, L * 0.15), (0, L * 0.15)]), seg=14,
                at=(0, ay - L * 0.045, dz + L * 0.05 - 0.01))                                      # funnel, on the deckhouse
        m.cyl(L * 0.0205, L * 0.012, at=(0, ay - L * 0.045, dz + L * 0.187), seg=14, paint=TRIM)
        m.cyl(L * 0.003, L * 0.11, at=(0, ay + L * 0.02, dz + L * 0.13 - 0.01), seg=6)              # radar mast on the bridge
        _keel(m, sk, L, T, (-0.45 * L, -0.3 * L), 0.0, 0.006 * L, rudder=(-0.468 * L, 0.035 * L))
    else:
        # cruising sloop (9 m / 30 ft class: beam ~0.33 L, mast ~1.3 L above the water, fin keel + spade rudder)
        B, dz, T = 0.3 * L, 0.055 * L, 0.05 * L
        m.hull(L, B, dz + T, T, stern="transom", bow="raked", sheer=0.5, bow_fullness=0.8, stern_fullness=1.1, fullness=0.85,
               seg=28, rings=26)
        sk = m.skin()
        sk.band(-0.4975 * L, 0.4975 * L, dz - 0.03 * L, dz - 0.02 * L, side=0, paint=TRIM)                     # cove stripe
        k = m.mark()
        m.extrude(fillet([(-B * 0.3, -L * 0.12), (B * 0.3, -L * 0.12), (B * 0.24, L * 0.16), (-B * 0.24, L * 0.16)], 0.04 * L),
                  L * 0.045, at=(0, 0, dz - 0.01), taper=0.92, round=0.008 * L)                       # coachroof
        for v in ("+x", "-x"):
            m.decal([rounded_rect(y, dz + L * 0.024, L * 0.06, L * 0.012, 0.004 * L) for y in (-L * 0.07, L * 0.01, L * 0.09)],
                    view=v, paint=GLASS, since=k)
        m.decal(rounded_rect(0, -L * 0.3, B * 0.5, L * 0.18, 0.02 * L), view="+z", paint=TRIM)        # cockpit well
        m.wing((0, L * 0.06, T - 0.04), span=0.14 * L, chord=0.13 * L, tip_chord=0.09 * L, sweep=25, vertical=True, thickness=0.1,
               steps=2, n=8, rot=(0, 180, 0))                                                      # fin keel (turned to hang down)
        m.wing((0, -L * 0.38, 0.01 * L), span=0.11 * L, chord=0.05 * L, tip_chord=0.035 * L, sweep=8, vertical=True, thickness=0.12,
               steps=1, n=8, rot=(0, 180, 0))                                                      # rudder
        mx = L * 0.05
        m.cyl(L * 0.01, L * 1.0, at=(0, mx, dz + L * 0.04), seg=10)                                  # mast
        m.tube([(0, mx, dz + L * 0.13), (0, -L * 0.42, dz + L * 0.12)], r=L * 0.007, seg=8)           # boom
        m.panel([(0, mx - 0.03, dz + L * 0.14), (0, -L * 0.41, dz + L * 0.135), (0, mx - 0.14, dz + L * 0.975), (0, mx - 0.03, dz + L * 0.985)],
                thickness=0.02, billow=-0.06, grid=6)                                             # mainsail (4 corners: headboard)
        m.panel([(0, L * 0.465, dz + L * 0.08), (0, mx + 0.3, dz + L * 0.1), (0, mx + 0.12, dz + L * 0.9), (0, mx + 0.14, dz + L * 0.93)],
                thickness=0.02, billow=-0.06, grid=6)                                             # jib
        m.tube([(0, L * 0.49, dz + L * 0.07), (0, mx, dz + L * 1.0)], r=L * 0.002, seg=4)              # forestay
        m.tube([(0, -L * 0.49, dz + L * 0.05), (0, mx, dz + L * 1.0)], r=L * 0.002, seg=4)             # backstay
        for sx in (-1, 1):
            m.tube([(sx * B * 0.45, mx - 0.02 * L, dz + 0.02), (sx * L * 0.06, mx, dz + L * 0.55), (0, mx, dz + L * 0.95)], r=L * 0.0018, seg=4)
    return m, dz


def _keel(m, sk, L, T, span, depth, th, rudder=None):
    """A skeg along the hull's centre line from station span[0] to span[1], `depth` below the bottom (its top buried
    in the skin, read off sk.bottom), and a rudder blade (station, chord) hung under the stern down to the skeg's
    heel (or the keel line), its leading edge on the skeg's after end."""
    z_heel = -0.85 * T
    if depth > 0:
        ys = np.linspace(span[0], span[1], 8)
        bot = [sk.bottom(float(y))[2] for y in ys]
        top = [(float(y), b + 0.3 * depth) for y, b in zip(ys, bot)]
        low = [(float(y), min(b - depth * min(1.0, 3 * (span[1] - y) / (span[1] - span[0])), b)) for y, b in zip(ys, bot)]
        m.slab(top[::-1] + low, th, round=th * 0.3, paint=TRIM)
        z_heel = min(z_heel, low[0][1])
    if rudder:
        y, c = rudder
        zb = sk.bottom(y + c / 2)[2]
        z0 = min(zb - 0.02 * L, z_heel)
        m.slab(fillet([(y - c / 2, z0), (y + c / 2, z0), (y + c / 2, zb + 0.01 * L), (y - c / 2, zb + 0.01 * L)], 0.2 * c),
               max(th, 0.004 * L), round=0.002 * L, paint=TRIM)


def _bulwark(m, sk, L, dz, h_mid, h_bow, th, y0=0.0):
    """Thin bulwark along the deck edge (both sides + across the transom), its top rising toward the bow (sheer);
    y0 = fraction of the length from the stern where it starts (0: all round)."""
    n = 18
    for sd in (-1, 1):
        rings = []
        for i in range(n + 1):
            y = -L / 2 + L * (y0 + (1 - y0) * (0.004 + 0.99 * i / n))
            x = abs(sk.point(y, height=dz - 0.004 * L, side=sd)[0])
            u = (y + L / 2) / L
            h = h_mid + (h_bow - h_mid) * max(0.0, (u - 0.45) / 0.55) ** 2 + 0.2 * h_mid * max(0.0, (0.2 - u) / 0.2)
            xi = max(x - th, 0.0)
            z0 = dz - 0.01
            rings.append([(sd * xi, y, z0), (sd * (x + 0.006), y, z0), (sd * (x * 1.01 + 0.008), y, dz + h), (sd * xi, y, dz + h)])
        m.loft(rings)
    if y0 == 0.0:
        y = -L / 2 + L * 0.004
        x = abs(sk.point(y, height=dz - 0.004 * L, side=1)[0])
        m.box((2 * x, th, h_mid * 1.2), at=(0, y + th / 2, dz - 0.006 * L), bottom=True)


# ---------------------------------------------------------------------------------------------- train
def _coach(m, y, loco=False):
    """One 15.8 m railway vehicle centred on y: body shell (rounded roof, slight tumblehome), windows and doors as
    decals, underframe equipment, two bogies with real rail wheels (UIC loading gauge: 2.9 m wide, 4.15 m above the
    rail; 0.92 m wheels, 2.5 m bogie wheelbase, standard gauge 1.435 m)."""
    L2 = 7.9
    sec = dict(top="round", bottom="box")
    if loco:                                          # cab nose toward +Y: raked windscreen, rounded front
        secs = [dict(at=y - L2, w=2.9, h=3.2, z=2.55, **sec), dict(at=y + 5.6, w=2.9, h=3.2, z=2.55, **sec),
                dict(at=y + 6.9, w=2.84, h=3.06, z=2.48, **sec), dict(at=y + 7.6, w=2.6, h=2.5, z=2.2, **sec)]
        m.body(secs, floor=0.95, seg=24, rings=10, tail=0.08, nose=(0.3, -0.25))
    else:
        m.body([dict(at=y - L2, w=2.9, h=3.2, z=2.55, **sec), dict(at=y + L2, w=2.9, h=3.2, z=2.55, **sec)],
               floor=0.95, seg=28, rings=4, tail=0.08, nose=0.08)
    sk = m.skin()
    sk.band(y - L2, y + L2, 1.1, 1.2, side=0, paint=TRIM)                                     # skirt line
    if loco:
        sk.band(y + 6.75, y + 7.6, 2.75, None, side=0, paint=GLASS)                                                 # windscreen
        sk.row(2, y + 5.1, y + 6.2, height=2.85, size=(0.62, 0.7), r=0.08, side=0, paint=GLASS)                     # cab side windows
        sk.row(4, y - 5.0, y + 2.6, height=3.2, size=(1.3, 0.5), r=0.05, side=0, paint="#5a5d61")                  # grilles
        sk.line([(y + 4.5, 1.25), (y + 4.5, 3.4)], 0.03, side=0, paint=TRIM)
        m.decal([rounded_rect(x, 1.55, 0.3, 0.16, 0.05) for x in (-0.9, 0.9)], view="+y", paint=LAMP, emit=1)
    else:
        sk.row(8, y - 5.3, y + 5.3, height=2.75, size=(1.05, 0.82), r=0.1, side=0, paint=LIT, emit=1.0)          # lit windows
        for yd in (y - 6.85, y + 6.85):
            sk.patch(fillet([(yd - 0.55, 1.25), (yd + 0.55, 1.25), (yd + 0.55, 3.25), (yd - 0.55, 3.25)], 0.06), side=0, paint=GLASS)
        m.decal([fillet([(-0.42, 1.2), (0.42, 1.2), (0.42, 3.2), (-0.42, 3.2)], 0.08)], view="-y", paint=TRIM)      # end door and
        m.decal([rounded_rect(x, 1.35, 0.16, 0.16, 0.05) for x in (-0.95, 0.95)], view="-y", paint=TAIL, emit=1)  # tail lamps
        m.box((2.2, 0.76, 2.5), at=(0, y + 8.05, 1.05), bottom=True, paint=TRIM)        # gangway bellows to the car ahead
    m.box((2.3, 8.6, 0.4), at=(0, y, 0.6), bottom=True, paint=TRIM)                           # underframe equipment
    for yb in (y - 5.4, y + 5.4):                                                             # bogies
        for sx in (-1, 1):
            m.box((0.16, 3.2, 0.36), at=(sx * 0.97, yb, 0.3), bottom=True, paint=TRIM, bevel=0.03)      # side frames
            for ya in (yb - 1.25, yb + 1.25):
                _rail_wheel(m, 0.46, 0.135, sx * 0.785, ya)
        m.box((1.8, 0.5, 0.3), at=(0, yb, 0.45), bottom=True, paint=TRIM)                     # bolster
        for ya in (yb - 1.25, yb + 1.25):
            m.cyl(0.08, 1.6, at=(-0.8, ya, 0.46), rot=(0, 90, 0), seg=8, paint=TRIM)           # axles
    return m


# ---------------------------------------------------------------------------------------------- rocket
def _rocket_mesh(h):
    """Two-stage launcher on its engine cluster (Saturn-class proportions: length ~11 diameters, fins at the base,
    five-engine first stage)."""
    r = h * 0.045
    m = Mesh()
    m.lathe(_lathe_pts([(r * 0.96, 0.0), (r, h * 0.015), (r, h * 0.6), (r * 0.92, h * 0.635), (r * 0.92, h * 0.82)]) + [(0, h * 0.82)],
            seg=32)                                                                                # stages + interstage
    m.lathe([(r * 0.92, h * 0.815, "corner"), (r * 0.86, h * 0.87), (r * 0.62, h * 0.935), (r * 0.3, h * 0.977), (r * 0.06, h * 0.997, "corner"),
             (0, h, "corner")], curve=True, n=14, seg=32)                                          # ogive fairing
    sk = m.skin(0)
    sk.band(h * 0.43, h * 0.5, 0, 90, by="angle", paint=TRIM)                                     # roll pattern
    sk.band(h * 0.43, h * 0.5, 180, 270, by="angle", paint=TRIM)
    sk.band(h * 0.1, h * 0.2, 90, 180, by="angle", paint=TRIM)
    sk.band(h * 0.1, h * 0.2, 270, 360, by="angle", paint=TRIM)
    sk.band(h * 0.6, h * 0.635, by="angle", paint=TRIM)                                           # interstage ring (full wrap)
    fin = Mesh().wing((r * 0.94, 0, 0), span=r * 1.56, chord=h * 0.15, tip_chord=h * 0.05, sweep=57.6, thickness=0.035, camber=0,
                      tip="flat", steps=2, n=8)
    fin_up = Mesh().add(fin, at=(0, 0, h * 0.16), rot=(90, 0, 0))
    m.radial(fin_up, 4, start=45)
    bell = Mesh().lathe([(r * 0.14, 0.0, "corner"), (r * 0.2, -h * 0.008), (r * 0.31, -h * 0.022), (r * 0.37, -h * 0.03, "corner"),
                         (r * 0.34, -h * 0.03, "corner"), (r * 0.12, -h * 0.004, "corner"), (r * 0.12, h * 0.005, "corner")],
                        curve=True, n=10, seg=16, paint=TRIM)
    m.add(bell)
    m.radial(bell, 4, r=r * 0.55, start=45)
    return m


class KitMixin:
    def _shared(self, key, make, **kw):
        """self.add() of a cached vehicle mesh; identical props in one scene share one Blender mesh datablock."""
        mat = kw.get("mat") or self.look.mat
        ink = self.look.ink if kw.get("ink") is None else kw.get("ink")
        cache = self.__dict__.setdefault("_kit_shared", {})
        ck = (key, mat, bool(ink))
        hit = cache.get(ck)
        if hit is not None and hit[0].obj.data is not None and hit[0].obj.data.users > 0:
            first = hit[0]
            n = self.add(first.obj.data, **kw)
            try:                                  # the z-fight check reads each node's faces in its own (local) space:
                from . import zfight              # identical for every node on this mesh, so read them once
                n._zf_polys = zfight._polys(first)
            except Exception:
                pass
            return n
        n = self.add(_cached(key, make), **kw)
        cache[ck] = (n,)
        return n

    # ================================================================== furniture
    def chair(self, at=(0, 0), rot=0, seat=0.46, **kw):
        """Four-legged chair facing +Y (its back is on the -Y side); `seat` = seat height. Sit someone: put the person at
        the same `at` and heading and call p.sit(seat=chair.seat)."""
        m = Mesh()
        m.box((0.44, 0.44, 0.045), at=(0, 0, seat - 0.022))
        m.box((0.44, 0.04, 0.5), at=(0, -0.2, seat + 0.27), rot=(-7, 0, 0))
        for x in (-0.19, 0.19):
            for y in (-0.19, 0.19):
                m.box((0.04, 0.04, seat - 0.04), at=(x, y, 0), bottom=True)
        n = self.add(m, at=v3(at), rot=rot, name=kw.pop("name", "chair"), **kw)
        n.seat = seat
        return n

    def stool(self, at=(0, 0), h=0.72, **kw):
        """Round bar stool, seat `h` metres up (.seat)."""
        m = Mesh().cyl(0.19, 0.05, at=(0, 0, h - 0.05)).cyl(0.03, h - 0.05).cyl(0.2, 0.03)
        n = self.add(m, at=v3(at), name=kw.pop("name", "stool"), **kw)
        n.seat = h
        return n

    def table(self, at=(0, 0), size=(1.2, 0.8), h=0.75, rot=0, round=False, cloth=False, **kw):
        """Rectangular (size=(w, d)) or round (size=diameter) table. cloth=True drapes a skirt to the floor."""
        m = Mesh()
        if round:
            r = (size if isinstance(size, (int, float)) else size[0]) / 2
            m.cyl(r, 0.04, at=(0, 0, h - 0.04), seg=40)
            if cloth:                              # a short overhang: legs go under it, not through it (a seated
                drop = 0.05 if cloth is True else float(cloth)     # thigh rises to ~0.68 m: a 10 cm skirt cut through it)
                m.cyl(r + 0.004, drop, at=(0, 0, h - 0.04 - drop), r2=r + 0.004, seg=40, cap=False)
            m.cyl(0.05, h - 0.04).cyl(r * 0.5, 0.03, seg=28)
        else:
            w, d = size
            m.box((w, d, 0.045), at=(0, 0, h - 0.022))
            for x in (-w / 2 + 0.06, w / 2 - 0.06):
                for y in (-d / 2 + 0.06, d / 2 - 0.06):
                    m.box((0.055, 0.055, h - 0.045), at=(x, y, 0), bottom=True)
        n = self.add(m, at=v3(at), rot=rot, name=kw.pop("name", "table"), **kw)
        n.h = h
        n.anchors["top"] = (0, 0, h)
        return n

    def desk(self, at=(0, 0), size=(1.5, 0.7), h=0.74, rot=0, monitor=True, **kw):
        """Office desk, size = (width, depth), top at `h`; the sitter's side is -Y. monitor=True adds a glowing screen."""
        w, d = size
        m = Mesh()
        m.box((w, d, 0.04), at=(0, 0, h - 0.02))
        m.box((0.04, d, h - 0.04), at=(-w / 2 + 0.02, 0, 0), bottom=True).box((0.04, d, h - 0.04), at=(w / 2 - 0.02, 0, 0), bottom=True)
        m.box((w - 0.08, 0.03, 0.3), at=(0, d / 2 - 0.03, h - 0.2))
        if monitor:
            m.box((0.56, 0.03, 0.34), at=(0, d * 0.22, h + 0.3)).box((0.05, 0.04, 0.14), at=(0, d * 0.24, h + 0.06)).box((0.22, 0.14, 0.012), at=(0, d * 0.24, h))
            m.plane((0.52, 0.3), at=(0, d * 0.22 - 0.017, h + 0.3), rot=(90, 0, 0), paint="#9fd0ff", emit=1.0)
            m.box((0.4, 0.13, 0.014), at=(0, -d * 0.12, h))
        n = self.add(m, at=v3(at), rot=rot, name=kw.pop("name", "desk"), **kw)
        n.h = h
        return n

    def sofa(self, at=(0, 0), w=1.9, rot=0, **kw):
        """Sofa `w` metres wide facing +Y (.seat = seat height)."""
        m = Mesh()
        m.box((w, 0.85, 0.3), at=(0, 0, 0.1), bottom=True, bevel=0.04).box((w, 0.2, 0.52), at=(0, -0.33, 0.38), bottom=True, rot=(-6, 0, 0), bevel=0.04)
        m.box((0.18, 0.85, 0.5), at=(-w / 2 + 0.09, 0, 0.1), bottom=True).box((0.18, 0.85, 0.5), at=(w / 2 - 0.09, 0, 0.1), bottom=True)
        n = self.add(m, at=v3(at), rot=rot, name=kw.pop("name", "sofa"), **kw)
        n.seat = 0.42
        return n

    def bed(self, at=(0, 0), size=(1.5, 2.0), rot=0, **kw):
        """Bed, size = (width, length); headboard and pillows at the +Y end."""
        w, d = size
        m = Mesh()
        m.box((w, d, 0.28), at=(0, 0, 0.12), bottom=True).box((w + 0.06, 0.06, 0.9), at=(0, d / 2 + 0.03, 0), bottom=True)
        m.box((w * 0.42, 0.38, 0.1), at=(-w * 0.24, d / 2 - 0.26, 0.4), bottom=True).box((w * 0.42, 0.38, 0.1), at=(w * 0.24, d / 2 - 0.26, 0.4), bottom=True)
        n = self.add(m, at=v3(at), rot=rot, name=kw.pop("name", "bed"), **kw)
        n.h = 0.4
        return n

    def shelf(self, at=(0, 0), size=(2.4, 0.5, 2.2), levels=4, rot=0, boxes=0.75, seed=0, **kw):
        """Storage rack; boxes = fill ratio (0 = empty)."""
        w, d, h = size
        rng = np.random.default_rng(seed)
        m = Mesh()
        for x in (-w / 2, w / 2):
            for y in (-d / 2, d / 2):
                m.box((0.06, 0.06, h), at=(x, y, 0), bottom=True)
        for i in range(levels):
            z = 0.12 + i * (h - 0.2) / max(levels - 1, 1) * 0.92
            m.box((w, d, 0.035), at=(0, 0, z))
            x = -w / 2 + 0.1
            while x < w / 2 - 0.3:
                bw = rng.uniform(0.22, 0.48)
                if rng.random() < boxes and x + bw < w / 2 - 0.06:
                    bh = rng.uniform(0.14, min(0.42, (h - 0.2) / max(levels - 1, 1) * 0.8))
                    m.box((bw, d * rng.uniform(0.6, 0.9), bh), at=(x + bw / 2, rng.uniform(-0.03, 0.03), z + 0.018), bottom=True)
                x += bw + rng.uniform(0.02, 0.12)
        return self.add(m, at=v3(at), rot=rot, name=kw.pop("name", "shelf"), **kw)

    def crate(self, at=(0, 0), size=0.6, rot=0, **kw):
        """Plain box standing on `at`: size = one number (a cube) or (x, y, z). Takes add()'s options (parent=, color=...)."""
        s3 = (size,) * 3 if isinstance(size, (int, float)) else size
        return self.add(Mesh().box(s3, bottom=True), at=v3(at), rot=rot, name=kw.pop("name", "crate"), **kw)

    def crates(self, at=(0, 0), n=8, spread=1.2, size=(0.35, 0.7), seed=0, **kw):
        """Loose pile of boxes, merged into one object."""
        rng = np.random.default_rng(seed)
        m = Mesh()
        placed = []
        for i in range(n):
            sz = rng.uniform(*size)
            x, y = rng.uniform(-spread, spread, 2)
            z = max([p[2] + p[3] for p in placed if abs(p[0] - x) < (p[3] + sz) / 2 and abs(p[1] - y) < (p[3] + sz) / 2] or [0.0])
            m.box((sz, sz * rng.uniform(0.8, 1.2), sz * rng.uniform(0.6, 1.0)), at=(x, y, z), rot=(0, 0, rng.uniform(-25, 25)), bottom=True)
            placed.append((x, y, z, sz))
        return self.add(m, at=v3(at), name=kw.pop("name", "crates"), **kw)

    def barrel(self, at=(0, 0), **kw):
        """Barrel, 0.9 m tall, 0.6 m across."""
        return self.add(Mesh().lathe([(0.24, 0), (0.3, 0.3), (0.3, 0.6), (0.24, 0.9)], seg=20), at=v3(at), name=kw.pop("name", "barrel"), **kw)

    def plant(self, at=(0, 0), h=1.1, seed=0, **kw):
        """Potted plant about `h` metres tall (seed varies the foliage)."""
        m = Mesh().cyl(0.17, 0.3, r2=0.2, seg=16)
        rng = np.random.default_rng(seed)
        for i in range(7):
            a = i * 2.4
            m.rock(rng.uniform(0.13, 0.22), at=(0.16 * math.cos(a), 0.16 * math.sin(a), 0.42 + (h - 0.5) * rng.random()), seed=seed + i, jitter=0.2)
        return self.add(m, at=v3(at), name=kw.pop("name", "plant"), **kw)

    def bottle(self, at=(0, 0, 0), **kw):
        """Wine bottle, 0.31 m tall; `at` is its base (give z = the table top)."""
        kw.setdefault("mat", "gloss")
        return self.add(Mesh().lathe([(0.036, 0), (0.038, 0.17), (0.014, 0.25), (0.014, 0.31)], seg=16), at=v3(at), name=kw.pop("name", "bottle"), **kw)

    def glass(self, at=(0, 0, 0), wine=True, drink="#7a1626", **kw):
        """Stemmed wine glass (wine=True) or a tumbler. Drawn as a small solid, glossy object so it reads at any
        size; `drink` colours the liquid surface (None = empty)."""
        kw.setdefault("mat", "gloss")
        kw.setdefault("color", "#dfe4e8")
        m = Mesh()
        if wine:
            m.lathe([(0.0, 0.0), (0.036, 0.0), (0.036, 0.005), (0.007, 0.012), (0.0055, 0.088), (0.022, 0.104), (0.038, 0.135),
                     (0.041, 0.165), (0.036, 0.2), (0.0, 0.2)], seg=20)
            if drink:
                m.cyl(0.0335, 0.004, at=(0, 0, 0.198), seg=20, paint=drink)
        else:
            m.lathe([(0.0, 0.0), (0.03, 0.0), (0.036, 0.12), (0.0, 0.12)], seg=20)
            if drink:
                m.cyl(0.033, 0.004, at=(0, 0, 0.118), seg=20, paint=drink)
        return self.add(m, at=v3(at), name=kw.pop("name", "glass"), **kw)

    def plate(self, at=(0, 0, 0), r=0.13, **kw):
        """Dinner plate of radius r; `at` is its base (give z = the table top)."""
        return self.add(Mesh().lathe([(r * 0.6, 0), (r, 0.018)], seg=28), at=v3(at), name=kw.pop("name", "plate"), **kw)

    def candle(self, at=(0, 0, 0), h=0.16, power=14.0, color="#ffb45e", t=0.0, shadow=False, **kw):
        """Candle with a gently breathing flame and warm light. Returns the group; .flame, .light.
        shadow=True makes its light cast shadows (costs render time; use it on the hero candle only)."""
        g = self.group("candle", at=v3(at))
        self.add(Mesh().cyl(0.014, h, seg=10).cyl(0.04, 0.012, seg=14), parent=g, name="candle_body", **kw)
        fl = self.add(Mesh().lathe([(0.0, 0), (0.011, 0.012), (0.008, 0.03), (0.0, 0.052)], seg=8), at=(0, 0, h + 0.004),
                      color=color, mat="flat", parent=g, name="flame", glow=2.2, ink=False)
        from .track import flick
        sd = (len(self._nodes) * 0.37) % 10
        fl.flicker(t, 1e6, 0.85, 1.0, 0.9)
        fl.scl.add(lambda tt: np.array([0, 0, 0.14 * flick(tt, 0.8, sd)]), 0, 1e9)
        lt = self.light(at=(0, 0, h + 0.05), color=color, power=power, radius=0.03, parent=g, name="candle_light", shadow=shadow)
        lt.flicker(t, 1e6, 0.88, 1.0, 0.7)
        g.parts.update(flame=fl, light=lt)
        g.flame, g.light = fl, lt
        return g

    def lamp(self, at=(0, 0), kind="pendant", h=2.4, color="#ffd9a0", power=None, on=True, rot=0, shadow=True, **kw):
        """pendant (hangs from h) | floor | desk | street (modern, arm toward +Y) | gas (Victorian post lamp).
        power in watts (default per kind: 260 / 260 / 60 / 1500 / 420). Returns a group with .light and .bulb;
        rot turns the whole lamp. shadow=False for background lamps (saves render time)."""
        _check.choice(kind, LAMP_KINDS, "lamp")
        g = self.group("lamp", at=v3(at), rot=rot)
        m = Mesh()
        r_bulb, scale_b = 0.05, 1.0
        if kind == "pendant":
            m.cyl(0.006, 1.2, at=(0, 0, h), seg=6).lathe([(0.21, h - 0.16), (0.07, h), (0.03, h + 0.03)], seg=20)
            bulb_at, kindl, aim, dflt = (0, 0, h - 0.08), "spot", (0, 0, 0), 260.0
        elif kind == "floor":
            m.cyl(0.16, 0.03, seg=18).cyl(0.014, 1.5, seg=8).lathe([(0.2, 1.42), (0.13, 1.7)], seg=20)
            bulb_at, kindl, aim, dflt = (0, 0, 1.5), "point", None, 260.0
        elif kind == "desk":
            m.cyl(0.08, 0.02, seg=14).cyl(0.01, 0.34, seg=6).lathe([(0.1, 0.3), (0.04, 0.4)], seg=16, at=(0, 0.05, 0), rot=(20, 0, 0))
            bulb_at, kindl, aim, dflt = (0, 0.06, 0.32), "point", None, 60.0
        elif kind == "street":
            h = max(h, 5.0)
            m.cyl(0.07, h, r2=0.045, seg=10).box((0.1, 1.1, 0.07), at=(0, 0.5, h)).box((0.24, 0.5, 0.06), at=(0, 0.95, h - 0.04))
            bulb_at, kindl, aim, dflt = (0, 0.95, h - 0.09), "spot", (0, 0.95, 0), 1500.0
            r_bulb, scale_b = 0.1, (1, 1.6, 0.35)
        elif kind == "gas":
            h = min(max(h, 2.6), 3.4)
            m.lathe([(0.11, 0), (0.07, 0.12), (0.045, 0.5), (0.04, h - 0.42), (0.06, h - 0.4), (0.03, h - 0.36)], seg=12)
            m.box((0.5, 0.03, 0.03), at=(0, 0, h - 0.52))
            for sx in (-1, 1):
                for sy in (-1, 1):
                    m.tube([(sx * 0.07, sy * 0.07, h - 0.36), (sx * 0.12, sy * 0.12, h - 0.06)], r=0.008, seg=5)
            m.lathe([(0.15, h - 0.06), (0.05, h + 0.04), (0.015, h + 0.07), (0.0, h + 0.13)], seg=4)
            bulb_at, kindl, aim, dflt = (0, 0, h - 0.2), "point", None, 420.0
            r_bulb, scale_b = 0.07, (1, 1, 1.5)
        else:
            raise ValueError("lamp kind: pendant floor desk street gas")
        power = dflt if power is None else power
        self.add(m, parent=g, name="lamp_body", **kw)
        bulb = self.add(Mesh().sphere(r_bulb, at=bulb_at, scale=scale_b, seg=12), color=color, mat="flat", parent=g, name="bulb",
                        glow=2.0 if on else 0.0, ink=False)
        lt = self.light(at=bulb_at, color=color, power=power if on else 0.0, kind=kindl, radius=0.08, angle=130 if kind == "pendant" else 110,
                        blend=0.7, aim=aim, parent=g, name="lamp_light", shadow=shadow)
        g.parts.update(bulb=bulb, light=lt)
        g.bulb, g.light = bulb, lt
        return g

    def door(self, at=(0, 0), w=0.9, h=2.05, rot=0, frame=True, depth=0.19, **kw):
        """Hinged door (hinge on its -X edge). .open(t, dur, angle) swings it.
        depth = how deep the frame is: 2.5 cm proud of a default 14 cm wall on each side (a frame exactly as deep as its
        wall would lie in the wall's own planes and flicker against it); give a thicker wall a deeper frame."""
        g = self.group("door", at=v3(at), rot=rot)
        if frame:
            m = Mesh().box((0.07, depth, h + 0.07), at=(-w / 2 - 0.035, 0, 0), bottom=True).box((0.07, depth, h + 0.07), at=(w / 2 + 0.035, 0, 0), bottom=True)
            m.box((w + 0.14, depth, 0.075), at=(0, 0, h + 0.0325))          # (its underside 5 mm below a lintel at h)
            self.add(m, parent=g, name="door_frame", **kw)
        leaf = self.add(Mesh().box((w, 0.045, h), at=(w / 2, 0, 0), bottom=True).sphere(0.03, at=(w - 0.09, -0.05, 1.0), seg=8),
                        at=(-w / 2, 0, 0), parent=g, name="door_leaf", **kw)
        g.parts["leaf"] = leaf
        g.leaf = leaf

        def open_(t=0.0, dur=0.7, angle=95.0):
            leaf.rotate(angle, t, dur, "inout")
            return g
        g.open = open_
        return g

    # ================================================================== architecture
    def room(self, size=(6, 5), h=2.7, at=(0, 0), walls="nw", th=0.14, doors=(), windows=(), floor=None, rot=0, **kw):
        """Cut-away room centred on `at`. walls: any of n e s w (north = +Y) -- leave out the sides facing the camera.
        doors / windows: [(side, offset_from_wall_centre, width)], e.g. doors=[("n", -1.2, 0.9)].
        floor: colour for a floor slab (None = use the scene ground). Returns Node (.w, .d, .h)."""
        w, d = size
        for side in list(walls) + [o[0] for o in list(doors) + list(windows)]:
            if side not in ROOM_SIDES:
                raise _check.UnknownName(f"room(walls={walls!r}, doors={list(doors)!r}, windows={list(windows)!r}): unknown side {side!r}. "
                                     f"Sides: n e s w (north = +Y); walls='nw' builds the north and west walls")
        m = Mesh()
        ends = {"n": ((-w / 2, d / 2), (w / 2, d / 2)), "s": ((-w / 2, -d / 2), (w / 2, -d / 2)),
                "w": ((-w / 2, -d / 2), (-w / 2, d / 2)), "e": ((w / 2, -d / 2), (w / 2, d / 2))}
        for side in walls:
            a, b = ends[side]
            L = w if side in "ns" else d
            ops = [(L / 2 + o, ww, 0.0, 2.05) for sd, o, ww in doors if sd == side]
            ops += [(L / 2 + o, ww, 0.95, 2.1) for sd, o, ww in windows if sd == side]
            ext = th / 2
            a2 = (a[0] - ext, a[1]) if side in "ns" else (a[0], a[1] - ext)
            b2 = (b[0] + ext, b[1]) if side in "ns" else (b[0], b[1] + ext)
            ops = [(c + ext, ww, z0, z1) for c, ww, z0, z1 in ops]
            _wall(m, a2, b2, h, th, ops)
        if floor is not None:
            m.box((w + th, d + th, 0.04), at=(0, 0, 0.0), paint=floor)
        n = self.add(m, at=v3(at), rot=rot, name=kw.pop("name", "room"), **kw)
        n.w, n.d, n.h = w, d, h
        return n

    def wall(self, a, b, h=2.7, th=0.14, openings=(), **kw):
        """Free-standing wall from a to b. openings = [(distance_along, width, bottom, top)]."""
        return self.add(_wall(Mesh(), a, b, h, th, openings), name=kw.pop("name", "wall"), **kw)

    def stairs(self, at=(0, 0), steps=10, w=1.2, rise=0.18, run=0.28, rot=0, **kw):
        """Solid flight of steps climbing toward +Y from `at`: steps x rise metres high, steps x run metres long, w wide."""
        m = Mesh()
        for i in range(steps):
            m.box((w, run, rise * (i + 1)), at=(0, i * run + run / 2, 0), bottom=True)
        return self.add(m, at=v3(at), rot=rot, name=kw.pop("name", "stairs"), **kw)

    def fence(self, pts, h=1.0, gap=0.16, **kw):
        """Picket fence along a polyline of (x, y) points, `h` metres high, one picket every `gap` metres, with two rails."""
        m = Mesh()
        pts = [v3(p) for p in pts]
        for a, b in zip(pts[:-1], pts[1:]):
            L = float(np.linalg.norm(b - a))
            n = max(int(L / gap), 1)
            yaw = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            for i in range(n + 1):
                p = a + (b - a) * i / n
                m.box((0.05, 0.02, h), at=(p[0], p[1], 0), rot=(0, 0, yaw), bottom=True)
            c = (a + b) / 2
            for z in (h * 0.3, h * 0.8):
                m.box((L, 0.03, 0.05), at=(c[0], c[1], z), rot=(0, 0, yaw))
        return self.add(m, name=kw.pop("name", "fence"), **kw)

    def _building_mesh(self, m, x, y, w, d, h, rng, lit=0.0, win="#3b3b3b", lit_color="#ffd27a", floor_h=3.2, roof=True, yaw=0.0, style="grid"):
        b = Mesh()
        b.box((w, d, h), bottom=True)
        if roof:
            b.box((w + 0.25, d + 0.25, 0.35), at=(0, 0, h), bottom=True)
            if rng.random() < 0.6 and min(w, d) > 6:
                b.box((w * rng.uniform(0.2, 0.4), d * rng.uniform(0.2, 0.4), rng.uniform(1.2, 2.6)),
                      at=(rng.uniform(-w / 5, w / 5), rng.uniform(-d / 5, d / 5), h + 0.35), bottom=True)
        if style != "plain":
            floors = max(int((h - 1.5) / floor_h), 1)
            for (L, nx, ny, ox, oy, ang) in ((w, 0, -1, 0, -d / 2, 0), (w, 0, 1, 0, d / 2, 180), (d, -1, 0, -w / 2, 0, -90), (d, 1, 0, w / 2, 0, 90)):
                cols = max(int(L / 2.4), 1)
                ww, wh = L / cols * 0.56, floor_h * 0.5
                for f in range(floors):
                    z = 1.9 + f * floor_h if floors > 1 else h * 0.5
                    if z + wh / 2 > h - 0.4:
                        continue
                    for c in range(cols):
                        s = -L / 2 + (c + 0.5) * L / cols
                        on = rng.random() < lit
                        px, py = ox + (-ny) * s * (1 if ny else 0) + nx * 0.05, oy + nx * s * (1 if nx else 0) + ny * 0.05
                        if ny:
                            px = ox + s
                        if nx:
                            py = oy + s
                        b.plane((ww, wh), at=(px, py, z), rot=(90, 0, ang), paint=lit_color if on else win, emit=1.0 if on else 0.0)
        m.add(b, at=(x, y, 0), rot=(0, 0, yaw))

    def building(self, at=(0, 0), size=(12, 10), h=24.0, rot=0, lit=0.0, style="grid", seed=0, **kw):
        """Office/apartment block with a window grid. lit = fraction of windows glowing (night scenes)."""
        m = Mesh()
        self._building_mesh(m, 0, 0, size[0], size[1], h, np.random.default_rng(seed), lit=lit, style=style)
        n = self.add(m, at=v3(at), rot=rot, name=kw.pop("name", "building"), **kw)
        n.h = h
        n.anchors["top"] = (0, 0, h)
        return n

    def city(self, blocks=(5, 5), block=26.0, street=10.0, heights=(8, 46), at=(0, 0), lit=0.0, clear=None, seed=1,
             density=0.92, tall_center=True, **kw):
        """Grid of city blocks merged into one object. clear = (x0, y0, x1, y1) keeps an area empty.
        Streets run along both axes between blocks; block centres are at multiples of (block + street)."""
        rng = np.random.default_rng(seed)
        m = Mesh()
        nx, ny = blocks
        pitch = block + street
        for i in range(nx):
            for j in range(ny):
                cx, cy = (i - (nx - 1) / 2) * pitch, (j - (ny - 1) / 2) * pitch
                split = rng.integers(1, 3), rng.integers(1, 3)
                for a in range(split[0]):
                    for b in range(split[1]):
                        if rng.random() > density:
                            continue
                        w, d = block / split[0] - 1.0, block / split[1] - 1.0
                        x, y = cx - block / 2 + (a + 0.5) * block / split[0], cy - block / 2 + (b + 0.5) * block / split[1]
                        if clear and clear[0] < x + at[0] < clear[2] and clear[1] < y + at[1] < clear[3]:
                            continue
                        k = 1.0
                        if tall_center:
                            k = 1.0 - 0.55 * min(1.0, math.hypot(x, y) / (max(nx, ny) * pitch * 0.5))
                        h = heights[0] + (heights[1] - heights[0]) * rng.random() ** 1.6 * k
                        self._building_mesh(m, x, y, w * rng.uniform(0.75, 1.0), d * rng.uniform(0.75, 1.0), h, rng, lit=lit)
        n = self.add(m, at=v3(at), name=kw.pop("name", "city"), **kw)
        n.pitch = pitch
        return n

    def road(self, pts, w=7.0, color="#1b1b1b", dashes=True, mat="clay", **kw):
        """Flat asphalt strip through points with a dashed centre line. Lit by default (takes headlight / lamp pools);
        mat="gloss" for a wet look."""
        from .xform import Path as _P
        p = _P([v3(q) for q in pts], smooth=len(pts) > 2)
        m = Mesh()
        ring = []
        for i, q in enumerate(p.pts):
            d = norm(p.pts[min(i + 1, len(p.pts) - 1)] - p.pts[max(i - 1, 0)])
            u = np.array([-d[1], d[0], 0.0])
            ring.append((q + u * w / 2, q - u * w / 2))
        verts = [c for pair in ring for c in pair]
        m._add(verts, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(ring) - 1)])
        r = self.add(m, at=(0, 0, 0.012), color=color, mat=mat, name="road", ink=False, shadow=False, **kw)
        r.length, r.path = p.length, p
        if dashes:
            self.path([(q[0], q[1], 0.03) for q in pts], width=0.16, color="#8f8f8f", flat=True, smooth=len(pts) > 2,
                      dash=max(int(p.length / 6), 1), name="road_dash", glow=0.4)
        return r

    # ================================================================== vehicles
    def car(self, at=(0, 0), rot=0, kind="sedan", lights=False, light_power=900.0, **kw):
        """sedan | van | truck | police | taxi | hatch | suv | pickup. lights=True adds real headlight beams. Front is +Y,
        wheels on z = 0. Real proportions (each kind's builder names its class): sedan / police / taxi = compact saloon
        (Corolla / Civic class, 4.4 m; police 4.5 m), hatch = Golf class, suv = RAV4 class, pickup = Hilux double cab,
        van = Transit Custom class panel van (1.97 m tall), truck = 7.5 t cab-over box truck (Isuzu N class).
        Glass, lamps and shut lines are decals; identical cars in a scene share one mesh."""
        L, W, H = CAR_KINDS[_check.choice(kind, CAR_KINDS, "car")]
        n = self._shared(("car", kind), lambda: _car_mesh(kind), at=v3(at), rot=rot, name=kw.pop("name", "car"), **kw)
        n.length = L
        n.anchors.update(front=(0, L / 2, 0.6), rear=(0, -L / 2, 0.6), roof=(0, -L * 0.05, 0.3 + H + 0.5), center=(0, 0, 0.7))
        if kind == "police":                                  # alternating red / blue beacon
            for sx, col, ph in ((-0.25, "#ff2a1a", 0.0), (0.25, "#2f7bff", 0.22)):
                bar = self.add(Mesh().box((0.42, 0.2, 0.11)), at=(sx, -L * 0.05, 0.3 + H + 0.56), color=col, mat="flat", parent=n,
                               name="beacon", glow=2.5, ink=False, shadow=False).blink(t=ph, on=0.22, off=0.22)
                self.light(at=(sx, -L * 0.05, 0.3 + H + 0.75), color=col, power=350.0, radius=0.1, parent=n, shadow=False,
                           name="beacon_light").blink(t=ph, on=0.22, off=0.22)
        if lights:
            n.beams = [self.light(at=(x, L / 2, 0.66), color="#fff0c8", power=light_power, kind="spot", angle=70, blend=0.6,
                                  aim=(x, L / 2 + 8, 0.2), parent=n, name="headlight", shadow=False) for x in (-W * 0.33, W * 0.33)]
        return n

    def airliner(self, at=(0, 0, 0), rot=0, scale=1.0, kind="narrow", length=None, span=None, engines=None, **kw):
        """Passenger jet in flight (gear up), nose toward +Y, origin at the centre of the fuselage axis.
        kind = "narrow" (default: A320 class, 38 m long, 34.4 m span, 2 engines) | "wide" (A330-300 class: 63.7 m,
        60.3 m) | "jumbo" (747-400 class: 70.7 m, 64.4 m, upper deck, 4 engines) | "regional" (E175 class: 31.7 m,
        26.0 m). length= / span= (m) override the class's fuselage length / wingspan, engines=2|4.
        Anchors: nose tail engine_l engine_r (the inner pair; 4 engines: also engine_l2 engine_r2) wing_l wing_r."""
        _check.choice(kind, AIRLINER_KINDS, "airliner")
        if engines not in (None, 2, 4):
            raise ValueError(f"airliner(engines={engines!r}): give 2 or 4")
        m, g = _cached(("airliner+info", kind, length, span, engines), lambda: _airliner_mesh(kind, length, span, engines))
        n = self._shared(("airliner", kind, length, span, engines), lambda: m, at=v3(at), rot=rot, scale=scale,
                         name=kw.pop("name", "airliner"), **kw)
        L2, b, d = (length or AIRLINER_KINDS[kind]["L"]) / 2, g["b"], g["d"]
        if kind == "narrow" and length is None and span is None and engines in (None, 2):
            n.anchors.update(nose=(0, 19, 0), tail=(0, -19, 2), engine_l=(-6, 2, -1.7), engine_r=(6, 2, -1.7), wing_l=(-17, -6.5, 0.25),
                             wing_r=(17, -6.5, 0.25))
        else:
            tip = (b - 0.2, g["y_le"] - b * g["tl"] - 0.045 * b, g["z_root"] + b * g["td"])
            n.anchors.update(nose=(0, L2, 0), tail=(0, -L2, 0.5 * d), wing_l=(-tip[0], tip[1], tip[2]), wing_r=tip)
            for i, (xe, ye, ze) in enumerate(g["eng"]):
                sfx = "" if i == 0 else str(i + 1)
                n.anchors.update({"engine_l" + sfx: (-xe, ye, ze), "engine_r" + sfx: (xe, ye, ze)})
        return n

    def cabin(self, rows=6, at=(0, 0), layout=(3, 3), pitch=0.86, walls="left", rot=0, aisle=0.62, **kw):
        """Airliner cabin interior: seat rows facing +Y, aisle down the middle, floor, optional side wall(s)
        with windows and overhead bins. walls: 'left', 'right', 'both', ''. Returns a Node with
        .seat(row, col) -> world (x, y) for s.person(...).sit(seat=cabin.seat_h); col 0 is the far-left seat."""
        sw = 0.5
        nl, nr = layout
        xs = [-(aisle / 2 + sw * (nl - i - 0.5)) for i in range(nl)] + [aisle / 2 + sw * (i + 0.5) for i in range(nr)]
        seat = Mesh()
        seat.box((sw - 0.05, 0.47, 0.14), at=(0, 0.0, 0.39), bevel=0.03).box((sw - 0.06, 0.1, 0.74), at=(0, -0.27, 0.8), rot=(-9, 0, 0), bevel=0.028)
        seat.box((sw - 0.16, 0.07, 0.2), at=(0, -0.33, 1.2), rot=(-9, 0, 0), bevel=0.02)
        seat.box((0.045, 0.42, 0.05), at=(-sw / 2 + 0.01, -0.02, 0.62), bevel=0.012).box((0.045, 0.42, 0.05), at=(sw / 2 - 0.01, -0.02, 0.62), bevel=0.012)
        seat.box((sw * 0.7, 0.3, 0.3), at=(0, 0.0, 0.0), bottom=True)
        m = Mesh()
        ys = [(r - (rows - 1) / 2) * pitch for r in range(rows)]
        for y in ys:
            for x in xs:
                m.add(seat, at=(x, y, 0))
        width = aisle + sw * (nl + nr) + 0.24
        length = rows * pitch + 0.7
        m.box((width, length, 0.06), at=(0, 0, -0.03))
        sides = CABIN_WALLS[_check.choice(walls, CABIN_WALLS, "cabin", "walls")]
        for sx in sides:
            x = sx * width / 2
            ops = [(length / 2 + y + 0.1, 0.3, 0.95, 1.38) for y in ys]
            _wall(m, (x, -length / 2), (x, length / 2), 2.05, 0.08, ops)
            m.box((0.5, length, 0.36), at=(x - sx * 0.27, 0, 1.86))
        n = self.add(m, at=v3(at), rot=rot, name=kw.pop("name", "cabin"), **kw)
        n.seat_h, n.rows, n.width, n.length = 0.46, rows, width, length
        base, yaw = v3(at), math.radians(rot if isinstance(rot, (int, float)) else rot[2])

        def seat_xy(row, col):
            x, y = xs[col], ys[row] + 0.0
            return (base[0] + x * math.cos(yaw) - y * math.sin(yaw), base[1] + x * math.sin(yaw) + y * math.cos(yaw))
        n.seat = seat_xy
        n.aisle = lambda row: (base[0] - (ys[row]) * math.sin(yaw), base[1] + ys[row] * math.cos(yaw))
        return n

    def helicopter(self, at=(0, 0, 0), rot=0, rotor_rate=1500.0, **kw):
        """Light helicopter (AS350 / Bell 206 class: 10.4 m three-blade rotor, 1.84 m wide cabin, 3.1 m tall), nose +Y,
        origin at the skids. Rotors already spin. Returns group (.body, .rotor, .tail_rotor)."""
        g = self.group("helicopter", at=v3(at), rot=rot)
        body = self.add(_cached(("heli",), _heli_body), parent=g, name="heli_body", **kw)
        rm = Mesh()
        blade = Mesh().wing((0.32, 0.17, 0), span=4.88, chord=0.34, tip_chord=0.3, thickness=0.11, camber=0, tip="flat", steps=2, n=6)
        rm.radial(blade, 3)
        rm.cyl(0.24, 0.16, at=(0, 0, -0.08), seg=12).cyl(0.1, 0.12, at=(0, 0, 0.08), seg=8)
        rotor = self.add(rm, at=(0, 0.1, 3.02), parent=g, name="heli_rotor", **kw).spin(rotor_rate)
        disc = self.add(Mesh().cyl(5.2, 0.01, seg=40), at=(0, 0.1, 3.03), parent=g, name="rotor_disc", mat="fill", color="#9a9a9a", alpha=0.035, ink=False, shadow=False)
        tm = Mesh()                                                   # two-blade tail rotor on its hub, out of the
        tm.box((0.025, 0.13, 1.6), bevel=0.01)                        # fin's gearbox (the hub reaches the fin skin)
        tm.cyl(0.055, 0.2, at=(-0.13, 0, 0), rot=(0, 90, 0), seg=10)
        tail = self.add(tm, at=(0.16, -5.95, 2.45), parent=g, name="heli_tail_rotor", **kw).spin(2400.0, axis="x")
        g.parts.update(body=body, rotor=rotor, tail_rotor=tail, disc=disc)
        g.body, g.rotor, g.tail_rotor = body, rotor, tail
        g.anchors.update(nose=(0, 2.0, 1.5), cabin=(0, 0.4, 1.5), tail=(0, -5.8, 2.2))
        return g

    def boat(self, at=(0, 0), rot=0, length=9.0, kind="fishing", **kw):
        """fishing (inshore trawler: wheelhouse, working aft deck, stern gantry) | ship (general-cargo coaster, beam
        0.17 L - give length ~60-90) | sail (cruising sloop: mast 1.0 L above the deck, fin keel). Built on hull():
        nose +Y, z = 0 is the waterline, the deck is flat at .deck_z (0.055 L) between the bulwarks."""
        _check.choice(kind, BOAT_KINDS, "boat")
        L = float(length)
        m, dk = _cached(("boat+dk", kind, L), lambda: _boat_mesh(kind, L))
        n = self._shared(("boat", kind, L), lambda: m, at=v3(at), rot=rot, name=kw.pop("name", "boat"), **kw)
        B = L * (0.17 if kind == "ship" else 0.3)
        n.length, n.beam, n.deck_z = L, B, dk
        n.anchors.update(bow=(0, L / 2, dk + L * 0.045), deck=(0, 0, dk), foredeck=(0, L * 0.25, dk), aft_deck=(0, -L * 0.38, dk),
                         helm=(0, -L * 0.12, dk + L * 0.1), masthead=(0, L * 0.1, dk + L * 0.3), stern=(0, -L / 2, dk))
        return n

    def rocket(self, at=(0, 0), h=40.0, **kw):
        """Two-stage launcher standing on its engines (Saturn-class proportions: ~11 diameters long, four swept fins,
        five-engine cluster, ogive fairing, roll-pattern markings). .anchors['nozzle'] is where the flame goes."""
        n = self._shared(("rocket", float(h)), lambda: _rocket_mesh(float(h)), at=v3(at), name=kw.pop("name", "rocket"), **kw)
        n.h = h
        n.anchors.update(nozzle=(0, 0, -h * 0.03), tip=(0, 0, h))
        return n

    def train(self, at=(0, 0), cars=3, rot=0, **kw):
        """Passenger train: a locomotive (cab nose toward +Y) and `cars` - 1 coaches, 15.8 m bodies every 16.4 m, the
        first one's centre on `at`, the rest trailing toward -Y; wheels on the rail top at z = 0, roof 4.15 m (UIC gauge
        2.9 m wide, 0.92 m wheels on two-axle bogies, standard gauge). Lit windows, glass doors."""
        def make():
            loco = _cached(("loco",), lambda: _coach(Mesh(), 0.0, loco=True))
            coach = _cached(("coach",), lambda: _coach(Mesh(), 0.0))
            m = Mesh().add(loco)
            for i in range(1, cars):
                m.add(coach, at=(0, -i * 16.4, 0))
            return m
        return self._shared(("train", int(cars)), make, at=v3(at), rot=rot, name=kw.pop("name", "train"), **kw)

    # ================================================================== nature
    @staticmethod
    def _tree_mesh(kind, h, seed):
        rng = np.random.default_rng(seed)
        m = Mesh()
        if kind == "round":
            m.cyl(h * 0.045, h * 0.5, r2=h * 0.03, seg=8)
            for i in range(6):
                a = i * 2.4 + rng.random()
                rr = h * rng.uniform(0.16, 0.26)
                m.rock(rr, at=(h * 0.16 * math.cos(a) * (i > 0), h * 0.16 * math.sin(a) * (i > 0), h * (0.58 + 0.3 * rng.random())), seed=seed * 7 + i, jitter=0.16)
        elif kind == "pine":
            m.cyl(h * 0.035, h * 0.3, seg=8)
            for i in range(4):
                m.cone(h * (0.26 - i * 0.045), h * 0.3, at=(0, 0, h * (0.16 + i * 0.19)), seg=9, smooth=False)
        elif kind == "palm":
            pts = [(h * 0.06 * math.sin(i * 0.5), 0, h * i / 6) for i in range(7)]
            m.tube(pts, r=h * 0.03, r_end=h * 0.02, seg=8)
            top = pts[-1]
            for i in range(8):
                a = i * 45 + rng.uniform(-10, 10)
                c, s_ = math.cos(math.radians(a)), math.sin(math.radians(a))
                L = h * 0.42
                m.add(_slab([(top[0], top[1], top[2]), (top[0] + c * L * 0.5 - s_ * 0.3, top[1] + s_ * L * 0.5 + c * 0.3, top[2] + h * 0.05),
                             (top[0] + c * L, top[1] + s_ * L, top[2] - h * 0.16), (top[0] + c * L * 0.5 + s_ * 0.3, top[1] + s_ * L * 0.5 - c * 0.3, top[2] + h * 0.05)],
                            (0, 0, 1), 0.04))
        elif kind == "bare":
            m.cyl(h * 0.04, h * 0.55, r2=h * 0.025, seg=7)
            for i in range(6):
                a = i * 2.2
                m.tube([(0, 0, h * (0.4 + 0.07 * i)), (h * 0.2 * math.cos(a), h * 0.2 * math.sin(a), h * (0.62 + 0.07 * i)),
                        (h * 0.3 * math.cos(a + 0.4), h * 0.3 * math.sin(a + 0.4), h * (0.8 + 0.05 * i))], r=h * 0.014, r_end=h * 0.004, seg=5)
        else:
            raise ValueError("tree kind: round pine palm bare")
        return m

    def tree(self, at=(0, 0), h=5.0, kind="round", seed=0, **kw):
        """round | pine | palm | bare. Low-poly, one object."""
        _check.choice(kind, TREE_KINDS, "tree")
        return self.add(self._tree_mesh(kind, h, seed), at=v3(at), name=kw.pop("name", "tree"), **kw)

    def forest(self, n=40, area=((-20, -20), (20, 20)), kind="pine", h=(4, 8), avoid=None, seed=3, **kw):
        """Many trees merged into one object. avoid = (x, y, radius) keeps a clearing."""
        _check.choice(kind, TREE_KINDS, "forest")
        rng = np.random.default_rng(seed)
        m = Mesh()
        pm = [self._tree_mesh(kind, 1.0, seed + i) for i in range(4)]
        (x0, y0), (x1, y1) = area
        for i in range(n):
            x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
            if avoid and math.hypot(x - avoid[0], y - avoid[1]) < avoid[2]:
                continue
            z = self.ground_z(x, y) if hasattr(self, "ground_z") else 0.0
            m.add(pm[i % 4], at=(x, y, z), rot=(0, 0, rng.uniform(0, 360)), scale=rng.uniform(*h))
        return self.add(m, name=kw.pop("name", "forest"), **kw)

    def rocks(self, n=8, at=(0, 0), spread=3.0, size=(0.3, 1.0), seed=0, **kw):
        """n boulders scattered within `spread` metres of `at`, radii in `size`, merged into one object."""
        rng = np.random.default_rng(seed)
        m = Mesh()
        for i in range(n):
            r = rng.uniform(*size)
            m.rock(r, at=(rng.uniform(-spread, spread), rng.uniform(-spread, spread), r * 0.3), scale=(1, rng.uniform(0.7, 1.2), rng.uniform(0.5, 0.9)), seed=seed + i)
        return self.add(m, at=v3(at), name=kw.pop("name", "rocks"), **kw)

    def terrain(self, size=(120, 120), res=(72, 72), height=None, at=(0, 0, 0), **kw):
        """Faceted height field. height(x, y) -> z (local coords). Sets s.ground_z for placing things on it."""
        m = Mesh().terrain(size, res, height)
        n = self.add(m, at=v3(at), name=kw.pop("name", "terrain"), ink=kw.pop("ink", False), **kw)
        base = v3(at)
        n.solid = False
        self.ground_z = lambda x, y: base[2] + (height(x - base[0], y - base[1]) if height else 0.0)
        return n

    def mountain(self, at=(0, 0), r=40.0, h=30.0, seed=0, res=64, sharp=1.6, plateau=0.0, **kw):
        """Rocky peak. plateau = radius of a flat summit (for buildings / statues). Sets s.ground_z."""
        sd = seed * 3.7 + 1.3

        def hf(x, y):
            d = math.hypot(x, y) / r
            if d >= 1:
                return 0.0
            p = plateau / r
            base = 1.0 if d < p else (1 - (d - p) / (1 - p)) ** sharp
            a = math.atan2(y, x)
            rough = 1 + 0.22 * noise1(a * 2.0 + d * 5, sd) * min(1, d * 4) + 0.1 * noise1(x * 0.35 + sd, sd + 2) * noise1(y * 0.35, sd + 5)
            return h * base * (rough if d > p else 1.0)
        return self.terrain((2 * r, 2 * r), (res, res), hf, at=at, name=kw.pop("name", "mountain"), **kw)

    def cloud(self, at=(0, 0, 30), size=8.0, seed=0, **kw):
        """One puffy cloud about `size` metres across, centred on `at`."""
        rng = np.random.default_rng(seed)
        m = Mesh()
        for i in range(7):
            m.sphere(size * rng.uniform(0.18, 0.34), at=(size * rng.uniform(-0.5, 0.5), size * rng.uniform(-0.25, 0.25), size * rng.uniform(-0.04, 0.1)),
                     scale=(1.25, 1, 0.72), seg=14)
        kw.setdefault("shadow", False)
        n = self.add(m, at=v3(at), name=kw.pop("name", "cloud"), ink=kw.pop("ink", False), **kw)
        n.solid = False
        return n

    def clouds(self, n=12, area=((-80, -80), (80, 80)), z=(25, 45), size=(8, 18), drift=(1.5, 0, 0), seed=5, **kw):
        """Scattered cloud layer drifting slowly. Returns the list of nodes."""
        rng = np.random.default_rng(seed)
        out = []
        for i in range(n):
            p = (rng.uniform(area[0][0], area[1][0]), rng.uniform(area[0][1], area[1][1]), rng.uniform(*z))
            c = self.cloud(at=p, size=rng.uniform(*size), seed=seed + i, **kw)
            if drift:
                c.move_by(v3(drift) * self.duration, 0, self.duration, "linear")
            out.append(c)
        return out

    def water(self, size=400.0, z=0.0, color="#16222c", speed=0.35, at=(0, 0), waves=0.0, wave_size=14.0, **kw):
        """Glossy rippling water. waves = swell height in metres (0 = calm mirror; 0.6 choppy; 1.5+ storm) - real moving
        geometry within ~120 m of `at`; wave_size = wavelength. Float things on it with node.bob(...) / .wobble(...)."""
        from .geom import plane
        size = max(size) if isinstance(size, (tuple, list)) else size
        if waves > 0:
            m = Mesh().terrain((min(size, 260.0),) * 2, (150, 150), None, smooth=True)
            m.box((size, size, 0.02), at=(0, 0, -waves * 1.2 - 0.05))
        else:
            m = plane((size, size))
        n = self.add(m, at=(at[0], at[1], z), color=color, mat="water", name="water", ink=False, shadow=False, **kw)
        n.prop("phase", 0.0)
        n.props["phase"].add(lambda tt: tt * speed, 0, 1e9)
        n.prop("waves", float(waves)).prop("wave_size", float(wave_size))
        return n

    def sky(self, horizon="#3a2c3c", top=None, glow=None, height=0.42, radius=9000.0):
        """Gradient sky dome: `horizon` colour at eye level blending up to `top` (default = the look's bg) by
        `height` (0-1 of the way to the zenith). glow = a second, brighter band hugging the horizon (sunset):
        a colour, or a number = the horizon colour that many times brighter (glow=2.5 -> a hot horizon line)."""
        import bpy
        from numbers import Real
        from .colors import lin
        from .materials import _new, _mixcol, _math
        glow_lin = None
        if glow is not None and glow is not False:
            if isinstance(glow, Real) and not isinstance(glow, bool):
                if not np.isfinite(glow) or glow < 0:
                    raise ValueError(f"sky(glow={glow!r}): a brightness multiplier must be a number >= 0")
                hl = lin(horizon)
                glow_lin = (hl[0] * glow, hl[1] * glow, hl[2] * glow, hl[3])
            else:
                ok = isinstance(glow, str) or (isinstance(glow, (tuple, list, np.ndarray)) and len(glow) in (3, 4)
                                               and all(isinstance(v, Real) for v in glow))
                if not ok:
                    raise ValueError(f"sky(glow={glow!r}): pass a colour ('#ffb070', (r, g, b)) or a number "
                                     f"(the horizon colour that many times brighter)")
                try:
                    glow_lin = lin(glow)
                except ValueError as e:
                    raise ValueError(f"sky(glow={glow!r}): {e}") from None
        m, nt = _new("umbra_skygrad")
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nrm = nt.nodes.new("ShaderNodeVectorMath"); nrm.operation = "NORMALIZE"
        nt.links.new(geo.outputs["Incoming"], nrm.inputs[0]); nt.links.new(nrm.outputs[0], sep.inputs[0])
        up = _math(nt, "MULTIPLY", sep.outputs[2], -1.0)                     # 0 at the horizon, 1 straight up
        mr = nt.nodes.new("ShaderNodeMapRange"); mr.interpolation_type = "SMOOTHERSTEP"
        nt.links.new(up, mr.inputs[0]); mr.inputs[1].default_value, mr.inputs[2].default_value = -0.04, height
        col = _mixcol(nt, mr.outputs[0], lin(horizon), lin(top or self.look.bg))
        if glow_lin is not None:
            mr2 = nt.nodes.new("ShaderNodeMapRange"); mr2.interpolation_type = "SMOOTHERSTEP"
            nt.links.new(up, mr2.inputs[0]); mr2.inputs[1].default_value, mr2.inputs[2].default_value = -0.03, height * 0.3
            col = _mixcol(nt, mr2.outputs[0], glow_lin, col)
        em = nt.nodes.new("ShaderNodeEmission"); nt.links.new(col, em.inputs["Color"])
        out = nt.nodes.new("ShaderNodeOutputMaterial"); nt.links.new(em.outputs[0], out.inputs[0])
        me = Mesh().sphere(float(radius), seg=48).build("sky")
        me.materials.append(m)
        n = self.add(me, name="sky", shadow=False)
        n.auto_blend = False
        n.obj.visible_shadow = False
        return n

    def sky_disc(self, at=(0, 200, 60), r=14.0, color="#ffd9a0", glow=1.6, **kw):
        """Sun / moon: a glowing disc that always faces the first camera position."""
        from .geom import sphere
        return self.add(sphere(r, seg=32), at=v3(at), color=color, mat="sky", glow=glow, name="sky_disc", ink=False, shadow=False, **kw)

    def stars(self, n=260, r=600.0, seed=2, size=0.6, color="#dfe8ff", up_only=None):
        """Star field on a big dome (one object). up_only=None -> upper hemisphere when the scene has a ground,
        the full sphere when ground = False. size scales the dots."""
        if up_only is None:
            up_only = bool(self.ground)
        rng = np.random.default_rng(seed)
        m = Mesh()
        for i in range(n):
            v = norm(rng.normal(size=3))
            if up_only:
                v[2] = abs(v[2]) * 0.9 + 0.03
                v = norm(v)
            s_ = r * 0.0016 * size * rng.uniform(0.5, 1.6)
            m.rock(s_, at=tuple(v * r), sub=0, jitter=0.0)
        return self.add(m, color=color, mat="sky", name="stars", ink=False, shadow=False, glow=1.4)
