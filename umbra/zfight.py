"""Z-fighting check: surfaces that lie in the same plane and overlap.

Two faces drawn at the same depth flicker against each other as the camera moves (which one wins changes from pixel
to pixel and from frame to frame). umbra already prevents the common cases by construction (the stage floor sits
4 mm under z = 0, flat things lying on one plane are stacked 4 mm apart, kit decals stand proud of their walls, the
near plane is fitted per frame). This finds what is left: any two faces, of two objects or of one, in the same
plane within 1.5 mm and overlapping by more than a few square centimetres - on walls, slopes, tops of equal height,
decals pressed flat on a surface, and things that move into such a position and stay there.

Not flagged, because nothing can be seen flickering:
- faces that touch back to back (a box standing on a table: its underside against the table top) - unless one of the
  two objects is a sheet with no thickness, which shows from both sides;
- two faces that look the same (same material, same colour, same paint): whichever wins, the pixel is the same;
- undersides resting on the stage floor, and faces buried against a solid (two blocks standing on a slab: their
  undersides share the slab's top plane, and the slab is in the way of anyone looking);
- things in motion: only poses an object rests in (the same place half a second later) are tested.
"""
import numpy as np

EPS = 0.0015            # planes closer than this are the same plane (m)
MIN_FACE = 0.0004       # faces smaller than 4 cm2 are ignored
MIN_OVERLAP = 0.002     # overlaps under 20 cm2 are not worth a flag
THIN = 0.003            # an object thinner than this along the plane's normal is a sheet (seen from both sides)
SKIP_MATS = ("sky", "beam", "stroke", "ink", "ink_hull", "water", "ui", "ui_stroke", "vignette")


MAX_POLYS = 20000       # denser meshes (terrain, crowds, imported models) are curved surfaces, not planes to share


_MESH_CACHE = {}        # geometry key of a mesh datablock -> its faces (see _polys); shared by every node using it


def _mesh_key(me):
    """A key that is the same for every node using one mesh datablock, and changes when its geometry does (a
    datablock freed and another made at the same address with other coordinates gets another key)."""
    import zlib
    nv, npoly, nl = len(me.vertices), len(me.polygons), len(me.loops)
    co = np.empty(nv * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    lv = np.empty(nl, dtype=np.int32)
    me.loops.foreach_get("vertex_index", lv)
    return (me.as_pointer(), nv, npoly, nl, zlib.crc32(co.tobytes()), zlib.crc32(lv.tobytes()))


def _polys(node):
    """Local-space faces of a mesh node, outline hulls left out: (vertex-index arrays, coordinates, area vectors
    (normal * area, by Newell's sum), a point on each face, how each face looks, the faces' vertex indices padded to
    one width (for box sums)). Read once per mesh datablock: twenty cars sharing one mesh share one table."""
    if hasattr(node, "_zf_polys"):
        return node._zf_polys
    me = node.obj.data
    key = _mesh_key(me)
    hit = _MESH_CACHE.get(key)
    if hit is None:
        hit = _MESH_CACHE[key] = _read_polys(me)
        if len(_MESH_CACHE) > 4096:                               # (a long session: forget the oldest)
            _MESH_CACHE.pop(next(iter(_MESH_CACHE)))
    node._zf_polys = hit
    return hit


def _read_polys(me):
    nv, npoly = len(me.vertices), len(me.polygons)
    if npoly == 0 or npoly > MAX_POLYS:
        return ([], np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3)), [], np.zeros((0, 1), dtype=np.int64))
    co = np.empty(nv * 3, dtype=np.float64)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    start = np.empty(npoly, dtype=np.int32); total = np.empty(npoly, dtype=np.int32); mi = np.empty(npoly, dtype=np.int32)
    me.polygons.foreach_get("loop_start", start); me.polygons.foreach_get("loop_total", total); me.polygons.foreach_get("material_index", mi)
    lv = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("vertex_index", lv)
    paint = np.zeros((npoly, 4), dtype=np.float32); emit = np.zeros(npoly, dtype=np.float32)
    try:
        if "paint" in me.attributes and len(me.attributes["paint"].data) == npoly:
            me.attributes["paint"].data.foreach_get("color", paint.reshape(-1))
        if "emit" in me.attributes and len(me.attributes["emit"].data) == npoly:
            me.attributes["emit"].data.foreach_get("value", emit)
    except Exception:
        pass
    # every face's area vector and flatness at once, faces of one corner count together
    A = np.zeros((npoly, 3)); P = np.zeros((npoly, 3)); flat = np.zeros(npoly, bool)
    use = (mi == 0) & (total >= 3)
    for n in np.unique(total[use]):
        fi = np.nonzero(use & (total == n))[0]
        q = co[lv[start[fi][:, None] + np.arange(n)[None, :]]]          # (k, n, 3)
        a = 0.5 * np.cross(q, np.roll(q, -1, axis=1)).sum(axis=1)
        ar = np.linalg.norm(a, axis=1)
        ok = ar >= MIN_FACE * 0.05
        dev = np.abs(np.einsum("knj,kj->kn", q - q[:, :1], a / np.maximum(ar, 1e-300)[:, None])).max(axis=1)
        ok &= dev <= EPS                                                 # a warped face has no single plane
        A[fi], P[fi], flat[fi] = a, q.mean(axis=1), ok
    keep = np.nonzero(flat)[0]
    faces = [lv[start[fi]:start[fi] + total[fi]] for fi in keep]
    width = int(total[keep].max()) if len(keep) else 1
    pad = np.empty((len(keep), width), dtype=np.int64)
    for r, f in enumerate(faces):
        pad[r, :len(f)] = f
        pad[r, len(f):] = f[0]
    look = [(tuple(np.round(paint[fi, :3], 3).tolist()) if paint[fi, 3] > 0.5 else None, bool(emit[fi] > 0)) for fi in keep]
    return (faces, co, A[keep].reshape(-1, 3), P[keep].reshape(-1, 3), look, pad)


