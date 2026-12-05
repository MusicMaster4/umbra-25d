"""2D outline helpers and the maths behind Mesh.body / wing / hull / slab (plain Python + math, no Blender).

    from umbra import *
    side = curve([(-2.1, .35), (-2.2, .8, "corner"), (-1.2, 1.0), (.6, 1.45), (1.9, .9, "corner"), (2.1, .35, "corner")],
                 closed=True)                           # a smooth closed outline; "corner" points stay sharp
    side = notch(side, (-1.3, .32), .36)                # wheel arch cut into the bottom edge
    plan = fillet([(-1, -2), (1, -2), (1, 2), (-1, 2)], .3)   # a rectangle with rounded corners
    half = arc_pts((0, 0), 1.0, -90, 90, 16)            # points on a circle (degrees, 0 = +x, counter-clockwise)
    body = mirror_pts([(0, 0), (.4, .1), (.5, 1), (0, 1.2)], "x")   # draw one half, get the whole outline

Every function takes and returns plain lists of tuples, so they chain and feed extrude / slab / prism / lathe / tube.
"""
import math

_MARKS = ("corner", "sharp")


# ---------------------------------------------------------------------------------------------------- small vector maths
def _pts(points, what):
    """[(x, y[, z...][, "corner"]), ...] -> (list of float tuples, list of corner flags)."""
    out, marks = [], []
    dim = None
    for i, p in enumerate(points):
        p = tuple(p)
        mark = False
        if p and isinstance(p[-1], str):
            if p[-1] not in _MARKS:
                raise ValueError(f"{what}: point {i} {p!r}: the only mark a point may carry is \"corner\" (keeps it sharp)")
            mark, p = True, p[:-1]
        try:
            q = tuple(float(c) for c in p)
        except (TypeError, ValueError):
            raise ValueError(f"{what}: point {i} {p!r} is not a point - give (x, y) or (x, y, \"corner\")") from None
        if dim is None:
            dim = len(q)
        if len(q) != dim or dim < 2:
            raise ValueError(f"{what}: point {i} {p!r}: every point needs the same number of coordinates (2 or 3)")
        out.append(q)
        marks.append(mark)
    return out, marks


def _sub(a, b): return tuple(x - y for x, y in zip(a, b))
def _add(a, b): return tuple(x + y for x, y in zip(a, b))
def _mul(a, k): return tuple(x * k for x in a)
def _len(a): return math.sqrt(sum(x * x for x in a))
def _dist(a, b): return _len(_sub(a, b))


def area2(poly):
    """Twice the signed area of a 2D polygon (> 0 = counter-clockwise)."""
    n = len(poly)
    return sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))


def dedup(poly, eps=1e-7, closed=True):
    out = []
    for p in poly:
        if not out or _dist(p, out[-1]) > eps:
            out.append(tuple(p))
    if closed and len(out) > 2 and _dist(out[0], out[-1]) <= eps:
        out.pop()
    return out


def oriented(poly, ccw=True):
    p = list(poly)
    return p if (area2(p) > 0) == ccw else p[::-1]


def _mitre(poly, i):
    """(unit mitre direction to the left, 1 / mitre length factor) at vertex i of a closed polygon."""
    n = len(poly)
    a, b, c = poly[i - 1], poly[i], poly[(i + 1) % n]
    e0, e1 = _sub(b, a), _sub(c, b)
    l0, l1 = _len(e0) or 1.0, _len(e1) or 1.0
    n0 = (-e0[1] / l0, e0[0] / l0)
    n1 = (-e1[1] / l1, e1[0] / l1)
    m = (n0[0] + n1[0], n0[1] + n1[1])
    lm = _len(m)
    if lm < 1e-9:
        return n0, 1.0
    m = (m[0] / lm, m[1] / lm)
    return m, max(m[0] * n0[0] + m[1] * n0[1], 0.25)


