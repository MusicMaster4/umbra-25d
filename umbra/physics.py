"""Physical integrity of a scene, measured on the meshes themselves: `python -m umbra physics scene.py`.

lint asks cheap questions about people (body segments against solids). This measures. Every mesh that moves or is
declared to rest on something - people, rigged animals, imported models, vehicles, boats, props, held things - is
posed for every sampled moment (10 a second, then every frame around the worst moments) and its real vertices are
tested:

  penetration   how far it goes into any other mesh (limit 1.5 cm)
  ground        how far it goes under the floor, the terrain or s.ground_z (limit 1.5 cm; open water is exempt)
  floating      a thing that touches nothing (ground, or any other mesh or cable, within 2 cm): declared with
                node.rests_on(), or hovering a constant few centimetres from the nearest thing for a second or more;
                and a thing declared with node.hangs_from(support) that is not touching that support (a cable: its
                end, and the cable's other end must touch something)
  hands         how far a hand is from what it holds, and from what it reaches for (limit 3 cm)

Contact is measured between surfaces, both ways: the vertices of each mesh and points every centimetre along its
edges against the other mesh's faces (a cable end on the middle of a box top, a box under a tube between the tube's
vertices, a ring whose rim lies across the tubes of a mast all touch).

`allow()` and `solid=False` do not switch anything off here; a pair they cover is still measured and listed, marked
"declared", so that someone looks at it. What this cannot judge: whether teeth close on the right thing, whether an
action reads as what the narration says. Look at the frames.
"""
import math
import numpy as np

LIMITS = dict(pen=0.015, ground=0.015, float=0.02, hand=0.03)
SKIP_MATS = ("stroke", "beam", "sky", "water", "ink", "ink_hull", "ui", "vignette", "skygrad")


def _mat_of(o):
    m = o.material_slots[0].material if len(o.material_slots) else None
    name = m.name if m is not None else ""
    name = name[6:] if name.startswith("umbra_") else name
    return name.split(".")[0].replace("+b", "").replace("+t", "")


class Ground:
    """Height of the ground under a point: the stage floor, s.ground_z, and terrain-like meshes. None over open water."""

    def __init__(self, s):
        from mathutils import Vector
        self.V = Vector
        self.s = s
        self.gz = getattr(s, "ground_z", None)
        self.floor = s.floor is not None
        self.surfaces = s._ground_surfaces()
        self.ids = {id(g[0]) for g in self.surfaces}
        self.waters = []
        for n in s._nodes:
            if getattr(n, "mat", None) == "water" and n.obj is not None and n.obj.type == "MESH" and s._bounds(n) is not None:
                c, r, lo, hi = s._bounds(n)
                m = n.matrix(0.0)
                pts = np.array([[x, y, hi[2]] for x in (lo[0], hi[0]) for y in (lo[1], hi[1])]) @ m[:3, :3].T + m[:3, 3]
                self.waters.append((pts[:, 0].min(), pts[:, 0].max(), pts[:, 1].min(), pts[:, 1].max(), float(pts[:, 2].max())))

    def water(self, p):
        zs = [wz for x0, x1, y0, y1, wz in self.waters if x0 <= p[0] <= x1 and y0 <= p[1] <= y1]
        return max(zs) if zs else None

    def land(self, p):
        g = None
        if self.gz is not None:
            g = float(self.gz(p[0], p[1]))
        elif self.floor:
            g = 0.0
        for n, mi, m, lo, hi in self.surfaces:
            if lo[0] <= p[0] <= hi[0] and lo[1] <= p[1] <= hi[1]:
                tree = self.s._bvh(n)
                if tree is None:
                    continue
                a = mi[:3, :3] @ np.array([p[0], p[1], hi[2] + 1.0]) + mi[:3, 3]
                d = mi[:3, :3] @ np.array([0.0, 0.0, -1.0])
                loc = tree.ray_cast(self.V(a), self.V(d / np.linalg.norm(d)))[0]
                if loc is not None:
                    z = float((m[:3, :3] @ np.array(loc) + m[:3, 3])[2])
                    g = z if g is None else max(g, z)
        return g

    def at(self, p):
        """(height, 'land' | 'water') of what is under p, or (None, None)."""
        g, w = self.land(p), self.water(p)
        if w is not None and (g is None or w >= g - 0.02):
            return w, "water"
        return (g, "land") if g is not None else (None, None)


class Body:
    pass


# ------------------------------------------------------------------ contact between surfaces (lint uses these too)
EDGE_STEP = 0.01        # metres between the sample points laid along each edge
EDGE_CAP = 60000        # at most this many edge points per mesh (denser meshes get them further apart)
BEHIND = 0.02           # a point is inside a mesh when it is clearly behind the nearest face (not just level with it)


def edges_of(tris):
    """Unique edges [m, 2] of triangles [n, 3] (the diagonals of quads included: points on them lie on the face)."""
    t = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
    if not len(t):
        return np.zeros((0, 2), dtype=np.int64)
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    e.sort(axis=1)
    return np.unique(e, axis=0)


def edge_samples(co, edges, step, cap=EDGE_CAP, owner=False):
    """A mesh's vertices plus points every `step` along each of its edges (all in the mesh's own coordinates).
    Two surfaces that touch in the middle of a face - a cable end on a box top, a box pressed under a tube between
    the tube's end vertices - meet only along edges, so vertices alone never see the contact.
    owner=True: also the edge each point after the vertices lies on."""
    co = np.asarray(co, dtype=np.float64).reshape(-1, 3)
    if not len(edges) or step <= 0:
        return (co, np.zeros(0, dtype=np.int64)) if owner else co
    a, b = co[edges[:, 0]], co[edges[:, 1]]
    k = np.clip(np.ceil(np.linalg.norm(b - a, axis=1) / step).astype(np.int64) - 1, 0, None)
    tot = int(k.sum())
    if tot > cap:
        k = np.floor(k * (cap / tot)).astype(np.int64)
        tot = int(k.sum())
    if not tot:
        return (co, np.zeros(0, dtype=np.int64)) if owner else co
    idx = np.repeat(np.arange(len(edges)), k)
    j = np.arange(tot) - np.repeat(np.cumsum(k) - k, k)
    u = (j + 1) / (k[idx] + 1)
    pts = np.concatenate([co, a[idx] + (b - a)[idx] * u[:, None]])
    return (pts, idx) if owner else pts