class _Table:
    """The faces of some nodes in world space, as arrays: unit normal with a fixed sign, plane offset, which way the
    face really points (s), its box, and the plane cell it falls in."""

    def __init__(self, entries, ground):
        N, D, S, LO, HI = [], [], [], [], []
        self.node, self.face, self.world, self.mats = [], [], {}, {}
        for nd, m in entries:
            faces, co, av, pt, look = _polys(nd)[:5]
            pad = _pad(nd)
            if not faces:
                continue
            W = m[:3, :3]
            det = float(np.linalg.det(W))
            if abs(det) < 1e-12:
                continue
            aw = av @ (det * np.linalg.inv(W))                   # rows: cof(W) @ a = det * W^-T @ a
            area = np.linalg.norm(aw, axis=1)
            keep = np.nonzero(area >= MIN_FACE)[0]
            if not len(keep):
                continue
            w = co @ W.T + m[:3, 3]
            n = aw[keep] / area[keep, None]
            d = np.einsum("ij,ij->i", n, pt[keep] @ W.T + m[:3, 3])
            if ground is not None:                               # undersides on the floor
                ok = ~((n[:, 2] < -0.99) & (-d < ground + 0.02))
                keep, n, d = keep[ok], n[ok], d[ok]
                if not len(keep):
                    continue
            self.world[id(nd)] = w
            self.mats[id(nd)] = m
            first = np.argmax(np.abs(n) > 1e-6, axis=1)
            sg = np.sign(n[np.arange(len(n)), first])
            sg[sg == 0] = 1.0
            wk = w[pad[keep]]                                    # (k, corners, 3)
            lo, hi = wk.min(axis=1), wk.max(axis=1)
            N.append(n * sg[:, None]); D.append(d * sg); S.append(sg); LO.append(lo); HI.append(hi)
            self.node += [nd] * len(keep)
            self.face += [int(i) for i in keep]
        if N:
            self.n, self.d, self.s = np.concatenate(N), np.concatenate(D), np.concatenate(S)
            self.lo, self.hi = np.concatenate(LO), np.concatenate(HI)
            q = np.round(self.n * 500).astype(np.int64) + 600
            key = q[:, 0] * 2000000 + q[:, 1] * 2000 + q[:, 2]
            order = np.argsort(key, kind="stable")
            ks = key[order]
            cut = np.nonzero(np.diff(ks))[0] + 1
            self.cells = {int(key[g[0]]): g for g in np.split(order, cut)}
            self.cell = key
        else:
            self.cells, self.cell = {}, np.zeros(0, dtype=np.int64)
            self.n = self.lo = self.hi = np.zeros((0, 3)); self.d = self.s = np.zeros(0)

    def poly(self, i):
        nd = self.node[i]
        return self.world[id(nd)][_polys(nd)[0][self.face[i]]]


def _pad(nd):
    """The padded face index array of _polys (a table handed over by hand without it: made here)."""
    P = _polys(nd)
    if len(P) > 5:
        return P[5]
    faces = P[0]
    width = max((len(f) for f in faces), default=1)
    return np.array([list(f) + [f[0]] * (width - len(f)) for f in faces], dtype=np.int64).reshape(len(faces), width)