def inset_limits(loops, share=0.45):
    """Per vertex of each loop: the largest inset (offset_left distance) that keeps the vertex within `share` of
    the free distance in front of it - a ray along its mitre to the nearest other edge of any loop. Thin parts of an
    outline (a fender between wheel arch and bonnet) then shrink less instead of folding over."""
    edges = [(lp[i], lp[(i + 1) % len(lp)], li, i) for li, lp in enumerate(loops) for i in range(len(lp))]
    out = []
    for li, lp in enumerate(loops):
        n = len(lp)
        lim = []
        for i in range(n):
            (mx, my), cosh = _mitre(lp, i)
            px, py = lp[i]
            best = float("inf")
            for a, b, lj, j in edges:
                if lj == li and (j == i or (j + 1) % n == i):
                    continue
                ex, ey = b[0] - a[0], b[1] - a[1]
                den = mx * ey - my * ex
                if abs(den) < 1e-15:
                    continue
                t = ((a[0] - px) * ey - (a[1] - py) * ex) / den
                u = ((a[0] - px) * my - (a[1] - py) * mx) / den
                if t > 1e-9 and -1e-9 <= u <= 1 + 1e-9:
                    best = min(best, t)
            lim.append(share * best * cosh)
        out.append(lim)
    return out


def tighten_limits(loops, limits, keep=0.25):
    """Inset limits (from inset_limits) lowered so no edge of an inset loop turns round: where the mitres of an
    edge's two ends converge (a tight convex bend - the tip of a horn traced with many points), an inset past the
    bend's radius reverses the edge and the loop folds over itself. Each edge keeps >= `keep` of its length."""
    out = []
    for lp, lim in zip(loops, limits):
        n = len(lp)
        lim = list(lim)
        v = []
        for i in range(n):
            (mx, my), cosh = _mitre(lp, i)
            v.append((mx / cosh, my / cosh))
        for i in range(n):
            j = (i + 1) % n
            e = _sub(lp[j], lp[i])
            s = (v[j][0] - v[i][0]) * e[0] + (v[j][1] - v[i][1]) * e[1]
            if s < 0:
                dmax = (1.0 - keep) * (e[0] * e[0] + e[1] * e[1]) / -s
                lim[i] = min(lim[i], dmax)
                lim[j] = min(lim[j], dmax)
        out.append(lim)
    return out


def offset_left(poly, d):
    """Move every vertex of a closed 2D polygon by `d` (one number, or one per vertex) to the LEFT of the direction of
    travel, mitred at the corners (a counter-clockwise outline shrinks for d > 0; a clockwise hole grows). Mitres are
    capped at 4 d."""
    n = len(poly)
    if n < 3 or (not isinstance(d, (list, tuple)) and d == 0):
        return [tuple(p) for p in poly]
    ds = list(d) if isinstance(d, (list, tuple)) else [d] * n
    out = []
    for i in range(n):
        d = ds[i]
        a, b, c = poly[i - 1], poly[i], poly[(i + 1) % n]
        e0, e1 = _sub(b, a), _sub(c, b)
        l0, l1 = _len(e0) or 1.0, _len(e1) or 1.0
        n0 = (-e0[1] / l0, e0[0] / l0)
        n1 = (-e1[1] / l1, e1[0] / l1)
        m = (n0[0] + n1[0], n0[1] + n1[1])
        lm = _len(m)
        if lm < 1e-9:
            out.append((b[0] + n0[0] * d, b[1] + n0[1] * d))
            continue
        m = (m[0] / lm, m[1] / lm)
        cosh = max(m[0] * n0[0] + m[1] * n0[1], 0.25)
        out.append((b[0] + m[0] * d / cosh, b[1] + m[1] * d / cosh))
    return out


def inside(pt, poly):
    """Point-in-polygon (even-odd) for a 2D polygon."""
    x, y = pt
    n, c = len(poly), False
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            c = not c
    return c


