"""Mechanisms: things that stay connected to other things while those move. Thin layers over Node.drive() and
Track functions, loaded only when a scene uses them (nothing here runs for a scene that does not).

    s.cable(trolley.anchor((0, 0, -0.12)), hook.anchor((0, 0, 0.3)), r=0.015)     # stays stretched between the two
    wheel.roll(0.3)                       # turns by the distance its vehicle actually covers (reversing rolls back)
    lamp.aim(car)                         # keeps pointing at it;   tag.attach(car, offset=(0, 0, 2.2))
    cart.distance(t), cart.speed(t)       # odometer (m) and speed (m/s) for your own maths
"""
import math
import numpy as np
from .xform import norm, euler

DT = 1.0 / 120.0                # sampling step of the odometers (the bake reads them at frame times, interpolated)


def target_fn(x):
    """point | Node | anchor | function t -> point  ->  function t -> np.array(3)."""
    from .camera import _target
    return _target(x)


def node_of(x):
    """The Node behind a target (a Node, or an anchor made by node.anchor(...)), else None."""
    if hasattr(x, "matrix") and hasattr(x, "world"):
        return x
    return getattr(x, "node", None)


def _sig(n):
    """Changes whenever an animation call is added anywhere on n or above it (cached samples are then redone)."""
    out = []
    while n is not None:
        for tr in (n.pos, n.rot, n.scl):
            out.append((id(tr), len(getattr(tr, "segs", ())), len(getattr(tr, "adds", ()))))
        n = n.parent
    return tuple(out)


def grid(scene):
    T = float(scene.duration) + 1.0
    return np.arange(0.0, T + DT * 0.5, DT)


def _rot_base(n, t):
    """n's own rotation without additive layers (and so without a roll() riding on it)."""
    tr = n.rot
    f = getattr(tr, "_umbra_base", None)
    if f is not None:
        return np.asarray(f(t), dtype=float)
    if hasattr(tr, "base"):
        return tr.base(t)
    return np.asarray(tr.at(t), dtype=float)


def parent_matrix(n, t):
    return n.parent.matrix(t) if n.parent is not None else np.eye(4)


def samples(n):
    """n's world matrices on the sampling grid, cached until its motion changes (shared by the wheels of one cart)."""
    sig = _sig(n)
    c = n.__dict__.get("_msamp")
    if c is None or c[0] != sig:
        c = n._msamp = (sig, np.array([n.matrix(float(t)) for t in grid(n.scene)]))
    return c[1]


def origin(n, t):
    """World position of n's origin, worked out without n's own rotation (so it may be used inside n's rotation)."""
    m = parent_matrix(n, t)
    return m[:3, :3] @ np.asarray(n.pos.at(t), dtype=float) + m[:3, 3]


def odometer(n):
    """(ts, travelled, signed) for node n on the scene's sampling grid, cached until n's motion changes.
    signed counts travel against n's own +Y (backing up) as negative."""
    sig = _sig(n)
    od = n.__dict__.get("_odo")
    if od is not None and od[0] == sig:
        return od[1:]
    ts = grid(n.scene)
    M = samples(n)
    P, Y = M[:, :3, 3], M[:, :3, 1]
    step = np.diff(P, axis=0)
    ds = np.linalg.norm(step, axis=1)
    fwd = 0.5 * (Y[1:] + Y[:-1])
    sgn = np.where(np.einsum("ij,ij->i", step, fwd) < -1e-12, -1.0, 1.0)
    cum = np.concatenate([[0.0], np.cumsum(ds)])
    cums = np.concatenate([[0.0], np.cumsum(ds * sgn)])
    n._odo = (sig, ts, cum, cums)
    return ts, cum, cums


def roll_table(n, radius, axis, by):
    """Rolling angle (degrees, about n's local `axis`) on the sampling grid."""
    i = "xyz".index(axis)
    ts = grid(n.scene)
    if by is not None and callable(by) and not hasattr(by, "matrix"):
        d = np.array([float(by(float(t))) for t in ts])
        return ts, -np.degrees(d / radius)
    if by is not None:
        _, _, cums = odometer(by)
        return ts, -np.degrees(cums / radius)
    e = np.zeros(4)
    e[i] = 1.0
    PM = samples(n.parent) if n.parent is not None else np.repeat(np.eye(4)[None], len(ts), axis=0)
    P, A = [], []
    for m, t in zip(PM, ts):
        t = float(t)
        P.append(m[:3, :3] @ np.asarray(n.pos.at(t), dtype=float) + m[:3, 3])
        A.append(m[:3, :3] @ (euler(_rot_base(n, t)) @ e)[:3])
    P, A, U = np.array(P), np.array(A), PM[:, :3, 2]
    model = getattr(n, "model", None)                   # a part of an imported model: its parents are the file's own
    if model is not None:                               # empties, turned any way - the floor is under the MODEL
        U = samples(model)[:, :3, 2]
    A = A / np.maximum(np.linalg.norm(A, axis=1, keepdims=True), 1e-12)
    U = U / np.maximum(np.linalg.norm(U, axis=1, keepdims=True), 1e-12)
    am, um = 0.5 * (A[1:] + A[:-1]), 0.5 * (U[1:] + U[:-1])
    # no slip on the surface below (the vehicle's own floor direction): the axle turns by v . (axle x up) / r
    dth = np.einsum("ij,ij->i", np.diff(P, axis=0), np.cross(am, um)) / radius
    return ts, np.degrees(np.concatenate([[0.0], np.cumsum(dth)]))