def _pairs_within(M):
    """Every pair (i < j) of faces of table M in one plane cell, within EPS and with overlapping boxes - _pairs for
    each cell with itself, but the many small cells done in a few array operations instead of one call each."""
    out, small = [], {}
    for g in M.cells.values():
        k = len(g)
        if k < 2:
            continue
        if k > 96:
            out += _pairs_big(M, np.asarray(g))
        else:
            small.setdefault(k, []).append(g)
    for k, gs in small.items():
        G = np.array(gs)
        iu = np.triu_indices(k, 1)
        I, J = G[:, iu[0]].ravel(), G[:, iu[1]].ravel()
        for c0 in range(0, len(I), 200000):
            i, j = I[c0:c0 + 200000], J[c0:c0 + 200000]
            m = np.abs(M.d[i] - M.d[j]) <= EPS
            m &= (M.lo[i] < M.hi[j] + EPS).all(axis=1) & (M.lo[j] < M.hi[i] + EPS).all(axis=1)
            out += list(zip(i[m].tolist(), j[m].tolist()))
    return out


def _pairs_big(M, g):
    """_pairs(M, g, M, g, True) for a big cell (a city's roofs, a terrain): the faces sorted into EPS-thick slices by
    plane offset - a face can only pair with its own slice and the next - and, in each slice, swept along x (sort by
    the left edge of the box: only the faces starting before a face's right edge can overlap it)."""
    b = np.floor(M.d[g] / EPS).astype(np.int64)
    order = np.argsort(b, kind="stable")
    g, b = g[order], b[order]
    ub, first = np.unique(b, return_index=True)
    last = np.append(first[1:], len(b))
    out = []
    for u in range(len(ub)):
        lo_, hi_ = first[u], last[u]
        if u + 1 < len(ub) and ub[u + 1] == ub[u] + 1:
            hi_ = last[u + 1]
        X = g[lo_:hi_]
        mine = np.zeros(len(X), bool)
        mine[:last[u] - first[u]] = True                         # the slice itself; the rest is the next slice
        if len(X) < 2:
            continue
        o = np.argsort(M.lo[X, 0], kind="stable")
        X, mine = X[o], mine[o]
        lx = M.lo[X, 0]
        end = np.searchsorted(lx, M.hi[X, 0] + EPS, side="right")
        cnt = np.maximum(end - np.arange(1, len(X) + 1), 0)
        tot = int(cnt.sum())
        if not tot:
            continue
        ii = np.repeat(np.arange(len(X)), cnt)
        jj = ii + 1 + (np.arange(tot) - np.repeat(np.cumsum(cnt) - cnt, cnt))
        keep = mine[ii] | mine[jj]
        i, j = X[ii[keep]], X[jj[keep]]
        m = np.abs(M.d[i] - M.d[j]) <= EPS
        m &= (M.lo[i] < M.hi[j] + EPS).all(axis=1) & (M.lo[j] < M.hi[i] + EPS).all(axis=1)
        i, j = i[m], j[m]
        out += list(zip(np.minimum(i, j).tolist(), np.maximum(i, j).tolist()))
    return out


def _pairs(A, ia, B, ib, same):
    """Index pairs (i in ia of table A, j in ib of table B) whose planes are within EPS and whose boxes overlap.
    same=True: A is B and ia is ib - each pair once."""
    out = []
    for c0 in range(0, len(ia), 512):
        i = ia[c0:c0 + 512]
        m = np.abs(A.d[i][:, None] - B.d[ib][None, :]) <= EPS
        m &= (A.lo[i][:, None, :] < B.hi[ib][None, :, :] + EPS).all(axis=2) & (B.lo[ib][None, :, :] < A.hi[i][:, None, :] + EPS).all(axis=2)
        if same:
            m &= i[:, None] < ib[None, :]
        r, c = np.nonzero(m)
        out += list(zip(i[r].tolist(), ib[c].tolist()))
    return out


def _appearance(nd):
    """What decides a node's look apart from its faces' own paint: material, colour, opacity, glow and the like.
    None = it changes over time (then it is never taken as equal to anything else)."""
    if nd.col.animated or nd._alpha_animated() or any(tr.animated for tr in nd.props.values()):
        return None
    return (getattr(nd, "mat", None), tuple(np.round(np.asarray(nd.col.default, dtype=float), 3).tolist()), round(nd.eff_alpha(0.0), 3),
            tuple(sorted((k, round(float(np.ravel(tr.default)[0]), 3)) for k, tr in nd.props.items())))