# ---------------------------------------------------------------------------------------------------- 1D interpolation
def pchip(xs, ys, xq, d0=None, d1=None):
    """Monotone cubic (Fritsch-Carlson) through (xs, ys) evaluated at xq: smooth, never overshoots the data (a body
    never bulges past its widest section, a tip never dips below zero). d0 / d1 force the end slopes."""
    n = len(xs)
    if n == 1:
        return [ys[0] for _ in xq]
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    dl = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    if n == 2:
        m = [dl[0], dl[0]]
    else:
        m = [0.0] * n
        for i in range(1, n - 1):
            if dl[i - 1] * dl[i] <= 0:
                m[i] = 0.0
            else:
                w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
                m[i] = (w1 + w2) / (w1 / dl[i - 1] + w2 / dl[i])

        def end(h0, h1, d0_, d1_):
            v = ((2 * h0 + h1) * d0_ - h0 * d1_) / (h0 + h1)
            if v * d0_ <= 0:
                return 0.0
            if d0_ * d1_ <= 0 and abs(v) > abs(3 * d0_):
                return 3 * d0_
            return v
        m[0] = end(h[0], h[1], dl[0], dl[1])
        m[-1] = end(h[-1], h[-2], dl[-1], dl[-2])
    if d0 is not None:
        m[0] = d0
    if d1 is not None:
        m[-1] = d1
    out, k = [], 0
    for x in xq:
        while k < n - 2 and x > xs[k + 1]:
            k += 1
        t = (x - xs[k]) / h[k] if h[k] else 0.0
        t = min(max(t, 0.0), 1.0)
        t2, t3 = t * t, t * t * t
        out.append((2 * t3 - 3 * t2 + 1) * ys[k] + (t3 - 2 * t2 + t) * h[k] * m[k]
                   + (-2 * t3 + 3 * t2) * ys[k + 1] + (t3 - t2) * h[k] * m[k + 1])
    return out


# ---------------------------------------------------------------------------------------------------- outline helpers
def _cr_piece(pts, counts):
    """Centripetal Catmull-Rom through pts (open, end tangents by reflection); counts[i] samples in span i
    (start point included, end point excluded). Returns the samples plus the last point."""
    n = len(pts)
    if n == 2:
        a, b = pts
        return [_add(a, _mul(_sub(b, a), k / counts[0])) for k in range(counts[0])] + [b]
    ext = [_sub(_mul(pts[0], 2), pts[1])] + list(pts) + [_sub(_mul(pts[-1], 2), pts[-2])]
    out = []
    for i in range(n - 1):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        t0 = 0.0
        t1 = t0 + max(_dist(p0, p1) ** 0.5, 1e-6)
        t2 = t1 + max(_dist(p1, p2) ** 0.5, 1e-6)
        t3 = t2 + max(_dist(p2, p3) ** 0.5, 1e-6)
        for k in range(counts[i]):
            t = t1 + (t2 - t1) * k / counts[i]
            a1 = _add(_mul(p0, (t1 - t) / (t1 - t0)), _mul(p1, (t - t0) / (t1 - t0)))
            a2 = _add(_mul(p1, (t2 - t) / (t2 - t1)), _mul(p2, (t - t1) / (t2 - t1)))
            a3 = _add(_mul(p2, (t3 - t) / (t3 - t2)), _mul(p3, (t - t2) / (t3 - t2)))
            b1 = _add(_mul(a1, (t2 - t) / (t2 - t0)), _mul(a2, (t - t0) / (t2 - t0)))
            b2 = _add(_mul(a2, (t3 - t) / (t3 - t1)), _mul(a3, (t - t1) / (t3 - t1)))
            out.append(_add(_mul(b1, (t2 - t) / (t2 - t1)), _mul(b2, (t - t1) / (t2 - t1))))
    return out + [pts[-1]]