def nearest(tree, P, M=None, Mi=None, maxd=math.inf, lb=None, stop=None, closed=None):
    """World points P [n, 3] against a BVH built in the local space of matrix M (None: the tree is in world space).
    -> (distance [n] in world metres, inf where nothing lies within maxd; inside [n]: behind the nearest face).
    Distances are measured in the world (the local nearest point mapped back), so a non-uniform scale is safe.
    Only the gap wanted (lb = a lower bound of each point's distance, e.g. to the mesh's box): points are taken
    nearest first and the rest skipped once none of them can be closer - or once one is within `stop`.
    closed: None = inside means behind the nearest face (a sheet: under it); True = the mesh is watertight, and a ray
    count confirms it; False = an open mesh has no inside (being behind one of its faces is just a distance)."""
    from mathutils import Vector
    P = np.asarray(P, dtype=np.float64).reshape(-1, 3)
    d = np.full(len(P), math.inf)
    ins = np.zeros(len(P), dtype=bool)
    if not len(P) or tree is None:
        return d, ins
    if M is not None:
        Q = P @ Mi[:3, :3].T + Mi[:3, 3]
        sv = np.linalg.svd(M[:3, :3], compute_uv=False)
        lim = maxd / max(float(sv.min()), 1e-12) if math.isfinite(maxd) else None
        uni = float(sv.max() - sv.min()) <= 1e-6 * float(sv.max())
        k = float(sv.max())
    else:
        Q, lim, uni, k = P, (maxd if math.isfinite(maxd) else None), True, 1.0
    order = range(len(Q)) if lb is None else np.argsort(lb, kind="stable").tolist()
    cur = maxd
    for i in order:
        if lb is not None and lb[i] > cur:
            break                                                   # (sorted: none of the rest can be nearer)
        q = Vector(Q[i])
        hit = tree.find_nearest(q, lim) if lim is not None else tree.find_nearest(q)
        loc = hit[0]
        if loc is None:
            continue
        if uni:
            di = float(hit[3]) * k
        else:
            di = float(np.linalg.norm(M[:3, :3] @ np.array(loc) + M[:3, 3] - P[i]))
        if di > maxd:
            continue
        d[i] = di
        ins[i] = closed is not False and hit[3] > 1e-9 and float((q - loc).dot(hit[1])) < -BEHIND * float(hit[3])
        if ins[i] and closed:
            ins[i] = _inside(tree, q)
        if lb is not None:
            cur = 0.0 if ins[i] else min(cur, di)
            if stop is not None and cur <= stop:
                break
    return d, ins


class Surf:
    """A rigid mesh at one moment, for gap_between(): world sample points (vertices first, then the edge points),
    the edge structure that bounds them, its BVH and box."""

    def __init__(self, P, tree, M, Mi, box, nv=None, edges=None, owner=None, half=None, closed=False):
        self.P, self.tree, self.M, self.Mi, self.box, self.closed = P, tree, M, Mi, box, bool(closed)
        self.nv = len(P) if (nv is None or P is None) else nv
        self.edges, self.owner, self.half = edges, owner, half


def _one_way(X, Y, maxd, stop):
    """Smallest distance from X's surface points to Y's faces, within maxd (inf if none), and where.
    Exact pruning: a vertex is only asked when its distance to Y's box is under maxd + the longest half edge, and an
    edge point when neither the box nor its edge's nearer end (minus half the edge) rules it out."""
    if X.P is None or Y.tree is None or not len(X.P):
        return math.inf, None
    V = X.P[:X.nv]
    hmax = float(X.half.max()) if X.half is not None and len(X.half) else 0.0
    R = maxd + hmax
    lbv = box_gap(V, *Y.box)
    sel = np.nonzero(lbv <= R)[0]
    dlb = lbv.copy()                                                 # lower bounds of each vertex's distance
    best, bp = math.inf, None
    if len(sel):
        d, ins = nearest(Y.tree, V[sel], Y.M, Y.Mi, R, closed=Y.closed)
        if ins.any():
            i = sel[int(np.argmax(ins))]
            return 0.0, V[i]
        dlb[sel] = np.where(np.isfinite(d), d, R)
        if np.isfinite(d).any():
            j = int(np.argmin(d))
            best, bp = float(d[j]), V[sel[j]]
    if X.edges is not None and len(X.P) > X.nv and best > (stop or 0.0):
        E = X.P[X.nv:]
        lbe = np.minimum(dlb[X.edges[:, 0]], dlb[X.edges[:, 1]]) - X.half
        lb = np.maximum(lbe[X.owner], box_gap(E, *Y.box))
        cur = min(best, maxd)
        cand = np.nonzero(lb < cur)[0]
        if len(cand):
            d, ins = nearest(Y.tree, E[cand], Y.M, Y.Mi, cur, lb=lb[cand], stop=stop, closed=Y.closed)
            if ins.any():
                return 0.0, E[cand[int(np.argmax(ins))]]
            j = int(np.argmin(d))
            if d[j] < best:
                best, bp = float(d[j]), E[cand[j]]
    return (best, bp) if best <= maxd else (math.inf, None)


def gap_between(A, B, maxd, stop=None):
    """Smallest distance between two surfaces (Surf), both ways (0 when they touch or overlap; inf beyond maxd)."""
    first, second = (A, B), (B, A)
    if B.P is not None and A.P is not None and len(B.P) < len(A.P):
        first, second = second, first                                # the side with fewer points first
    g, p = _one_way(first[0], first[1], maxd, stop)
    if stop is not None and g <= stop:
        return g, p
    g2, p2 = _one_way(second[0], second[1], min(maxd, g), stop)
    return (g2, p2) if g2 < g else (g, p)


def box_gap(P, lo, hi):
    """Distance of each point of P from the box lo..hi (0 inside it): a lower bound of its distance to the mesh."""
    return np.linalg.norm(np.maximum(np.maximum(np.asarray(lo) - P, P - np.asarray(hi)), 0.0), axis=1)


def contact(A, B, maxd, stop=None, closed=(None, None)):
    """How two surfaces at one moment meet. A, B: (world sample points [n, 3] or None, BVH or None, M, Mi[, (lo, hi)])
    - a surface with no BVH can only be measured from its points, one with no points only against; (lo, hi) = the
    world box of the whole mesh. -> (gap, depth, gap point, depth point): gap = smallest distance between them (0
    when they touch or overlap, inf when nothing is within maxd), depth = how far the deepest point of either is
    inside the other. stop: only the gap is wanted, and only whether it is within `stop` (then depth is not
    measured) - with the boxes given, the points are taken nearest first and the search ends early.
    closed: (A's, B's) for nearest() - None: behind a face is inside (a thing sunk under a sheet)."""
    gap, depth, gp, dp = math.inf, 0.0, None, None
    sides = ((A, B, closed[1]), (B, A, closed[0]))
    if stop is not None and A[0] is not None and B[0] is not None and len(B[0]) < len(A[0]):
        sides = sides[::-1]                                         # the side with fewer points first
    for X, Y, cl in sides:
        P, tree, M, Mi = X[0], Y[1], Y[2], Y[3]
        if P is None or tree is None or not len(P):
            continue
        lb = box_gap(P, *Y[4]) if (stop is not None and len(Y) > 4 and Y[4] is not None) else None
        d, ins = nearest(tree, P, M, Mi, min(maxd, gap) if stop is not None else maxd, lb=lb, stop=stop, closed=cl)
        if ins.any():
            i = int(np.argmax(np.where(ins, d, -1.0)))
            if d[i] > depth:
                depth, dp = float(d[i]), P[i]
            if gap > 0.0:
                gap, gp = 0.0, P[i]
        out = np.where(ins, math.inf, d)
        if len(out) and float(out.min()) < gap:
            i = int(np.argmin(out))
            gap, gp = float(out[i]), P[i]
        if stop is not None and gap <= stop:
            break
    return gap, depth, gp, dp