def _clip(subject, clip):
    """Sutherland-Hodgman: the part of 2D polygon `subject` inside convex, counter-clockwise polygon `clip`."""
    out = subject
    for i in range(len(clip)):
        a, b = clip[i], clip[(i + 1) % len(clip)]
        e = b - a
        inp, out = out, []
        if not len(inp):
            break
        s = inp[-1]
        s_in = e[0] * (s[1] - a[1]) - e[1] * (s[0] - a[0]) >= 0
        for p in inp:
            p_in = e[0] * (p[1] - a[1]) - e[1] * (p[0] - a[0]) >= 0
            if p_in != s_in:
                d = p - s
                den = e[0] * d[1] - e[1] * d[0]
                if abs(den) > 1e-18:
                    t = (e[0] * (a[1] - s[1]) - e[1] * (a[0] - s[0])) / den
                    out.append(s + d * t)
            if p_in:
                out.append(p)
            s, s_in = p, p_in
    return out


def _area(poly):
    if len(poly) < 3:
        return 0.0
    p = np.asarray(poly)
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _convex(p):
    e = np.roll(p, -1, axis=0) - p
    c = e[:, 0] * np.roll(e, -1, axis=0)[:, 1] - e[:, 1] * np.roll(e, -1, axis=0)[:, 0]
    return bool((c >= -1e-12).all() or (c <= 1e-12).all())


def _overlap(pa, pb, n):
    """Area two coplanar polygons share, and the centre of that area (world)."""
    ref = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(n, ref); u /= np.linalg.norm(u)
    v = np.cross(n, u)
    o = pa[0]
    a = np.stack([(pa - o) @ u, (pa - o) @ v], axis=1)
    b = np.stack([(pb - o) @ u, (pb - o) @ v], axis=1)
    if a[:, 0].max() <= b[:, 0].min() or b[:, 0].max() <= a[:, 0].min() or a[:, 1].max() <= b[:, 1].min() or b[:, 1].max() <= a[:, 1].min():
        return 0.0, None
    if _area(a) < 0:
        a = a[::-1]
    if _area(b) < 0:
        b = b[::-1]
    if not _convex(b):
        if not _convex(a):                                       # two concave outlines: the shared box is a fair estimate
            lo, hi = np.maximum(a.min(axis=0), b.min(axis=0)), np.minimum(a.max(axis=0), b.max(axis=0))
            ar = float(np.prod(np.maximum(hi - lo, 0.0))) * 0.5
            c = (lo + hi) / 2
            return ar, o + u * c[0] + v * c[1]
        a, b = b, a
    r = _clip([q for q in a], b)
    ar = abs(_area(r))
    if ar <= 0:
        return 0.0, None
    c = np.mean(np.asarray(r), axis=0)
    return ar, o + u * c[0] + v * c[1]


def _thickness(node, m, n):
    """Extent of the node along world direction n."""
    co = _polys(node)[1]
    d = (co @ m[:3, :3].T) @ n
    return float(d.max() - d.min()) if len(d) else 0.0