def curve(points, n=None, closed=False):
    """Smooth curve THROUGH the points (centripetal Catmull-Rom: no loops, no overshoot at tight turns), resampled to
    about `n` points in all (default 8 per span; spans get points in proportion to their length; every given point
    is kept). A point written (x, y, "corner") stays a sharp corner - the curve on each side of it is independent -
    and a stretch between two corners stays a straight line. Works for 2D (x, y) and 3D (x, y, z) points. The ends
    of an open curve are corners; closed=True joins the last point back to the first (do not repeat it).
        side = curve([(-2.2, .4, "corner"), (-2.1, .9), (-1, 1.05), (0, 1.5), (1.2, 1.45), (2.2, .8), (2.25, .4, "corner")])
        m.lathe(curve([(0, 0), (.32, .02, "corner"), (.36, .5), (.18, .9), (.12, 1.3, "corner"), (0, 1.3)]), seg=32)
    Feed it to extrude / slab / prism (2D outlines), lathe (profiles), tube / pipe (3D paths)."""
    pts, marks = _pts(points, "curve")
    if len(pts) < 2:
        raise ValueError(f"curve: needs at least 2 points, got {len(pts)}")
    if closed:
        if _dist(pts[0], pts[-1]) < 1e-9:
            pts, marks = pts[:-1], marks[:-1]
        if not any(marks):                                     # fully smooth loop: wrap the spline round
            m = len(pts)
            spans = [_dist(pts[i], pts[(i + 1) % m]) for i in range(m)]
            total = sum(spans) or 1.0
            n_ = n or 8 * m
            out = []
            for i in range(m):
                k = max(1, int(n_ * spans[i] / total + 0.5))
                ext = [pts[(i - 1) % m], pts[i], pts[(i + 1) % m], pts[(i + 2) % m]]
                seg = _cr_piece(ext, [1, k, 1])                # middle span of a 4-point piece
                out += seg[1:1 + k]
            return out
        k0 = marks.index(True)                                 # start the loop at a corner, end on it again
        pts = pts[k0:] + pts[:k0] + [pts[k0]]
        marks = marks[k0:] + marks[:k0] + [True]
    else:
        marks = list(marks)
        marks[0] = marks[-1] = True
    spans = [_dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(spans) or 1.0
    n_ = n or 8 * len(spans)
    out = []
    start = 0
    for i in range(1, len(pts)):
        if marks[i]:
            piece = pts[start:i + 1]
            if len(piece) == 2:
                counts = [1]                                   # corner to corner: a straight line
            else:
                counts = [max(1, int(n_ * spans[start + j] / total + 0.5)) for j in range(len(piece) - 1)]
            seg = _cr_piece(piece, counts)
            out += seg[:-1]
            start = i
    out.append(pts[-1])
    if closed:
        out.pop()                                              # the start corner is already first
    return out


def fillet(points, r, n=4, closed=True):
    """Round the corners of a polygon (closed=True) or polyline with true circular arcs of radius `r` (one number,
    or one per point - 0 keeps that corner sharp; the ends of an open polyline always stay). n = segments per arc.
    The radius shrinks by itself where the edges are too short for it.
        plate = fillet([(-1, 0), (1, 0), (1, .6), (-1, .6)], .1)          # rounded rectangle
        cab   = fillet([(-1, 0), (1, 0), (.8, .7), (-.6, .7)], [0, 0, .15, .2])   # only the top corners rounded"""
    pts, _ = _pts(points, "fillet")
    m = len(pts)
    rs = list(r) if isinstance(r, (list, tuple)) else [r] * m
    if len(rs) != m:
        raise ValueError(f"fillet: r has {len(rs)} radii for {m} points - give one number or one radius per point")
    out = []
    for i in range(m):
        if not closed and (i == 0 or i == m - 1):
            out.append(pts[i])
            continue
        p, a, b = pts[i], pts[i - 1], pts[(i + 1) % m]
        ri = float(rs[i] or 0.0)
        e0, e1 = _sub(a, p), _sub(b, p)
        l0, l1 = _len(e0), _len(e1)
        if ri <= 0 or l0 < 1e-9 or l1 < 1e-9:
            out.append(p)
            continue
        u0, u1 = _mul(e0, 1 / l0), _mul(e1, 1 / l1)
        cosang = max(-1.0, min(1.0, sum(x * y for x, y in zip(u0, u1))))
        half = math.acos(cosang) / 2
        if half < 1e-3 or half > math.pi / 2 - 1e-3:
            out.append(p)
            continue
        cut = min(ri / math.tan(half), 0.5 * l0, 0.5 * l1)
        rr = cut * math.tan(half)
        q0, q1 = _add(p, _mul(u0, cut)), _add(p, _mul(u1, cut))
        bis = _add(u0, u1)
        bis = _mul(bis, 1 / _len(bis))
        c = _add(p, _mul(bis, rr / math.sin(half)))
        # sweep from q0 to q1 around c (the short way)
        v0, v1 = _sub(q0, c), _sub(q1, c)
        if len(p) == 2:
            a0, a1 = math.atan2(v0[1], v0[0]), math.atan2(v1[1], v1[0])
            da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
            for k in range(n + 1):
                t = a0 + da * k / n
                out.append((c[0] + rr * math.cos(t), c[1] + rr * math.sin(t)))
        else:                                                  # 3D: slerp between the two radius vectors
            ang = math.pi - 2 * half
            for k in range(n + 1):
                t = k / n
                s0 = math.sin((1 - t) * ang) / math.sin(ang)
                s1 = math.sin(t * ang) / math.sin(ang)
                out.append(_add(c, _add(_mul(v0, s0), _mul(v1, s1))))
    return dedup(out, closed=closed)


def arc_pts(center=(0, 0), r=1.0, a0=0.0, a1=180.0, n=12):
    """n+1 points on a circle (r = number) or ellipse (r = (rx, ry)) around `center`, from angle a0 to a1 in degrees
    (0 = +x, counter-clockwise; a1 < a0 runs clockwise). Both ends included.
        dome = [(-1, 0)] + arc_pts((0, 0), 1, 180, 0, 16) + [(1, 0)]   # an arched window outline
        guitar = arc_pts((0, -.12), (.2, .19), -90, 90, 14)            # half of an oval"""
    rx, ry = (r, r) if isinstance(r, (int, float)) else (float(r[0]), float(r[1]))
    n = max(1, int(n))
    cx, cy = float(center[0]), float(center[1])
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * k / n)), cy + ry * math.sin(math.radians(a0 + (a1 - a0) * k / n)))
            for k in range(n + 1)]