def box_near(P, lo, hi, pad):
    """Mask of the points of P within the box lo..hi grown by pad."""
    return np.all((P >= np.asarray(lo) - pad) & (P <= np.asarray(hi) + pad), axis=1)


def part_label(bone):
    """Body part of a person's bone, as lint names it ("left foot")."""
    side = {"_l": "left ", "_r": "right "}.get(bone[-2:], "") if bone else ""
    base = bone[:-2] if side else (bone or "")
    word = {"pelvis": "hips", "chest": "torso", "head": "head", "uarm": "arm", "farm": "arm", "hand": "hand", "fing": "hand",
            "tip": "hand", "thigh": "leg", "shin": "leg", "foot": "foot"}.get(base)
    return (side + word) if word else ""


def _closed(faces):
    """Is every edge shared by exactly two faces?"""
    e = {}
    for f in faces:
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            k = (a, b) if a < b else (b, a)
            e[k] = e.get(k, 0) + 1
    return bool(e) and all(v == 2 for v in e.values())


def _bodies(s, B, E, ground):
    """Every mesh that can touch or be touched, with its posed sample points for each baked frame."""
    from .live import _rig_skin, _armature_of
    node_of = {n.obj.as_pointer(): n for n in s._nodes if n.obj is not None}
    weights = s.__dict__.get("_skin_weights", {})
    F = E.F
    out = []
    people = [n for n in s._nodes if type(n).__name__ == "Person"]
    for o in s.bscene.objects:
        if o.type != "MESH" or len(o.data.polygons) == 0:
            continue
        n = node_of.get(o.as_pointer())
        own, q = n, o
        while own is None and q.parent is not None:
            q = q.parent
            own = node_of.get(q.as_pointer())
        if own is None:
            continue
        chain = []
        a = own
        while a is not None:
            chain.append(a)
            a = a.parent
        if any(type(a).__name__ == "Particle" or a.is_overlay or getattr(a, "is_ground", False) or getattr(a, "_ballistic", False)
               for a in chain) or id(own) in ground.ids:
            continue
        if _mat_of(o) in SKIP_MATS or (n is not None and float(n.alpha.default) < 0.5):
            continue
        if o.hide_render and not any(a._vis_animated() for a in chain):
            continue
        me = o.data
        nv = len(me.vertices)
        co = np.empty(nv * 3, dtype=np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(np.float64)
        lo, hi = co.min(axis=0), co.max(axis=0)
        person = next((a for a in chain if type(a).__name__ == "Person"), None)
        part = next((a for a in chain if type(a).__name__ == "PartNode"), None)
        is_body = person is not None and part is None and me.as_pointer() in weights and o.as_pointer() in B.skins
        arm = None if is_body else _armature_of(o)
        b = Body()
        b.o, b.own, b.chain, b.root = o, own, chain, chain[-1]
        b.kind = "person" if is_body else "rig" if arm is not None else "rigid"
        b.cable = next((getattr(a, "_cable", None) for a in chain if getattr(a, "_cable", None) is not None), None)
        b.support_only = False
        if b.kind == "rigid" and (float((hi - lo).min()) < 0.03 or float(np.linalg.norm(hi - lo)) > 800):
            if b.cable is None:
                continue                                              # decals, markings, sky domes
            b.support_only = True                                     # a thin cable: something to hang from or touch,
        b.person = person                                             # not an obstacle (see s.cable)
        b.held = part.key if part is not None else None               # which body part carries it (held / worn)
        b.rests = [r for a in chain for r in getattr(a, "_rests", ())]
        b.unit, b.urests = next((a for a in chain if getattr(a, "is_model", False)), None), []
        if b.unit is not None:                                        # an imported model is one body for support:
            k = chain.index(b.unit)                                   # what it (or above) rests on, all its meshes share
            b.rests = [r for a in chain[:k] for r in getattr(a, "_rests", ())]
            b.urests = [r for a in chain[k:] for r in getattr(a, "_rests", ())]
        b.hangs = [h for a in chain for h in getattr(a, "_hangs", ())]
        b.uhangs = []
        if b.unit is not None:
            b.hangs = [h for a in chain[:k] for h in getattr(a, "_hangs", ())]
            b.uhangs = [h for a in chain[k:] for h in getattr(a, "_hangs", ())]
        b.moving = b.kind != "rigid" or not s._static(own)
        b.subject = (b.moving or bool(b.rests) or bool(b.urests) or bool(b.hangs) or bool(b.uhangs)) and not b.support_only
        said = chain[1:] if is_body else chain                        # (a person's own body mesh is never an obstacle flag)
        b.soft = not all(getattr(a, "solid", True) for a in said)     # someone said "passable"
        b.allowed = set()
        for a in chain:
            b.allowed |= set(getattr(a, "_allowed", ()))
        b.ids = {id(a) for a in chain}
        nm = (person.name if person.name != "person" else f"person #{people.index(person) + 1}") if is_body else o.name
        line = (f" (line {(person if is_body else own).src_line})" if getattr(person if is_body else own, "src_line", 0) else "")
        b.name = nm + line
        b.plain = None if is_body or n is None or n is not own else own.name + line    # the name the scene gave it
        b.co, b.lo0, b.hi0 = co, lo, hi
        me.calc_loop_triangles()
        tri = np.empty(len(me.loop_triangles) * 3, dtype=np.int32)
        me.loop_triangles.foreach_get("vertices", tri)
        b.tris = tri.reshape(-1, 3)
        b.closed = None
        b.M = E.full(E.world(o))
        b.Mi = np.linalg.inv(b.M)
        b.scale = np.linalg.norm(b.M[:, :3, 0], axis=1)
        cols = np.linalg.norm(b.M[:, :3, :3], axis=1)                 # [F, 3] length of each local axis in the world
        b.uniform = bool(np.all(cols.max(axis=1) - cols.min(axis=1) <= 1e-5 * np.maximum(cols.max(axis=1), 1e-9)))
        b.still = bool(np.allclose(b.M, b.M[:1], atol=1e-9))           # the same matrix at every sample
        b.vis = np.array([own.eff_vis(t) for t in B.times])
        b.tree, b.posed_tree, b.samp = None, {}, None
        b.bones = None
        # skinning of the whole mesh, on demand (when it is somebody else's target)
        if b.kind == "person":
            W, bones = weights[me.as_pointer()]
            S = B.skins[o.as_pointer()][1].astype(np.float64)
            joints = np.array([person._rest[k][:3, 3] for k in bones])
            from .people import PARENT
            parents = [bones.index(PARENT[k]) if PARENT.get(k) in bones else -1 for k in bones]
            b.bones = list(bones)
        elif b.kind == "rig":
            bones = [x.name for x in arm.data.bones]
            col = {k: i for i, k in enumerate(bones)}
            gmap = [col.get(g.name, -1) for g in o.vertex_groups]
            W = np.zeros((nv, len(bones) + 1))
            for v in me.vertices:
                for g in v.groups:
                    if gmap[g.group] >= 0:
                        W[v.index, gmap[g.group]] = g.weight
            W[W[:, :-1].sum(axis=1) <= 1e-9, -1] = 1.0
            W = W / W.sum(axis=1, keepdims=True)
            S = np.concatenate([_rig_skin(E, o, arm), np.repeat(np.eye(4)[None, None], F, axis=0)], axis=1)
            C = np.linalg.inv(E.full(E.world(arm))) @ b.M
            heads = np.array([list(x.matrix_local.col[3][:3]) for x in arm.data.bones])
            joints = np.concatenate([(np.linalg.inv(C[0])[:3, :3] @ heads.T).T + np.linalg.inv(C[0])[:3, 3], [(lo + hi) / 2]])
            parents = [col[x.parent.name] if x.parent is not None else -1 for x in arm.data.bones] + [-1]
        else:
            W = S = joints = parents = None
        b.W, b.S, b.parents, b.top0, b.jw = W, S, parents, None, None
        if b.subject:
            pick = np.unique(np.concatenate([np.linspace(0, nv - 1, min(nv, 700)).astype(np.int64), np.argsort(co[:, 2])[:160],
                                             co.argmin(axis=0), co.argmax(axis=0)]))
            v = co[pick]
            if S is not None:
                Wp = W[pick]
                top = np.argsort(-Wp, axis=1)[:, :4]
                tw = np.take_along_axis(Wp, top, axis=1)
                tw = tw / tw.sum(axis=1, keepdims=True)
                P = np.zeros((F, len(pick), 3))
                for j in range(top.shape[1]):                         # (fewer than four on a rig of one or two bones)
                    Sj = S[:, top[:, j]]
                    P += tw[None, :, j, None] * (np.einsum("fkab,kb->fka", Sj[:, :, :3, :3], v) + Sj[:, :, :3, 3])
                S0 = S[:, top[:, 0]]
                A = np.einsum("fkab,kb->fka", S0[:, :, :3, :3], joints[top[:, 0]]) + S0[:, :, :3, 3]
                b.top0 = top[:, 0]
                J = np.einsum("fbij,bj->fbi", S[:, :, :3, :3], joints) + S[:, :, :3, 3]          # every joint, posed
                b.jw = np.einsum("fab,fkb->fka", b.M[:, :3, :3], J) + b.M[:, None, :3, 3]
            else:
                # A rigid thing has no bones to anchor its surface to, so each sampled vertex gets a short stub pointing
                # into the thing itself: something that cuts the stub has entered it. The stub must stay inside: at
                # most 6 cm, and never past 45 % of the thing's own thickness there (a rope 1.6 cm thick gets 0.7 cm;
                # a one-sided sheet gets none, and is only ever tested as the thing being entered).
                from mathutils import Vector
                from mathutils.bvhtree import BVHTree
                nr = np.empty(nv * 3, dtype=np.float32)
                me.vertices.foreach_get("normal", nr)
                nr = nr.reshape(-1, 3)[pick].astype(np.float64)
                b.tree = BVHTree.FromPolygons(co.tolist(), b.tris.tolist())
                sc = max(float(b.scale[0]), 1e-6)
                stub = np.zeros(len(pick))
                for i in range(len(pick)):
                    hit = b.tree.ray_cast(Vector(v[i] - nr[i] * 1e-4 / sc), Vector(-nr[i]), 10.0 / sc)
                    if hit[0] is not None:
                        stub[i] = min(0.06 / sc, 0.45 * hit[3])
                P = np.repeat(v[None], F, axis=0)
                A = np.repeat((v - nr * stub[:, None])[None], F, axis=0)
            b.pts = np.einsum("fab,fkb->fka", b.M[:, :3, :3], P) + b.M[:, None, :3, 3]
            b.anc = np.einsum("fab,fkb->fka", b.M[:, :3, :3], A) + b.M[:, None, :3, 3]
            b.lo, b.hi = b.pts.min(axis=1), b.pts.max(axis=1)
        if not b.subject or b.kind == "rigid":
            corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            cw = np.einsum("fab,kb->fka", b.M[:, :3, :3], corners) + b.M[:, None, :3, 3]
            b.lo, b.hi = cw.min(axis=1), cw.max(axis=1)
        out.append(b)
    count = {}                                       # Blender's ".001" suffixes only where the scene's own names clash
    for b in out:
        if b.plain is not None:
            count[b.plain] = count.get(b.plain, 0) + 1
    for b in out:
        if b.plain is not None and count[b.plain] == 1:
            b.name = b.plain
    return out


def _tree(b, f):
    """(BVH, world -> BVH-space matrix, metres per BVH unit, closed?) of body b at baked frame f."""
    from mathutils.bvhtree import BVHTree
    if b.closed is None:
        b.closed = _closed(b.tris.tolist()) if len(b.tris) < 400000 else False
    if b.S is None:
        if b.uniform:
            if b.tree is None:
                b.tree = BVHTree.FromPolygons(b.co.tolist(), b.tris.tolist())
            return b.tree, b.Mi[f], float(b.scale[f]), b.closed        # (world length = local length x scale)
        g = 0 if b.still else f                                      # stretched unevenly (a cable piece, a scaled box):
        if g not in b.posed_tree:                                    # measured on its world-space vertices
            if len(b.posed_tree) > 3:
                b.posed_tree.pop(next(iter(b.posed_tree)))
            p = b.co @ b.M[g][:3, :3].T + b.M[g][:3, 3]
            b.posed_tree[g] = BVHTree.FromPolygons(p.tolist(), b.tris.tolist())
        return b.posed_tree[g], np.eye(4), 1.0, b.closed
    if f not in b.posed_tree:
        if len(b.posed_tree) > 3:
            b.posed_tree.pop(next(iter(b.posed_tree)))
        S = b.S[f]                                                   # [bones, 4, 4]
        v = np.einsum("vb,bij->vij", b.W, S[:, :3, :])
        p = np.einsum("vij,vj->vi", v[:, :, :3], b.co) + v[:, :, 3]
        p = p @ b.M[f][:3, :3].T + b.M[f][:3, 3]
        b.posed_tree[f] = BVHTree.FromPolygons(p.tolist(), b.tris.tolist())
    return b.posed_tree[f], np.eye(4), 1.0, b.closed


def _surf(b, f):
    """World points on body b's surface at baked frame f, for contact: a rigid mesh's vertices and points along its
    edges; a skinned one's sampled posed vertices (dense enough on their own), or None if it has none."""
    if b.S is None:
        if b.samp is None:
            sc = float(np.linalg.norm(b.M[:, :3, :3], axis=1).max())
            ed = edges_of(b.tris)
            b.samp, b.owner = edge_samples(b.co, ed, EDGE_STEP / max(sc, 1e-9), owner=True)
            b.edges = ed
            b.half = 0.5 * np.linalg.norm(b.co[ed[:, 1]] - b.co[ed[:, 0]], axis=1) * sc if len(ed) else np.zeros(0)
            b.samp_w = b.samp @ b.M[0][:3, :3].T + b.M[0][:3, 3] if b.still else None
        if b.samp_w is not None:                                     # (a thing that never moves: worked out once)
            return b.samp_w
        return b.samp @ b.M[f][:3, :3].T + b.M[f][:3, 3]
    return b.pts[f] if b.subject else None


def _surface(b, f, tree3):
    """Surf of body b at frame f (tree3 = (BVH, M, Mi), see measure.tree_of); a posed body: its points only."""
    P = _surf(b, f)
    if b.S is None:
        return Surf(P, *tree3, (b.lo[f], b.hi[f]), nv=len(b.co), edges=b.edges, owner=b.owner, half=b.half, closed=b.closed)
    return Surf(P, None, None, None, (b.lo[f], b.hi[f]))


def _parts(a, b, f, p, k):
    """{name: body part} for the people in a penetration: a's sampled point k (at world p) is the deepest one."""
    from mathutils import Vector
    out = {}
    if a.kind == "person" and a.bones is not None and a.top0 is not None:
        out[a.name] = part_label(a.bones[int(a.top0[k])])
    if b.kind == "person" and b.bones is not None:
        tree, mi, _k, _c = _tree(b, f)
        hit = tree.find_nearest(Vector(mi[:3, :3] @ p + mi[:3, 3]))
        if hit[2] is not None and 0 <= hit[2] < len(b.tris):
            out[b.name] = part_label(b.bones[int(np.argmax(b.W[int(b.tris[hit[2]][0])]))])
    return {n: w for n, w in out.items() if w} or None


def _depths(a, b, f, cand):
    """How far each candidate point of a (indices) is inside b at frame f, in metres."""
    from mathutils import Vector
    tree, mi, k, closed = _tree(b, f)
    P = a.pts[f][cand] @ mi[:3, :3].T + mi[:3, 3]
    A = a.anc[f][cand] @ mi[:3, :3].T + mi[:3, 3]
    out = np.zeros(len(cand))
    through = None
    if a.jw is not None:                                             # limbs whose bones pass through b: everything further
        J = a.jw[f] @ mi[:3, :3].T + mi[:3, 3]                       # down that limb is on the far side
        through = [False] * len(J)
        for _pass in range(2):
            for j, pj in enumerate(a.parents):
                if pj < 0 or through[j]:
                    continue
                if through[pj]:
                    through[j] = True
                    continue
                p, d = Vector(J[pj]), Vector(J[j] - J[pj])
                if d.length > 1e-7 and tree.ray_cast(p, d.normalized(), d.length)[0] is not None:
                    through[j] = True
    for i in range(len(cand)):
        p, q = Vector(A[i]), Vector(P[i])
        d = q - p
        ln = d.length
        depth = 0.0
        if ln > 1e-7:
            loc, nrm, _i, _d = tree.ray_cast(p, d / ln, ln)
            if loc is not None:                                      # the surface point is on the far side of a face of b
                depth = abs((q - loc).dot(nrm))
                if through is None:                                  # a stub: one end of it is inside b, by this much.
                    da = abs((p - loc).dot(nrm))                     # Which end, the face's direction says when b is a
                    depth = (depth if d.dot(nrm) < 0 else da) if closed else min(depth, da)      # closed mesh.
        if through is not None and through[a.top0[cand[i]]]:
            loc, nrm, _i, dist = tree.find_nearest(q)
            if loc is not None:
                depth = max(depth, dist)
        if closed:
            loc, nrm, _i, dist = tree.find_nearest(q)
            if loc is not None and (q - loc).dot(nrm) < 0 and _inside(tree, q):
                depth = max(depth, dist)
        out[i] = depth * k
    return out


def _inside(tree, q):
    """Is q inside the closed mesh? Counted, not guessed: a ray from q crosses the surface an odd number of times.
    (The nearest face's normal alone gets this wrong next to edges and corners, however far away the point is.)"""
    from mathutils import Vector
    votes = 0
    for d in (Vector((0.131, 0.271, 0.954)), Vector((-0.577, 0.211, -0.789))):
        o, n = q.copy(), 0
        for _ in range(64):
            hit = tree.ray_cast(o, d)
            if hit[0] is None:
                break
            n += 1
            o = hit[0] + d * 1e-4
        votes += n & 1
    return votes == 2


def _second(vals):
    """Second-largest value (one stray vertex is not a finding)."""
    if len(vals) < 2:
        return 0.0, -1
    order = np.argsort(vals)
    return float(vals[order[-2]]), int(order[-1])


def measure(s, B, hover=True):
    """-> (rows, info). rows: dict(kind, a, b, value (m), limit (m), t, where, bad_from, bad_to, status).
    hover=False skips the "constant small gap" test (it needs evenly spaced samples)."""
    from .live import _Eval
    from mathutils import Vector
    E = _Eval(B)
    ts = B.times
    F = len(ts)
    ground = Ground(s)
    bodies = _bodies(s, B, E, ground)
    rows = {}

    def put(kind, a, b, value, limit, f, where, declared=False, note="", if_bad=False, worst_note=False, part=None, nearest=None):
        """if_bad: the note describes a failure, so it is dropped when the row ends up within the limit.
        worst_note: the note of the worst moment is kept. part: {name: body part} at the worst moment (a person's)."""
        r = rows.setdefault((kind, a, b), dict(kind=kind, a=a, b=b, value=0.0, limit=limit, t=ts[f], where=None, bad=[], declared=declared,
                                               note=note, if_bad=if_bad))
        if value > r["value"] or r["where"] is None:
            r["value"], r["t"], r["where"] = float(value), float(ts[f]), [round(float(x), 3) for x in where]
            if worst_note:
                r["note"] = note
            if part is not None:
                r["part"] = part
            if nearest is not None:
                r["nearest"] = nearest
        if value > limit:
            r["bad"].append(float(ts[f]))

    subjects = [b for b in bodies if b.subject]

    def tree_of(b, f):
        """(BVH, M, Mi) of body b at frame f (M = None: the tree is in world space)."""
        tree, mi, _k, _c = _tree(b, f)
        if b.S is None and b.uniform:
            return tree, b.M[f], b.Mi[f]
        return tree, None, None

    # ---- penetration between meshes
    for a in subjects:
        for b in bodies:
            if a is b or a.own is b.own or b.support_only:
                continue
            if a.person is not None and a.person is b.person:           # a person and what they hold or wear: see "hands"
                continue
            if a.kind == "rigid" and b.kind == "rigid" and a.root is b.root and not any(r[0] in b.chain for r in a.rests):
                continue                                              # parts of one prop
            if a.unit is not None and a.unit is b.unit and not any(r[0] in b.chain for r in a.rests):
                continue                                              # parts of one imported model
            if a.soft and b.soft:                                     # two passable things (clouds, smoke, foliage)
                continue
            declared = (a.soft or b.soft or bool(a.allowed & b.ids) or bool(b.allowed & a.ids))
            key = tuple(sorted((a.name, b.name)))
            for f in range(F):
                if not (a.vis[f] and b.vis[f]) or np.any(a.hi[f] < b.lo[f] - 0.02) or np.any(a.lo[f] > b.hi[f] + 0.02):
                    continue
                cand = np.nonzero(np.all((a.pts[f] >= b.lo[f] - 0.25) & (a.pts[f] <= b.hi[f] + 0.25), axis=1))[0]
                if len(cand) < 2:
                    continue
                if len(cand) > 360:
                    cand = cand[::len(cand) // 360 + 1]
                d = _depths(a, b, f, cand)
                v, i = _second(d)
                if v > 0.002:
                    put("penetration", key[0], key[1], v, LIMITS["pen"], f, a.pts[f][cand[i]], declared,
                        "declared intended (allow / solid=False): confirm by eye" if declared else "",
                        part=_parts(a, b, f, a.pts[f][cand[i]], cand[i]))
    # ---- sunk into what it is declared to rest on: surface against surface (an edge of one inside the other counts,
    #      as when fork tines run through a crate whose corners are all beside them)
    for a in subjects:
        for surface, t0, t1, tol in a.rests:
            if surface is None:
                continue
            for b in bodies:
                if b is a or id(surface) not in b.ids or b.support_only or (a.soft and b.soft):
                    continue
                declared = (a.soft or b.soft or bool(a.allowed & b.ids) or bool(b.allowed & a.ids))
                key = tuple(sorted((a.name, b.name)))
                for f in range(F):
                    if ts[f] < t0 or (t1 is not None and ts[f] > t1) or not (a.vis[f] and b.vis[f]):
                        continue
                    if np.any(a.hi[f] < b.lo[f] - 0.02) or np.any(a.lo[f] > b.hi[f] + 0.02):
                        continue
                    PA, PB = _surf(a, f), _surf(b, f)
                    A = (PA[box_near(PA, b.lo[f], b.hi[f], 0.02)], *tree_of(a, f)) if a.S is None else (PA, None, None, None)
                    Bq = (PB[box_near(PB, a.lo[f], a.hi[f], 0.02)] if PB is not None else None, *tree_of(b, f))
                    _gap, depth, _gp, dp = contact(A, Bq, 0.25)
                    if depth > 0.002:
                        put("penetration", key[0], key[1], depth, LIMITS["pen"], f, dp, declared,
                            "declared intended (allow / solid=False): confirm by eye" if declared else "")
    # ---- under the ground
    for a in subjects:
        for f in range(F):
            if not a.vis[f]:
                continue
            pts = a.pts[f]
            low = pts[np.argsort(pts[:, 2])[:70]]
            top = pts[int(np.argmax(pts[:, 2]))]
            gt, wt = ground.at(top)
            if wt == "land" and top[2] < gt:                          # all of it is under the ground: out of sight, not a clip
                continue
            d = []
            for p in low:
                g, what = ground.at(p)
                d.append(g - p[2] if what == "land" else 0.0)
            v, i = _second(np.array(d))
            if v > 0.002:
                put("under ground", a.name, "ground", v, LIMITS["ground"], f, low[i])
    # ---- nothing underneath
    def gaps_of(a):
        """Per frame: how far body a is from the ground or from anything else (its own model's other meshes do not count)."""
        gaps = np.full(F, np.nan)
        where = [None] * F
        for f in range(F):
            if not a.vis[f]:
                continue
            pts = a.pts[f]
            low = pts[np.argsort(pts[:, 2])[:10]]
            best, bp, who = math.inf, low[0], None
            for p in low:
                g, what = ground.at(p)
                if g is not None:
                    gap = max(p[2] - g, 0.0)
                    if gap < best:
                        best, bp, who = gap, p, "the ground"
            if best > 0.005:                                         # not on the ground: is it touching anything at all?
                for b in bodies:                                     # (a rope round a snout, a cloth over a back, a lamp on a
                    if b is a or b.own is a.own or not b.vis[f] or (b.person is not None and b.person is a.person):   # ceiling)
                        continue
                    if a.unit is not None and b.unit is a.unit:
                        continue
                    if np.any(a.hi[f] < b.lo[f] - 0.3) or np.any(a.lo[f] > b.hi[f] + 0.3):
                        continue
                    cand = np.nonzero(np.all((pts >= b.lo[f] - 0.3) & (pts <= b.hi[f] + 0.3), axis=1))[0]
                    if not len(cand):
                        continue
                    cand = cand[::len(cand) // 120 + 1]
                    tree, mi, k, _c = _tree(b, f)
                    Q = pts[cand] @ mi[:3, :3].T + mi[:3, 3]
                    for i in range(len(cand)):
                        hit = tree.find_nearest(Vector(Q[i]), best / k + 1e-6)
                        if hit[0] is not None and hit[3] * k < best:
                            best, bp, who = hit[3] * k, pts[cand[i]], b.name
                    if best <= 0.005:
                        break
            if best > 0.005 and a.S is None:                         # still apart: surface against surface, both ways
                best, bp, who = refine(a, f, best, bp, who)
            gaps[f], where[f] = best, (bp, who)
        return gaps, where                                           # where: (point, name of the nearest thing)

    pair_gaps = {}                                                   # (a, b, b-from-a matrix) -> (gap, point in a)

    def refine(a, f, best, bp, who):
        """The smallest gap between rigid body a and anything near it, measured between the two surfaces (vertices
        and edge points of each against the faces of the other). Only ever lowers `best`; looks no further than
        half a metre (beyond that no decision depends on the exact value)."""
        ta = None
        best0 = best
        best = min(best, 0.5)
        for b in bodies:
            if b is a or b.own is a.own or not b.vis[f] or (b.person is not None and b.person is a.person) or b.S is not None:
                continue                                                      # (people and rigs: only as in the first pass -
                #                                                               whoever stands on a thing does not hold it up)
            if a.unit is not None and b.unit is a.unit:
                continue
            if np.any(a.hi[f] < b.lo[f] - best) or np.any(a.lo[f] > b.hi[f] + best):
                continue
            key = None
            if b.S is None:                                          # two rigid things held in the same relative pose
                rel = b.Mi[f] @ a.M[f]                               # (a crate on its forks, a trolley in its group):
                key = (id(a), id(b), np.round(rel[:3] * 1e4).astype(np.int64).tobytes())   # the same answer as last time
                hit_ = pair_gaps.get(key)
                if hit_ is not None:
                    gap, lp = hit_
                    if gap < best:
                        best, bp, who = gap, a.M[f][:3, :3] @ lp + a.M[f][:3, 3], b.name
                    if best <= 0.005:
                        break
                    continue
            if ta is None:
                ta = _surface(a, f, tree_of(a, f))
            tb = _surface(b, f, tree_of(b, f) if b.S is None else None)
            gap, gp = gap_between(ta, tb, 0.5 if key is not None else best, stop=0.005)
            if key is not None:
                pair_gaps[key] = (gap, (a.Mi[f][:3, :3] @ gp + a.Mi[f][:3, 3]) if gp is not None else None)
            if gap < best:
                best, bp, who = gap, gp, b.name
            if best <= 0.005:
                break
        if best >= min(best0, 0.5):
            return best0, bp, who
        return best, bp, who

    def hang_gap(members, support, f):
        """(gap, where, note) of the meshes `members` (one thing) against what they are declared to hang from."""
        if hasattr(support, "pieces") and hasattr(support, "ends"):     # a cable: its nearer end must touch the thing,
            ends = [np.asarray(e, dtype=float) for e in support.ends(ts[f])]
            mine = {id(p) for p in support.pieces} | {id(support)}

            def dist_to(bs, p):
                best = math.inf
                for b in bs:
                    if not b.vis[f] or np.any(p < b.lo[f] - 1.0) or np.any(p > b.hi[f] + 1.0):
                        continue
                    if b.S is not None:                                     # a posed body: its nearest point
                        best = min(best, float(np.linalg.norm(b.pts[f] - p, axis=1).min()))
                        continue
                    tree, M, Mi = tree_of(b, f)
                    d, ins = nearest(tree, p[None], M, Mi, maxd=1.0, closed=bool(b.closed))
                    best = min(best, 0.0 if ins[0] else float(d[0]))
                return best
            to_thing = [dist_to(members, e) for e in ends]
            i = int(np.argmin(to_thing))
            far = ends[1 - i]
            others = [b for b in bodies if b not in members and not (b.ids & mine)]
            d_far = dist_to(others, far)
            g, what = ground.at(far)
            if g is not None and what == "land":
                d_far = min(d_far, max(float(far[2]) - g, 0.0))
            if to_thing[i] >= d_far:
                return to_thing[i], ends[i], "hangs_from(): the cable's end does not reach it"
            return d_far, far, "hangs_from(): the other end of the cable touches nothing"
        sup = [b for b in bodies if id(support) in b.ids and b not in members]
        best, bp = math.inf, None
        for a in members:
            if not a.vis[f]:
                continue
            PA = _surf(a, f)
            for b in sup:
                if not b.vis[f] or np.any(a.hi[f] < b.lo[f] - 1.0) or np.any(a.lo[f] > b.hi[f] + 1.0):
                    continue
                A = _surface(a, f, tree_of(a, f) if a.S is None else None)
                gap, gp = gap_between(A, _surface(b, f, tree_of(b, f) if b.S is None else None), 1.0, stop=0.005)
                if gap < best:
                    best, bp = gap, gp
        if bp is None:
            bp = members[0].pts[f].mean(axis=0) if members[0].subject else (members[0].lo[f] + members[0].hi[f]) / 2
        return best, bp, "hangs_from(): not touching what it hangs from"

    def hanging(name, members, hangs):
        for support, t0, t1, tol in hangs:
            sname = getattr(support, "name", "?") + (f" (line {support.src_line})" if getattr(support, "src_line", 0) else "")
            for f in range(F):
                if ts[f] < t0 or (t1 is not None and ts[f] > t1) or not any(m.vis[f] for m in members):
                    continue
                gap, where, note = hang_gap(members, support, f)
                put("floating", name, sname, min(gap, 9.99), tol, f, where, note=note, if_bad=True, worst_note=True)

    def floating(name, gaps, where, rests, undeclared):
        for surface, t0, t1, tol in rests:                                # declared: must touch throughout
            for f in range(F):
                if np.isnan(gaps[f]) or ts[f] < t0 or (t1 is not None and ts[f] > t1):
                    continue
                put("floating", name, "anything", min(gaps[f], 9.99), tol, f, where[f][0], note="rests_on() declared: touches nothing",
                    nearest=where[f][1],
                    if_bad=True)
        if undeclared and hover:                                          # undeclared: a constant small hover is a mistake
            dt = (ts[1] - ts[0]) if F > 1 else 1.0
            need = max(2, int(round(1.0 / max(dt, 1e-6))))
            run = []
            for f in range(F + 1):
                ok = f < F and not np.isnan(gaps[f]) and LIMITS["float"] < gaps[f] <= 0.5
                if ok:
                    run.append(f)
                    continue
                if len(run) >= need and np.ptp(gaps[run]) < 0.03 and np.all(np.diff(run) == 1):
                    for g in run:
                        put("floating", name, "anything", float(gaps[g]), LIMITS["float"], g, where[g][0], nearest=where[g][1],
                            note="hovers a constant distance from the nearest thing, touching nothing")
                run = []
    units = {}
    for a in subjects:
        if a.held is not None:
            continue
        if a.unit is not None:                                           # a model's meshes: see below
            units.setdefault(id(a.unit), (a.unit, []))[1].append(a)
            if not a.rests and not a.hangs:
                continue
        gaps, where = gaps_of(a)
        floating(a.name, gaps, where, a.rests, not a.rests and not a.hangs and a.unit is None)
        if a.hangs:
            hanging(a.name, [a], a.hangs)
    for unit, members in units.values():                                 # an imported model rests as one body: the truck on
        G, Wh = np.full(F, np.nan), [None] * F                           # its wheels, not its body on the road
        for a in members:
            g, w = gaps_of(a)
            for f in range(F):
                if not np.isnan(g[f]) and (np.isnan(G[f]) or g[f] < G[f]):
                    G[f], Wh[f] = g[f], w[f]
        name = unit.name + (f" (line {unit.src_line})" if getattr(unit, "src_line", 0) else "")
        floating(name, G, Wh, members[0].urests, not members[0].urests and not members[0].uhangs)
        if members[0].uhangs:
            hanging(name, members, members[0].uhangs)
    # ---- hands
    people = [n for n in s._nodes if type(n).__name__ == "Person"]       # same numbering as _bodies and lint
    for pi, pn in enumerate(people):
        if pn.obj is None:
            continue
        palm = (0.0, 0.0, -float(pn.sk.L_HAND) * 0.5)
        tip = (0.0, 0.0, -float(pn.sk.L_HAND))
        who = (pn.name if pn.name != "person" else f"person #{pi + 1}") + (f" (line {pn.src_line})" if pn.src_line else "")
        for b in bodies:                                              # what they hold
            if b.person is not pn or b.held not in ("hand_l", "hand_r"):
                continue
            for f in range(F):
                if not b.vis[f]:
                    continue
                tree, mi, k, _c = _tree(b, f)
                p = pn.part[b.held].world(ts[f], palm)
                loc, nrm, _i, dist = tree.find_nearest(Vector(mi[:3, :3] @ p + mi[:3, 3]))
                if loc is not None:
                    put("hand", who + " " + b.held[-1].upper() + " hand", b.name, dist * k, LIMITS["hand"], f, p, note="holds it")
        for side in "lr":                                             # what they reach for
            for t0, d, t1, bo, fn in pn._reach[side]:
                for f in range(F):
                    t = ts[f]
                    if t < t0 + d or t > t1 or not pn.eff_vis(t):
                        continue
                    tgt = np.asarray(fn(t), dtype=float)
                    hand = pn.part["hand_" + side]
                    gap = min(float(np.linalg.norm(hand.world(t, q) - tgt)) for q in ((0, 0, 0), palm, tip))
                    put("hand", who + " " + side.upper() + " hand", "its reach target", gap, LIMITS["hand"], f, tgt,
                        note="reach(): the hand does not get there", if_bad=True)
    out = []
    for r in rows.values():
        bad = r.pop("bad")
        r["bad_from"], r["bad_to"], r["bad_samples"] = (bad[0], bad[-1], len(bad)) if bad else (None, None, 0)
        over = r["bad_samples"] >= (2 if F > 2 else 1)
        r["status"] = "ok" if not over else ("declared" if r["declared"] else "FAIL")
        if r.pop("if_bad") and r["status"] == "ok":
            r["note"] = ""
        out.append(r)
    return out, dict(bodies=len(bodies), subjects=len(subjects), samples=F)


def merge(a, b):
    """Rows of two passes (coarse, then dense around the worst moments) -> one list, keeping the worst of each."""
    rows = {(r["kind"], r["a"], r["b"]): dict(r) for r in a}
    rank = {"ok": 0, "engine": 1, "declared": 2, "FAIL": 3}
    for r in b:
        k = (r["kind"], r["a"], r["b"])
        o = rows.get(k)
        if o is None:
            rows[k] = dict(r)
            continue
        if r["value"] > o["value"]:
            o["value"], o["t"], o["where"] = r["value"], r["t"], r["where"]
            for k in ("part", "nearest"):
                if r.get(k):
                    o[k] = r[k]
        for key, pick in (("bad_from", min), ("bad_to", max)):
            vals = [x for x in (o[key], r[key]) if x is not None]
            o[key] = pick(vals) if vals else None
        o["bad_samples"] += r["bad_samples"]
        if rank[r["status"]] > rank[o["status"]]:
            o["status"] = r["status"]
            o["note"] = r["note"] or o["note"]
    order = {"FAIL": 0, "declared": 1, "engine": 2, "ok": 3}
    return sorted(rows.values(), key=lambda r: (order[r["status"]], -r["value"] / max(r["limit"], 1e-9)))


def text(rows, info, name):
    """The report as a table."""
    fails = [r for r in rows if r["status"] == "FAIL"]
    decl = [r for r in rows if r["status"] == "declared"]
    eng = [r for r in rows if r["status"] == "engine"]
    lines = [f"physics: {name}  -  {info['subjects']} moving or resting meshes of {info['bodies']}, {info['samples']} moments measured",
             f"{len(fails)} over the limit, {len(decl)} declared intended (still look at them), "
             + (f"{len(eng)} known engine limitation, " if eng else "") + f"{len(rows) - len(fails) - len(decl) - len(eng)} within limits", ""]
    if rows:
        lines.append(f"{'':9s} {'what':13s} {'cm':>6s} {'limit':>6s}  {'worst at':>9s}  {'over the limit':16s} between")
    for r in rows:
        span = "" if r["bad_from"] is None else (f"{r['bad_from']:.1f}-{r['bad_to']:.1f}s" if r["bad_to"] - r["bad_from"] > 0.05 else f"{r['bad_from']:.1f}s")
        w = r["where"] or [0, 0, 0]
        val = "none" if (r["kind"] == "floating" and r["value"] >= 9.9) else f"{r['value'] * 100:.1f}"
        part = r.get("part") or {}
        a, b = (x + (f" ({part[x]})" if part.get(x) else "") for x in (r["a"], r["b"]))
        if r["kind"] == "floating" and r["b"] == "anything" and r.get("nearest") and r["value"] < 9.9 and r["status"] != "ok":
            b += f" (the nearest: {r['nearest']})"
        lines.append(f"{r['status']:9s} {r['kind']:13s} {val:>6s} {r['limit'] * 100:>6.1f}  {r['t']:>8.2f}s  {span:16s} "
                     f"{a}  x  {b}  near ({w[0]:.1f}, {w[1]:.1f}, {w[2]:.1f})" + (f"  [{r['note']}]" if r["note"] else ""))
    return "\n".join(lines)