def aim_euler(d, axis):
    """(pitch, roll, yaw) degrees that turn local `axis` ("+y", "-z", ...) to point along d (parent space)."""
    d = norm(d)
    if axis[0] == "-":
        d = -d
    ax = axis[-1]
    h = math.hypot(d[0], d[1])
    e = math.degrees(math.atan2(d[2], h))
    yaw = math.degrees(math.atan2(-d[0], d[1])) if h > 1e-9 else 0.0
    if ax == "y":
        return np.array([e, 0.0, yaw])
    if ax == "z":
        return np.array([e - 90.0, 0.0, yaw])
    if ax == "x":
        return np.array([0.0, -e, yaw + 90.0])
    raise ValueError("aim axis: '+x' '-x' '+y' '-y' '+z' '-z'")


def wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def cable(s, a, b, r=0.01, sag=0.0, color=None, mat=None, segments=None, seg=8, name="cable", solid=None, glow=None,
          ink=None):
    """Scene.cable (the documentation is on Scene.cable in scene.py)."""
    from .geom import Mesh
    A, B = target_fn(a), target_fn(b)
    memo = {}

    def ends(t):
        v = memo.get(t)
        if v is None:
            v = (np.asarray(A(t), dtype=float), np.asarray(B(t), dtype=float))
            if getattr(s, "_prepared", False):               # remember only once the film is final (build-time peeks
                if len(memo) > 20000:                         # may be made before all the motion is declared)
                    memo.clear()
                memo[t] = v
        return v
    n = max(1, int(segments or 10)) if sag > 0 else 1

    def point(t, u):
        p, q = ends(t)
        return p + (q - p) * u - np.array([0.0, 0.0, 4.0 * float(sag) * u * (1.0 - u)])
    try:
        L0 = float(np.linalg.norm(ends(0.0)[1] - ends(0.0)[0]))
    except Exception:
        L0 = 1.0
    Lm = max(L0 / n, 0.05)               # the mesh is built this long, so its scale stays near 1 (outline ends stay thin)
    if solid is None:                    # ropes and cables are not obstacles; a rod / ram 6 cm and thicker is
        solid = r >= 0.03
    kw = dict(color=color, mat=mat, solid=solid, glow=glow, ink=ink)
    holder = s.group(name, tint=True) if n > 1 else None
    pieces = []
    for k in range(n):
        u0, u1 = k / n, (k + 1) / n
        e0 = r if k > 0 else 0.0                              # pieces overlap a little at the joints, not at the ends
        e1 = r if k < n - 1 else 0.0

        def pos(t, u0=u0, u1=u1, e0=e0):
            p, q = point(t, u0), point(t, u1)
            return p - norm(q - p) * e0

        def rot(t, u0=u0, u1=u1):
            return aim_euler(point(t, u1) - point(t, u0), "+z")

        def scl(t, u0=u0, u1=u1, e0=e0, e1=e1):
            L = float(np.linalg.norm(point(t, u1) - point(t, u0))) + e0 + e1
            return (1.0, 1.0, max(L, 1e-4) / Lm)
        piece = s.add(Mesh().cyl(r, Lm, seg=seg), name=name if n == 1 else f"{name}_{k}", parent=holder, **kw)
        piece.drive(pos=pos, rot=rot, scale=scl)
        pieces.append(piece)
    out = pieces[0] if n == 1 else holder
    if holder is not None:
        holder.parts.update({str(k): p for k, p in enumerate(pieces)})
    tied = []                                                  # what it is tied to (and that thing's own parts)
    for x in (a, b):
        nd = node_of(x)
        while nd is not None:
            tied.append(nd)
            tied.extend(nd.children)
            nd = nd.parent
    for p in pieces:
        p.allow(*tied)
    out.pieces = pieces
    out.ends = ends
    out.tied = (node_of(a), node_of(b))                        # what each end is tied to (None: a point / a function)
    out._cable_r = float(r)
    for p in pieces + ([holder] if holder is not None else []):
        p._cable = out                                         # (the checks: a cable is something a thing may hang from)
    out.length = lambda t: float(np.linalg.norm(ends(t)[1] - ends(t)[0]))
    return out