def mirror_pts(points, axis="x"):
    """Whole symmetric outline from one half: the points, then their mirror image in reverse order. `axis` is the
    coordinate that changes sign ("x": mirror across the line x = 0; "y": across y = 0). Points lying ON the mirror
    line are not doubled. Draw the half from the mirror line round to the mirror line.
        body = mirror_pts([(0, -.5), (.18, -.48), (.2, -.1), (.12, .1), (.16, .4), (0, .45)], "x")   # a guitar body"""
    pts, _ = _pts(points, "mirror_pts")
    i = {"x": 0, "y": 1, "z": 2}.get(axis)
    if i is None or i >= len(pts[0]):
        raise ValueError(f"mirror_pts: axis={axis!r} - give 'x' or 'y' (the coordinate that changes sign)")
    back = []
    for p in reversed(pts):
        q = list(p)
        q[i] = -q[i]
        back.append(tuple(q))
    if abs(pts[-1][i]) < 1e-9:
        back = back[1:]
    if back and abs(pts[0][i]) < 1e-9:
        back = back[:-1]
    return pts + back


def notch(outline, center, r, n=12):
    """Cut a circular bite of radius `r` round `center` out of a closed 2D outline: the stretch of edge inside the
    circle is replaced by the arc of the circle that lies inside the outline. A centre ON the bottom edge gives a
    semicircular wheel arch; above the edge, a deeper arch. Call it once per arch. n = segments for a half circle.
        side = notch(notch(side, (-1.3, .3), .36), (1.25, .3), .36)      # two wheel arches in a car's side profile"""
    pts, _ = _pts(outline, "notch")
    if len(pts[0]) != 2:
        raise ValueError("notch: the outline must be 2D (x, y) points")
    cx, cy = float(center[0]), float(center[1])
    r = float(r)
    m = len(pts)
    seq = []                                                   # the outline with the crossings inserted: (point, kind)
    for i in range(m):
        seq.append((pts[i], "p"))
        a, b = pts[i], pts[(i + 1) % m]
        dx, dy = b[0] - a[0], b[1] - a[1]
        fx, fy = a[0] - cx, a[1] - cy
        A = dx * dx + dy * dy
        if A < 1e-18:
            continue
        B = 2 * (fx * dx + fy * dy)
        C = fx * fx + fy * fy - r * r
        disc = B * B - 4 * A * C
        if disc <= 0:
            continue
        sq = math.sqrt(disc)
        for t in sorted(((-B - sq) / (2 * A), (-B + sq) / (2 * A))):
            if 0 < t < 1:
                seq.append(((a[0] + dx * t, a[1] + dy * t), "in" if (2 * A * t + B) < 0 else "out"))
    k_in = next((k for k, (_, kd) in enumerate(seq) if kd == "in"), None)
    if k_in is None:
        raise ValueError(f"notch: the circle at {(cx, cy)} r={r} does not cross the outline - put its centre on (or "
                         "near) the edge it should bite into")
    L = len(seq)
    k_out = next(((k_in + j) % L for j in range(1, L) if seq[(k_in + j) % L][1] == "out"), None)
    if k_out is None:
        raise ValueError(f"notch: the circle at {(cx, cy)} r={r} enters the outline but never leaves it")
    e, x = seq[k_in][0], seq[k_out][0]
    a0 = math.atan2(e[1] - cy, e[0] - cx)
    a1 = math.atan2(x[1] - cy, x[0] - cx)
    best = None
    for da in ((a1 - a0) % (2 * math.pi), (a1 - a0) % (2 * math.pi) - 2 * math.pi):   # the arc that runs inside
        mid = a0 + da / 2
        if inside((cx + r * 0.999 * math.cos(mid), cy + r * 0.999 * math.sin(mid)), pts):
            best = da
            break
    if best is None:
        best = (a1 - a0) % (2 * math.pi)
    k = max(2, int(abs(best) / math.pi * n + 0.5))
    arc = [(cx + r * math.cos(a0 + best * j / k), cy + r * math.sin(a0 + best * j / k)) for j in range(k + 1)]
    out = []                                                   # exit -> round the outline -> entry, then the arc
    j = k_out
    while True:
        out.append(seq[j][0])
        if j == k_in:
            break
        j = (j + 1) % L
    out += arc[1:-1]
    return dedup(out)