def find(scene, nodes, times, ground=None):
    """[(area m2, node a, node b, world point, t0, t1, local point)] for every pair of nodes (or one node with itself)
    that shares a surface and would show it (local point: for one node with itself, the world point in that node's
    own coordinates - the numbers its Mesh calls were given; else None). Static things are tested once; a thing that moves is tested in each pose it rests in
    (the same matrix at two samples in a row). ground = height of the stage floor, if there is one."""
    looks = {id(n): _appearance(n) for n in nodes}
    found = {}

    def chain(n):
        out = []
        while n is not None:
            out.append(n)
            n = n.parent
        return out
    said = {id(n): (frozenset(id(a) for a in chain(n)), frozenset(x for a in chain(n) for x in getattr(a, "_allowed", ())))
            for n in nodes}                                        # (ids of n and above it, what they allow())

    def judge(A, i, B, j, t0, t1):
        a, b = A.node[i], B.node[j]
        if a is not b and (not said[id(a)][1].isdisjoint(said[id(b)][0]) or not said[id(b)][1].isdisjoint(said[id(a)][0])):
            return                                                 # (allow() on a group covers what is under it)
        fa, fb = _polys(a)[4][A.face[i]], _polys(b)[4][B.face[j]]
        if a is b:
            if fa == fb:                                           # two parts of one mesh that look the same
                return
        else:
            la, lb = looks[id(a)], looks[id(b)]
            if la is not None and la == lb and fa == fb:
                return
            if la is not None and lb is not None and fa[0] is not None and fa == fb and la[0] == lb[0] and la[2:] == lb[2:]:
                return                                             # both painted the same colour: the object colour does not show
        n = A.n[i]
        # really one plane: each face's centre within EPS of the other's plane. (The offsets d compared first are
        # measured from the world origin: two facets of a curved skin a few tenths of a degree apart - decal pieces
        # lifted onto neighbouring facets - have nearly equal d far from the origin without sharing a plane.)
        pa, pb = A.poly(i), B.poly(j)
        if abs(float(pb.mean(axis=0) @ n) - A.d[i]) > EPS or abs(float(pa.mean(axis=0) @ B.n[j]) - B.d[j]) > EPS:
            return
        if A.s[i] != B.s[j]:                                       # back to back: only a sheet shows through
            if a is b or min(_thickness(a, A.mats[id(a)], n), _thickness(b, B.mats[id(b)], n)) > THIN:
                return
        ar, c = _overlap(pa, pb, n)
        if ar <= 0:
            return
        if A.s[i] == B.s[j] and any(buried(X, c, A, i) for X in {id(A): A, id(B): B, id(S): S}.values()):
            return
        k = (id(a), id(b)) if id(a) <= id(b) else (id(b), id(a))
        e = found.setdefault(k, [0.0, a, b, c, t0, t1, 0.0, None])
        e[0] += ar
        e[4], e[5] = min(e[4], t0), max(e[5], t1)
        if ar > e[6]:
            e[6], e[3] = ar, c
            if a is b:                                             # where that is in the mesh's own coordinates
                mi = np.linalg.inv(A.mats[id(a)])
                e[7] = mi[:3, :3] @ np.asarray(c, dtype=float) + mi[:3, 3]

    def buried(X, c, A, i):
        """Is there a face of a solid in table X, in this plane and facing the other way, over world point c?"""
        g = X.cells.get(A.cell[i])
        if g is None:
            return False
        ok = (X.s[g] != A.s[i]) & (np.abs(X.d[g] - A.d[i]) <= EPS) & (X.lo[g] <= c + EPS).all(axis=1) & (X.hi[g] >= c - EPS).all(axis=1)
        for j in g[ok]:
            nd = X.node[j]
            if _thickness(nd, X.mats[id(nd)], A.n[i]) <= THIN:
                continue
            ar, _ = _overlap(X.poly(j), c + np.array([[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0], [-1.0, -1.0, -1.0]]) * 0.004, A.n[i])
            if ar > 0:
                return True
        return False

    def within(M, t0, t1):
        for i, j in _pairs_within(M):
            judge(M, i, M, j, t0, t1)

    def visible(n, t):
        return n.eff_vis(t) and n.eff_alpha(t) >= 0.02

    t_end = float(scene.duration)
    static = [n for n in nodes if scene._static(n) and not n.vis.animated and visible(n, 0.0)]
    S = _Table([(n, n.matrix(0.0)) for n in static], ground)
    within(S, 0.0, t_end)
    static_ids = set(id(n) for n in static)
    rests = []                                                     # (node, matrix, t0, t1) for each pose a mover rests in
    for n in nodes:
        if id(n) in static_ids:
            continue
        mine, prev, t_prev, run = 0, None, 0.0, None
        for t in times:
            m = n.matrix(t) if visible(n, t) else None
            if m is not None and prev is not None and np.allclose(m, prev, atol=1e-7):
                if run is None:
                    run = [n, m, t_prev, t]
                else:
                    run[3] = t
            elif run is not None:
                rests.append(tuple(run)); mine += 1
                run = None
            prev, t_prev = m, t
        if run is not None:
            rests.append(tuple(run)); mine += 1
        if not mine:                                               # never at rest: only its own faces, once
            t_vis = next((t for t in times if visible(n, t)), None)
            if t_vis is not None:
                within(_Table([(n, n.matrix(t_vis))], None), t_vis, t_vis)
    tables = [(_Table([(n, m)], ground), t0, t1) for n, m, t0, t1 in rests]
    for k, (M, t0, t1) in enumerate(tables):
        within(M, t0, t1)
        for key, g in M.cells.items():
            h = S.cells.get(key)
            if h is not None:                                      # against everything that never moves
                for i, j in _pairs(M, g, S, h, False):
                    judge(M, i, S, j, t0, t1)
            for O, u0, u1 in tables[k + 1:]:                       # against other things resting at the same time
                if u0 > t1 or u1 < t0 or not O.node or O.node[0] is M.node[0]:
                    continue
                h = O.cells.get(key)
                if h is not None:
                    for i, j in _pairs(M, g, O, h, False):
                        judge(M, i, O, j, max(t0, u0), min(t1, u1))
    return sorted(([e[0], e[1], e[2], e[3], e[4], e[5], e[7]] for e in found.values() if e[0] >= MIN_OVERLAP), key=lambda e: -e[0])