# ---------------------------------------------------------------------------------------------------- sections
SHAPES = {"ellipse": 2.0, "round": 4.0, "box": 12.0, "diamond": 1.0}


def power(v, what):
    """A section shape -> superellipse power."""
    if isinstance(v, bool):
        raise ValueError(f"{what}: shape={v!r} - give 'ellipse', 'round', 'box', 'diamond' or a power (2 ellipse, 4 rounded box)")
    if isinstance(v, (int, float)):
        if v < 0.5 or v > 60:
            raise ValueError(f"{what}: shape power {v} is out of range - 0.5 (star) .. 60 (sharp box); 2 = ellipse, 4 = rounded box")
        return float(v)
    if v in SHAPES:
        return SHAPES[v]
    raise ValueError(f"{what}: shape={v!r} - give 'ellipse', 'round', 'box', 'diamond' or a power (2 ellipse, 4 rounded box, 12 box)")


def foil(thickness=0.12, camber=0.02, n=12):
    """NACA 4-digit section, chord 0..1 from the leading edge: upper surface from the trailing edge to the leading
    edge, then the lower surface back (trailing edge = one point). Cosine spacing, plus an extra point near the
    nose so the leading edge stays round."""
    t = min(max(float(thickness), 0.005), 0.4)

    def yt(x):
        x = max(x, 0.0)
        return max(5 * t * (0.2969 * math.sqrt(x) - 0.1260 * x - 0.3516 * x * x + 0.2843 * x ** 3 - 0.1036 * x ** 4), 0.0015 * t / 0.12)

    def yc(x):
        return camber * 4 * x * (1 - x)
    xs = [1 - math.cos(math.pi / 2 * i / n) for i in range(n + 1)]
    xs = [0.0, xs[1] * 0.3] + xs[1:]
    up = [(x, yc(x) + yt(x)) for x in reversed(xs)]
    lo = [(x, yc(x) - yt(x)) for x in xs[1:-1]]
    return up + lo


# hull stations (u stern 0 -> bow 1, width factor, keel depth as a fraction of the draught (negative = above the
# waterline), sheer weight, section fullness) - after penumbra's sail.rs
HULL = [(0.0, 0.6, -0.06, 1.0, 2.0), (0.04, 0.78, 0.25, 0.85, 2.2), (0.1, 0.9, 0.85, 0.65, 2.6), (0.25, 0.98, 1.0, 0.25, 3.0),
        (0.5, 1.0, 1.0, 0.0, 3.2), (0.7, 0.96, 1.0, 0.15, 3.0), (0.84, 0.78, 0.97, 0.4, 2.5), (0.92, 0.52, 0.85, 0.65, 2.2),
        (0.96, 0.3, 0.6, 0.82, 2.0), (0.985, 0.12, 0.3, 0.93, 2.0), (1.0, 0.03, -0.08, 1.0, 2.0)]


# ---------------------------------------------------------------------------------------------------- clipping (decals)
def clip_slab(poly, axis, lo, hi):
    """Sutherland-Hodgman: the part of a 2D polygon with lo <= p[axis] <= hi (crossing points land exactly on lo /
    hi, so pieces clipped from both sides of a line share their points)."""
    for val, keep_hi in ((lo, True), (hi, False)):
        if not poly:
            return []
        out = []
        n = len(poly)
        for i in range(n):
            p, q = poly[i], poly[(i + 1) % n]
            pin = p[axis] >= val if keep_hi else p[axis] <= val
            qin = q[axis] >= val if keep_hi else q[axis] <= val
            if pin:
                out.append(p)
            if pin != qin:
                a, b = (p, q) if p[axis] < q[axis] else (q, p)       # same arithmetic from either side
                k = (val - a[axis]) / (b[axis] - a[axis])
                o = a[1 - axis] + (b[1 - axis] - a[1 - axis]) * k
                out.append((val, o) if axis == 0 else (o, val))
        poly = out
    return poly


def clip_convex(poly, clip):
    """Sutherland-Hodgman: the part of a 2D polygon `poly` (any shape) inside the convex counter-clockwise polygon
    `clip`. A concave `poly` that leaves and re-enters comes back as one polygon joined along the clip edge."""
    m = len(clip)
    for i in range(m):
        if not poly:
            return []
        a, b = clip[i], clip[(i + 1) % m]
        ex, ey = b[0] - a[0], b[1] - a[1]

        def side(p):
            return ex * (p[1] - a[1]) - ey * (p[0] - a[0])
        out = []
        n = len(poly)
        for j in range(n):
            p, q = poly[j], poly[(j + 1) % n]
            sp, sq = side(p), side(q)
            if sp >= 0:
                out.append(p)
            if (sp >= 0) != (sq >= 0):
                k = sp / (sp - sq)
                out.append((p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k))
        poly = out
    return poly


def convex(poly):
    """True if a 2D polygon is convex (collinear points allowed)."""
    n = len(poly)
    sg = 0
    for i in range(n):
        a, b, c = poly[i], poly[(i + 1) % n], poly[(i + 2) % n]
        cr = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cr) < 1e-14:
            continue
        s = 1 if cr > 0 else -1
        if sg and s != sg:
            return False
        sg = s
    return True


def stroke(path, width, closed=False):
    """A 2D polyline thickened to `width`: one quad per segment, joined with mitres (they share their edges), as a
    list of 4-point outlines. closed=True joins the last point back to the first."""
    pts = dedup([tuple(map(float, p[:2])) for p in path], closed=closed)
    n = len(pts)
    if n < 2:
        return []
    hw = float(width) / 2
    def nrm(a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy) or 1.0
        return (-dy / ln, dx / ln)
    segs = n if closed else n - 1
    off = []
    for i in range(n):
        has_in = closed or i > 0
        has_out = closed or i < n - 1
        n0 = nrm(pts[i - 1], pts[i]) if has_in else None
        n1 = nrm(pts[i], pts[(i + 1) % n]) if has_out else None
        if n0 is None:
            m, k = n1, 1.0
        elif n1 is None:
            m, k = n0, 1.0
        else:
            m = (n0[0] + n1[0], n0[1] + n1[1])
            lm = math.hypot(*m)
            if lm < 1e-9:
                m, k = n0, 1.0
            else:
                m = (m[0] / lm, m[1] / lm)
                k = 1.0 / max(m[0] * n0[0] + m[1] * n0[1], 0.3)
        off.append((m[0] * hw * k, m[1] * hw * k))
    out = []
    for i in range(segs):
        j = (i + 1) % n
        a, b = pts[i], pts[j]
        out.append([(a[0] - off[i][0], a[1] - off[i][1]), (b[0] - off[j][0], b[1] - off[j][1]),
                    (b[0] + off[j][0], b[1] + off[j][1]), (a[0] + off[i][0], a[1] + off[i][1])])
    return out


def rounded_rect(cx, cy, w, h, r=None, n=3):
    """Outline of a w x h rectangle centred on (cx, cy) with corners rounded by r (default 30 % of the short side)."""
    r = 0.3 * min(w, h) if r is None else min(float(r), 0.499 * min(w, h))
    x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
    rect = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return fillet(rect, r, n) if r > 0 else rect


def centroid(poly):
    """Area centroid of a 2D polygon (the plain mean if it has no area)."""
    a = area2(poly)
    if abs(a) < 1e-15:
        return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))
    cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i][:2]
        x1, y1 = poly[(i + 1) % n][:2]
        c = x0 * y1 - x1 * y0
        cx += (x0 + x1) * c
        cy += (y0 + y1) * c
    return (cx / (3 * a), cy / (3 * a))
