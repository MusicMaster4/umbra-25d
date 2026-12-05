"""Mesh builder. Compose primitives into ONE mesh (one object = cheap to animate and render).

    m = Mesh()
    m.box((2, 1, .1), at=(0, 0, .75))            # table top (centred on `at`)
    m.cyl(.05, .75, at=(0, 0, 0))                # leg, base at `at`
    node = scene.add(m, color=GREY)

Conventions: metres, Z up, +Y forward. `at` is the centre for box/sphere and the BASE
centre for cyl/cone/extrude/lathe. `rot` is (pitch_x, roll_y, yaw_z) in degrees.
`paint=` overrides the object colour for those faces; `emit=1` makes them glow (unlit)."""
import math
import numpy as np
from .xform import trs, apply, v3, norm
from .colors import lin
from . import shape as _shape


class Mesh:
    def __init__(self):
        self.v = []       # list of (n,3) arrays
        self.f = []       # list of index tuples (global)
        self.fpaint = []  # per face rgba (alpha 0 = no paint)
        self.femit = []   # per face float
        self.fsmooth = []
        self.fcrease = [] # per face crease angle (degrees): an edge is shaded sharp where its two faces meet at more
        self.nv = 0       # than the smaller of their two angles (38 everywhere = the old whole-mesh behaviour)
        self.fnoink = []  # per face: True = never outlined (decals); kept in step with f by _sync_crease
        self.fcn = []     # per face: None, or one shading normal per corner (decals: the skin's smooth normal)
        self.fthin = []   # per face: 0, or the radius (m) of the thin bar it belongs to (lattice): its outline never
                          # grows wider than a fraction of that on screen (see _add_ink), so far-off bars stay readable
        self._skins = []  # Surface of each body / lathe / hull / wing, in order (see skin())

    # ------------------------------------------------------------------ core
    def _add(self, verts, faces, at=(0, 0, 0), rot=(0, 0, 0), scale=1.0, paint=None, emit=0.0, smooth=True, crease=None,
             noink=False, cnormals=None, thin=0.0):
        verts = np.asarray(verts, dtype=float)
        if not (isinstance(scale, (int, float)) and scale == 1.0):
            verts = verts * np.asarray(scale if not isinstance(scale, (int, float)) else (scale,) * 3, float)
        m = trs(at, rot)
        verts = apply(m, verts)
        base = self.nv
        self.v.append(verts)
        self.nv += len(verts)
        p = lin(paint) if paint is not None else (0.0, 0.0, 0.0, 0.0)
        self._sync_crease()
        base_f = len(self.f)
        if crease is None or isinstance(crease, (int, float)):
            self.fcrease += [_DEFAULT_CREASE if crease is None else float(crease)] * len(faces)
        else:
            if len(crease) != len(faces):
                raise ValueError("Mesh._add: one crease per face")
            self.fcrease += [float(c) for c in crease]
        self.fnoink += [bool(noink)] * len(faces)
        if isinstance(thin, (int, float)):
            self.fthin += [float(thin)] * len(faces)
        else:
            if len(thin) != len(faces):
                raise ValueError("Mesh._add: one thin radius per face")
            self.fthin += [float(x) for x in thin]
        if cnormals is None:
            self.fcn += [None] * len(faces)
        else:
            cw = _xf_normals(np.asarray(cnormals, float), m[:3, :3])
            self.fcn += [tuple(map(tuple, cw[list(f)])) for f in faces]
        flat_caps = smooth and crease is not None and not isinstance(crease, (int, float))
        for k, f in enumerate(faces):
            self.f.append(tuple(base + i for i in f))
            self.fpaint.append(p)
            self.femit.append(float(emit))
            # a face with crease <= 1 is a flat cap: shade it flat, so long or zero-area cap triangles never tilt it
            self.fsmooth.append(False if flat_caps and self.fcrease[base_f + k] <= 1.0 else smooth)
        return self

    def _sync_crease(self):
        """Keep fcrease / fnoink one-per-face even when faces were added by hand (models.py builds Meshes field by field)."""
        if len(self.fcrease) != len(self.f):
            self.fcrease = (self.fcrease + [_DEFAULT_CREASE] * len(self.f))[:len(self.f)]
        ni = getattr(self, "fnoink", None)
        if ni is None or len(ni) != len(self.f):
            self.fnoink = ((ni or []) + [False] * len(self.f))[:len(self.f)]
        th = getattr(self, "fthin", None)
        if th is None or len(th) != len(self.f):
            self.fthin = ((th or []) + [0.0] * len(self.f))[:len(self.f)]
        cn = getattr(self, "fcn", None)
        if cn is None or len(cn) != len(self.f):
            self.fcn = ((cn or []) + [None] * len(self.f))[:len(self.f)]

    def _crease_of(self, other):
        return other.fcrease if len(getattr(other, "fcrease", ())) == len(other.f) else [_DEFAULT_CREASE] * len(other.f)

    def _cn_of(self, other, M3, flip=False):
        cn = getattr(other, "fcn", None)
        if cn is None or len(cn) != len(other.f) or not any(c is not None for c in cn):
            return [None] * len(other.f)
        out = []
        for c in cn:
            if c is None:
                out.append(None)
                continue
            a = _xf_normals(np.asarray(c, float), M3)
            out.append(tuple(map(tuple, a[::-1] if flip else a)))
        return out

    def _noink_of(self, other):
        ni = getattr(other, "fnoink", None)
        return list(ni) if ni is not None and len(ni) == len(other.f) else [False] * len(other.f)

    def _thin_of(self, other, k=1.0):
        th = getattr(other, "fthin", None)
        return [x * k for x in th] if th is not None and len(th) == len(other.f) else [0.0] * len(other.f)

    def add(self, other, at=(0, 0, 0), rot=(0, 0, 0), scale=1.0):
        """Merge another Mesh builder (transformed) into this one."""
        if not other.v:
            return self
        verts = np.concatenate(other.v)
        if not (isinstance(scale, (int, float)) and scale == 1.0):
            verts = verts * np.asarray(scale if not isinstance(scale, (int, float)) else (scale,) * 3, float)
        verts = apply(trs(at, rot), verts)
        base = self.nv
        self.v.append(verts)
        self.nv += len(verts)
        self._sync_crease()
        self.fcrease += list(self._crease_of(other))
        self.fnoink += self._noink_of(other)
        self.fthin += self._thin_of(other, float(np.max(scale)) if not isinstance(scale, (int, float)) else float(scale))
        M3 = trs(at, rot)[:3, :3]
        if not (isinstance(scale, (int, float)) and scale == 1.0):
            M3 = M3 @ np.diag(np.asarray(scale if not isinstance(scale, (int, float)) else (scale,) * 3, float))
        self.fcn += self._cn_of(other, M3)
        for f, p, e, s in zip(other.f, other.fpaint, other.femit, other.fsmooth):
            self.f.append(tuple(base + i for i in f))
            self.fpaint.append(p); self.femit.append(e); self.fsmooth.append(s)
        return self

    def bounds(self):
        """(lo, hi): the corners of the box around everything added so far, in this Mesh's own coordinates
        (two numpy arrays (x, y, z)). An empty Mesh gives two zero vectors."""
        if not self.v:
            return np.zeros(3), np.zeros(3)
        v = np.concatenate(self.v)
        return v.min(axis=0), v.max(axis=0)

    def size(self):
        """(x, y, z) extent of everything added so far, in metres (0, 0, 0 for an empty Mesh)."""
        lo, hi = self.bounds()
        return tuple(float(x) for x in hi - lo)

    # ------------------------------------------------------------------ primitives
    def box(self, size=(1, 1, 1), at=(0, 0, 0), rot=(0, 0, 0), bottom=False, taper=1.0, bevel=0.0, **kw):
        """Box centred on `at` (bottom=True: sits on `at`). taper<1 narrows the top (roofs, plinths).
        bevel = chamfer width in metres on every edge (upholstery, machined parts; gives soft double edges when outlined)."""
        if isinstance(size, (int, float)):
            size = (size,) * 3
        elif len(size) != 3:
            raise ValueError(f"box(size={tuple(size)!r}): size is one number (a cube) or (x, y, z) full widths in metres")
        x, y, z = size[0] / 2, size[1] / 2, size[2] / 2
        if bevel > 0:
            b = min(bevel, x * 0.45, y * 0.45, z * 0.45)
            zo = z if bottom else 0.0
            verts, idx, faces = [], {}, []

            def vi(p):
                if p not in idx:
                    idx[p] = len(verts)
                    verts.append((p[0], p[1], p[2] + zo))
                return idx[p]
            sg = (-1, 1)
            for s_ in sg:                                            # six main faces
                faces.append(tuple(vi((a * (x - b), c * (y - b), s_ * z)) for a, c in ((-1, -1), (1, -1), (1, 1), (-1, 1))))
                faces.append(tuple(vi((a * (x - b), s_ * y, c * (z - b))) for a, c in ((-1, -1), (1, -1), (1, 1), (-1, 1))))
                faces.append(tuple(vi((s_ * x, a * (y - b), c * (z - b))) for a, c in ((-1, -1), (1, -1), (1, 1), (-1, 1))))
            for a in sg:                                             # twelve edge strips
                for c in sg:
                    faces.append((vi((-(x - b), a * (y - b), c * z)), vi((x - b, a * (y - b), c * z)),
                                  vi((x - b, a * y, c * (z - b))), vi((-(x - b), a * y, c * (z - b)))))
                    faces.append((vi((a * (x - b), -(y - b), c * z)), vi((a * (x - b), y - b, c * z)),
                                  vi((a * x, y - b, c * (z - b))), vi((a * x, -(y - b), c * (z - b)))))
                    faces.append((vi((a * (x - b), c * y, -(z - b))), vi((a * (x - b), c * y, z - b)),
                                  vi((a * x, c * (y - b), z - b)), vi((a * x, c * (y - b), -(z - b)))))
            for a in sg:                                             # eight corners
                for c in sg:
                    for d in sg:
                        faces.append((vi((a * (x - b), c * (y - b), d * z)), vi((a * (x - b), c * y, d * (z - b))),
                                      vi((a * x, c * (y - b), d * (z - b)))))
            return self._add(verts, faces, at, rot, smooth=False, **kw)
        t = taper
        zo = z if bottom else 0.0
        verts = [(-x, -y, -z + zo), (x, -y, -z + zo), (x, y, -z + zo), (-x, y, -z + zo),
                 (-x * t, -y * t, z + zo), (x * t, -y * t, z + zo), (x * t, y * t, z + zo), (-x * t, y * t, z + zo)]
        faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        return self._add(verts, faces, at, rot, smooth=False, **kw)

    def plane(self, size=(1, 1), at=(0, 0, 0), rot=(0, 0, 0), **kw):
        """Flat quad in XY facing +Z."""
        if isinstance(size, (int, float)):
            size = (size, size)
        x, y = size[0] / 2, size[1] / 2
        return self._add([(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0)], [(0, 1, 2, 3)], at, rot, smooth=False, **kw)

    def cyl(self, r=0.5, h=1.0, at=(0, 0, 0), rot=(0, 0, 0), seg=24, r2=None, cap=True, centered=False, **kw):
        """Cylinder along +Z with base at `at`. r2 = top radius (0 -> cone)."""
        r2 = r if r2 is None else r2
        z0 = -h / 2 if centered else 0.0
        verts, faces = [], []
        for i in range(seg):
            a = 2 * math.pi * i / seg
            c, s = math.cos(a), math.sin(a)
            verts.append((r * c, r * s, z0))
            verts.append((max(r2, 1e-5) * c, max(r2, 1e-5) * s, z0 + h))
        for i in range(seg):
            j = (i + 1) % seg
            faces.append((2 * i, 2 * j, 2 * j + 1, 2 * i + 1))
        if cap:
            faces.append(tuple(2 * i for i in reversed(range(seg))))
            if r2 > 1e-4:
                faces.append(tuple(2 * i + 1 for i in range(seg)))
        return self._add(verts, faces, at, rot, **kw)

    def cone(self, r=0.5, h=1.0, at=(0, 0, 0), rot=(0, 0, 0), seg=24, **kw):
        """Cone standing on `at` (base centre), point toward +Z."""
        return self.cyl(r, h, at, rot, seg, r2=0.0, **kw)

    def sphere(self, r=0.5, at=(0, 0, 0), rot=(0, 0, 0), seg=20, rings=None, scale=1.0, **kw):
        """UV sphere centred on `at`; scale=(x, y, z) squashes it into an ellipsoid. crease=180 shades it smooth
        whatever its seg (default: the classic 38 deg crease, like every primitive)."""
        rings = rings or max(seg // 2, 4)
        verts = [(0, 0, r)]
        for i in range(1, rings):
            ph = math.pi * i / rings
            for j in range(seg):
                th = 2 * math.pi * j / seg
                verts.append((r * math.sin(ph) * math.cos(th), r * math.sin(ph) * math.sin(th), r * math.cos(ph)))
        verts.append((0, 0, -r))
        faces = []
        for j in range(seg):
            faces.append((0, 1 + j, 1 + (j + 1) % seg))
        for i in range(rings - 2):
            a, b = 1 + i * seg, 1 + (i + 1) * seg
            for j in range(seg):
                k = (j + 1) % seg
                faces.append((a + j, b + j, b + k, a + k))
        last = len(verts) - 1
        a = 1 + (rings - 2) * seg
        for j in range(seg):
            faces.append((a + j, last, a + (j + 1) % seg))
        return self._add(verts, faces, at, rot, scale=scale, **kw)

    def rock(self, r=0.5, at=(0, 0, 0), rot=(0, 0, 0), scale=1.0, jitter=0.25, seed=0, sub=1, **kw):
        """Faceted low-poly blob (icosphere + jitter): rocks, debris, smoke puffs, tree crowns."""
        t = (1 + 5 ** 0.5) / 2
        verts = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t),
                 (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
        faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2),
                 (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5),
                 (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
        verts = [norm(v) for v in verts]
        for _ in range(sub):
            cache, nf = {}, []

            def mid(a, b):
                k = (min(a, b), max(a, b))
                if k not in cache:
                    verts.append(norm((verts[a] + verts[b]) / 2))
                    cache[k] = len(verts) - 1
                return cache[k]
            for a, b, c in faces:
                ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
                nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
            faces = nf
        rng = np.random.default_rng(seed)
        verts = np.array(verts) * r * (1 + rng.uniform(-jitter, jitter, (len(verts), 1)))
        kw.setdefault("smooth", False)
        return self._add(verts, faces, at, rot, scale=scale, **kw)

    def extrude(self, pts, h=1.0, at=(0, 0, 0), rot=(0, 0, 0), holes=(), taper=1.0, bevel=0.0, round=0.0, pivot=None, **kw):
        """Extrude a 2D polygon [(x, y), ...] (any winding, concave ok) up +Z by h from `at`. holes = list of inner
        outlines cut through it; taper < 1 shrinks the top toward `pivot`: "centre" (the outline's own centroid -
        the default with bevel= / round=), "origin" (x = y = 0 - the default without them) or a point (x, y).
        bevel = chamfer width (m) on the top and bottom edges, round = radius (m) of rounded top and bottom edges
        (3 segments; smooth-shaded) - the outline is inset at the rims with mitred corners, holes too. Keep it below
        half the narrowest part of the outline. Bevelled / rounded edges catch a bright rim and make machined plates,
        table tops, signs, tiles, soap bars and cushions read as solid objects:
            m.extrude(fillet([(-.6, -.4), (.6, -.4), (.6, .4), (-.6, .4)], .1), .05, round=.02)   # a rounded tablet
            m.extrude(curve(outline, closed=True), .04, bevel=.006, holes=[sound_hole])           # a guitar top
        (To push an outline ACROSS instead - a side profile made into a car body - use slab().)"""
        if bevel > 0 or round > 0:
            self._chk_outline(pts, "extrude")
            segs = 3 if round > 0 else 1
            b = float(round if round > 0 else bevel)
            lv = _round_levels(0.0, float(h), b, segs)
            verts, faces, cr = _levels_solid(pts, holes, lv, "extrude")
            if taper != 1.0 and h:
                c = np.array(_pivot(pts, "centre" if pivot is None else pivot))
                k = 1.0 + (taper - 1.0) * verts[:, 2:3] / float(h)
                verts = np.concatenate([c + (verts[:, :2] - c) * k, verts[:, 2:3]], axis=1)
            kw.setdefault("smooth", True)
            c = kw.pop("crease", 40.0)
            return self._add(verts, faces, at, rot, crease=[c if x is None else x for x in cr], **kw)
        from mathutils import Vector
        from mathutils.geometry import tessellate_polygon
        loops = [list(pts)] + [list(hh) for hh in holes]
        flat = [p for lp in loops for p in lp]
        n = len(flat)
        tris = tessellate_polygon([[Vector((p[0], p[1], 0)) for p in lp] for lp in loops])
        if pivot is None or pivot == "origin":
            verts = [(p[0], p[1], 0.0) for p in flat] + [(p[0] * taper, p[1] * taper, h) for p in flat]
        else:
            cx, cy = _pivot(pts, pivot)
            verts = [(p[0], p[1], 0.0) for p in flat] + [(cx + (p[0] - cx) * taper, cy + (p[1] - cy) * taper, h) for p in flat]
        faces = []
        for a, b, c in tris:
            # orient: bottom faces down, top faces up
            ax, ay = flat[a]; bx, by = flat[b]; cx, cy = flat[c]
            ccw = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) > 0
            if ccw:
                faces.append((a, c, b)); faces.append((a + n, b + n, c + n))
            else:
                faces.append((a, b, c)); faces.append((a + n, c + n, b + n))
        off = 0
        for lp in loops:
            m = len(lp)
            area = sum(lp[i][0] * lp[(i + 1) % m][1] - lp[(i + 1) % m][0] * lp[i][1] for i in range(m))
            outer = lp is loops[0]
            for i in range(m):
                a, b = off + i, off + (i + 1) % m
                quad = (a, b, b + n, a + n)
                if (area > 0) != outer:
                    quad = quad[::-1]
                faces.append(quad)
            off += m
        kw.setdefault("smooth", False)
        return self._add(verts, faces, at, rot, **kw)

    def lathe(self, profile, at=(0, 0, 0), rot=(0, 0, 0), seg=24, curve=False, arc=360.0, start=0.0, n=None, **kw):
        """Revolve [(radius, z), ...] around Z, base at `at`. Bottle, vase, tower, rocket body, dome, nacelle, wheel hub...
        Without curve the points are joined by straight lines (cones and cylinders).
        curve=True runs a smooth spline THROUGH the points (see curve(): about n points in all, default 8 per span);
        a point written (r, z, "corner") stays a sharp corner, and the profile's two ends always do. 5-8 points then
        give a fair bottle, nose cone or engine nacelle:
            m.lathe([(0, 0), (.33, 0, "corner"), (.35, .55), (.14, .85), (.12, 1.25, "corner"), (0, 1.25)], curve=True, seg=32)
        arc < 360 revolves only that many degrees from angle `start` (0 = +X, counter-clockwise) and closes the two cut
        faces: half domes, cut-away views, quarter-round mouldings, apses, half pipes.
        Points on the axis (r = 0) close the shape to a single point. seg = segments around."""
        if not curve and arc >= 359.999 and not any(len(tuple(p)) != 2 for p in profile):
            prof = [(max(float(r), 0.0), float(z)) for r, z in profile]
            self._skin_add(Surface(self, "lathe", lambda p=prof, sg=int(seg): _lathe_rings(p, sg, 360.0, 0.0), _LATHE_FRAME,
                                   at, rot, by="angle"))
            return self._lathe_lines(profile, at, rot, seg, **kw)
        pts, _ = _shape._pts(profile, "lathe")
        if len(pts[0]) != 2:
            raise ValueError("lathe: the profile is [(radius, z), ...] - 2 numbers per point (optionally \"corner\" 3rd)")
        prof = _shape.curve(profile, n=n) if curve else pts
        if len(prof) < 2:
            raise ValueError(f"lathe: the profile needs at least 2 points, got {len(prof)}")
        full = float(arc) >= 359.999
        self._skin_add(Surface(self, "lathe", lambda p=list(prof), sg=max(3, int(seg)), a=float(arc), st=float(start):
                               _lathe_rings(p, sg, a, st), _LATHE_FRAME, at, rot, closed=full, by="angle"))
        return self._lathe_new(prof, at, rot, seg, float(arc), float(start), **kw)

    def _lathe_lines(self, profile, at=(0, 0, 0), rot=(0, 0, 0), seg=24, **kw):
        """The original straight-line lathe (kept byte-identical: the mesh cache is keyed on geometry)."""
        prof = [(max(float(r), 0.0), float(z)) for r, z in profile]
        verts, faces = [], []
        for r, z in prof:
            for j in range(seg):
                a = 2 * math.pi * j / seg
                verts.append((max(r, 1e-5) * math.cos(a), max(r, 1e-5) * math.sin(a), z))
        up = prof[-1][1] >= prof[0][1]
        for i in range(len(prof) - 1):
            for j in range(seg):
                k = (j + 1) % seg
                q = (i * seg + j, i * seg + k, (i + 1) * seg + k, (i + 1) * seg + j)
                faces.append(q if up else q[::-1])
        if prof[0][0] > 1e-4:
            c = tuple(range(seg))
            faces.append(c[::-1] if up else c)
        if prof[-1][0] > 1e-4:
            c = tuple((len(prof) - 1) * seg + j for j in range(seg))
            faces.append(c if up else c[::-1])
        return self._add(verts, faces, at, rot, **kw)

    def loft(self, rings, at=(0, 0, 0), rot=(0, 0, 0), cap=True, **kw):
        """Skin through a list of rings (each a list of 3D points, same count, same winding)."""
        n = len(rings[0])
        verts = [p for ring in rings for p in ring]
        faces = []
        for i in range(len(rings) - 1):
            for j in range(n):
                k = (j + 1) % n
                faces.append((i * n + j, i * n + k, (i + 1) * n + k, (i + 1) * n + j))
        if cap:
            faces.append(tuple(reversed(range(n))))
            faces.append(tuple((len(rings) - 1) * n + j for j in range(n)))
        return self._add(verts, faces, at, rot, **kw)

    def tube(self, path, r=0.02, seg=8, at=(0, 0, 0), rot=(0, 0, 0), r_end=None, **kw):
        """Round tube along 3D points (pipes, cables, rails, limbs). crease=60 shades a low-seg tube round (only the
        end caps hard; default: the classic 38 deg crease)."""
        pts = np.array([v3(p) for p in path])
        if len(pts) < 2:
            return self
        rings = []
        prev_u = None
        for i, p in enumerate(pts):
            d = norm(pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)])
            ref = np.array([0, 0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0, 0])
            u = norm(np.cross(ref, d)) if prev_u is None else norm(prev_u - d * np.dot(prev_u, d))
            if np.linalg.norm(u) < 1e-6:
                u = norm(np.cross(ref, d))
            w = np.cross(d, u)
            prev_u = u
            rr = r if r_end is None else r + (r_end - r) * i / (len(pts) - 1)
            rings.append([p + rr * (math.cos(2 * math.pi * j / seg) * u + math.sin(2 * math.pi * j / seg) * w)
                          for j in range(seg)])
        return self.loft(rings, at, rot, **kw)

    def capsule(self, r0, r1, length, at=(0, 0, 0), rot=(0, 0, 0), seg=14, sx=1.0, sy=1.0, bulge=0.0, **kw):
        """Tapered rounded limb pointing DOWN -Z from `at` (r0 at top, r1 at bottom)."""
        prof = []
        k = 5
        for i in range(k + 1):                       # bottom cap
            a = math.pi / 2 * i / k
            prof.append((r1 * math.sin(a), -length - r1 * math.cos(a)))
        steps = 6
        for i in range(1, steps):
            u = i / steps
            rr = r1 + (r0 - r1) * u + bulge * math.sin(math.pi * u)
            prof.append((rr, -length + length * u))
        for i in range(k + 1):                       # top cap
            a = math.pi / 2 * i / k
            prof.append((r0 * math.cos(a), r0 * math.sin(a)))
        b = Mesh().lathe(prof, seg=seg)
        self.add(b, at, rot, scale=(sx, sy, 1.0))
        n = len(b.f)
        if kw.get("paint") is not None or kw.get("emit"):
            p = lin(kw["paint"]) if kw.get("paint") is not None else (0, 0, 0, 0)
            for i in range(1, n + 1):
                self.fpaint[-i] = p; self.femit[-i] = float(kw.get("emit", 0.0))
        return self

    def terrain(self, size=(40, 40), res=(48, 48), height=None, at=(0, 0, 0), **kw):
        """Height-field grid. height(x, y) -> z. Faceted by default (low-poly look)."""
        nx, ny = res
        sx, sy = size
        verts = []
        for j in range(ny + 1):
            for i in range(nx + 1):
                x, y = -sx / 2 + sx * i / nx, -sy / 2 + sy * j / ny
                verts.append((x, y, height(x, y) if height else 0.0))
        faces = []
        for j in range(ny):
            for i in range(nx):
                a = j * (nx + 1) + i
                b, c, d = a + 1, a + nx + 2, a + nx + 1
                if (i + j) % 2:
                    faces += [(a, b, c), (a, c, d)]
                else:
                    faces += [(a, b, d), (b, c, d)]
        kw.setdefault("smooth", False)
        return self._add(verts, faces, at, **kw)

    def array(self, part, count, step=(1, 0, 0), at=(0, 0, 0)):
        """Repeat another Mesh `count` times, offset by `step` each time."""
        step, at = v3(step), v3(at)
        for i in range(count):
            self.add(part, at=at + step * i)
        return self

    # ------------------------------------------------------------------ more primitives (for props the kit lacks)
    def poly(self, verts, faces, at=(0, 0, 0), rot=(0, 0, 0), smooth=False, **kw):
        """Raw polygons, placed at `at`: verts = [(x, y, z), ...], faces = [(i, j, k, ...), ...] (indices into verts,
        counter-clockwise seen from outside). Closed shells are re-wound outward on build, so winding mistakes there
        are forgiven; an open sheet keeps the winding you give it. Takes paint= / emit= like every primitive."""
        return self._add(verts, faces, at, rot, smooth=smooth, **kw)

    def torus(self, r=0.5, minor=0.05, at=(0, 0, 0), rot=(0, 0, 0), arc=360.0, start=0.0, seg=None, sides=12, **kw):
        """Ring CENTRED on `at`, lying in the XY plane around +Z: `r` = radius of the centre line, `minor` = radius of
        the tube. arc < 360 makes a closed-off bend (a pipe elbow) from angle `start` (0 = +X) counter-clockwise.
        Wheels' tyres, hoops, rings, handles, elbows; stand it up with rot=(90, 0, 0)."""
        arc = max(min(float(arc), 360.0), 1.0)
        full = arc >= 359.999
        seg = seg or max(8, int(round(48 * arc / 360.0)))
        n = seg if full else seg + 1
        verts, faces = [], []
        for i in range(n):
            a = math.radians(start + arc * i / seg)
            c, s_ = math.cos(a), math.sin(a)
            for j in range(sides):
                b = 2 * math.pi * j / sides
                rr = r + minor * math.cos(b)
                verts.append((rr * c, rr * s_, minor * math.sin(b)))
        for i in range(seg):
            i2 = (i + 1) % n
            for j in range(sides):
                k = (j + 1) % sides
                faces.append((i * sides + j, i2 * sides + j, i2 * sides + k, i * sides + k))
        if not full:                                         # caps on the two cut ends
            faces.append(tuple(range(sides)))
            faces.append(tuple((n - 1) * sides + j for j in reversed(range(sides))))
        return self._add(verts, faces, at, rot, **kw)

    def arc(self, r=1.0, angle=90.0, width=0.2, h=0.05, at=(0, 0, 0), rot=(0, 0, 0), start=0.0, seg=None, **kw):
        """Flat curved band with its BASE on `at` (the centre of the circle), rising +Z by h: centre-line radius `r`,
        radial `width`, from angle `start` (0 = +X) counter-clockwise through `angle` degrees. width >= 2 r gives a
        pie slice; angle=360 a flat ring (washer, track, dial). Curved kerbs, rails, gauge faces, arches (stood up)."""
        angle = max(min(float(angle), 360.0), 0.5)
        r0, r1 = max(r - width / 2.0, 0.0), r + width / 2.0
        seg = seg or max(6, int(round(64 * angle / 360.0)))
        if angle >= 359.999:
            outer = [(r1 * math.cos(2 * math.pi * i / seg), r1 * math.sin(2 * math.pi * i / seg)) for i in range(seg)]
            if r0 < 1e-6:
                return self.extrude(outer, h, at, rot, **kw)
            inner = [(r0 * math.cos(2 * math.pi * i / seg), r0 * math.sin(2 * math.pi * i / seg)) for i in range(seg)]
            return self.extrude(outer, h, at, rot, holes=[inner[::-1]], **kw)
        ang = [math.radians(start + angle * i / seg) for i in range(seg + 1)]
        pts = [(r1 * math.cos(a), r1 * math.sin(a)) for a in ang]
        if r0 < 1e-6:
            pts.append((0.0, 0.0))
        else:
            pts += [(r0 * math.cos(a), r0 * math.sin(a)) for a in reversed(ang)]
        return self.extrude(pts, h, at, rot, **kw)

    def prism(self, pts, length=1.0, at=(0, 0, 0), rot=(0, 0, 0), axis="x", **kw):
        """A 2D profile pushed straight along `axis`, CENTRED on `at` along that axis: axis="x" takes pts as (y, z),
        "y" as (x, z), "z" as (x, y). Any polygon (concave ok): I-beams, rails, gutters, roof ridges, ramps, steps."""
        sub = Mesh().extrude(pts, length, at=(0, 0, -length / 2.0), smooth=kw.pop("smooth", False))
        v = np.concatenate(sub.v)
        if axis == "x":
            v = v[:, [2, 0, 1]]                              # (u, v, w) -> (w, u, v): a rotation, winding kept
            faces = sub.f
        elif axis == "y":
            v = v[:, [0, 2, 1]]                              # (u, v, w) -> (u, w, v): a mirror, winding reversed
            faces = [f[::-1] for f in sub.f]
        elif axis == "z":
            faces = sub.f
        else:
            raise ValueError("prism axis: 'x', 'y' or 'z'")
        return self._add(v, faces, at, rot, smooth=False, **kw)

    def wedge(self, size=(1, 1, 1), at=(0, 0, 0), rot=(0, 0, 0), **kw):
        """Ramp with its BASE on `at` (centred in x and y): size = (width x, depth y, height z); the slope rises toward
        +Y (low edge at -Y on the ground, the tall face at +Y). Ramps, loading wedges, door stops, roof halves."""
        if isinstance(size, (int, float)):
            size = (size,) * 3
        x, y, z = size[0] / 2.0, size[1] / 2.0, float(size[2])
        verts = [(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0), (-x, y, z), (x, y, z)]
        faces = [(0, 3, 2, 1), (3, 4, 5, 2), (0, 1, 5, 4), (0, 4, 3), (1, 2, 5)]
        return self._add(verts, faces, at, rot, smooth=False, **kw)

    def frame(self, size=(1.0, 1.0), bar=0.06, depth=None, at=(0, 0, 0), rot=(0, 0, 0), bottom=True, **kw):
        """Hollow rectangle standing upright in the XZ plane with its BOTTOM centre on `at`: size = (outer width,
        outer height), `bar` = width of the sides, `depth` = thickness along Y (default = bar). bottom=False leaves
        the bottom bar out: a gantry, goal, door frame or arch. Window and picture frames, portal cranes."""
        w, hh = (size, size) if isinstance(size, (int, float)) else size
        d = bar if depth is None else depth
        x, b = w / 2.0, min(bar, w / 2.0 - 1e-3, hh / 2.0 - 1e-3)
        if bottom:
            outer = [(-x, 0), (x, 0), (x, hh), (-x, hh)]
            hole = [(-x + b, b), (-x + b, hh - b), (x - b, hh - b), (x - b, b)]
            sub = Mesh().extrude(outer, d, holes=[hole])
        else:
            sub = Mesh().extrude([(-x, 0), (-x + b, 0), (-x + b, hh - b), (x - b, hh - b), (x - b, 0), (x, 0), (x, hh), (-x, hh)], d)
        return self._place(sub, at, rot, (90, 0, 0), (0, d / 2.0, 0), **kw)

    def truss(self, a=(0, 0, 0), b=(0, 0, 3), width=0.5, bays=None, section="square", chord=None, lace=None,
              pattern="zigzag", rungs=True, up=None, at=(0, 0, 0), rot=(0, 0, 0), seg=8, **kw):
        """Lattice beam whose centre line runs from `a` to `b` (both relative to `at`): chords along it plus lacing.
        section: "square" (4 chords, a crane mast), "triangle" (3 chords, apex toward `up`: a crane jib) or "flat"
        (2 chords one above the other: a girder, a ladder laid on edge). width = section size; bays = panels along it
        (default: about square panels); chord / lace = tube radii (default 4.5 % and 2.5 % of width); pattern =
        "zigzag" (Warren) | "x" (cross-braced) | "none"; rungs = struts across at every panel joint. up = which way the
        section's top faces (default +Z, or +Y for an upright beam). Masts, jibs, pylons, bridges, gantries, towers.
        Where the chords are (tube CENTRES, so the outside is one chord radius further out): "square" at +-width/2
        both ways from the centre line; "triangle" two at -0.29 width and the apex at +0.58 width along `up`, +-width/2
        across; "flat" at +-width/2 along `up`. The beam ends exactly at `a` and `b`: what sits on it or hangs under
        it must reach those tubes (a top plate at b, a trolley at -0.29 width - chord radius under a triangle jib)."""
        a, b = v3(a), v3(b)
        d = b - a
        L = float(np.linalg.norm(d))
        if L < 1e-6:
            return self
        d = d / L
        upv = np.array([0, 0, 1.0]) if up is None else norm(v3(up))
        if abs(float(np.dot(upv, d))) > 0.9:
            upv = np.array([0, 1.0, 0]) if up is None or abs(d[1]) < 0.9 else np.array([1.0, 0, 0])
        sv = norm(np.cross(d, upv))
        vv = np.cross(sv, d)
        w = float(width)
        if section == "square":
            cs = [(-w / 2, -w / 2), (w / 2, -w / 2), (w / 2, w / 2), (-w / 2, w / 2)]
            sides = [(0, 1), (1, 2), (2, 3), (3, 0)]
        elif section == "triangle":
            hgt = w * math.sqrt(3) / 2
            cs = [(-w / 2, -hgt / 3), (w / 2, -hgt / 3), (0.0, 2 * hgt / 3)]
            sides = [(0, 1), (1, 2), (2, 0)]
        elif section == "flat":
            cs = [(0.0, -w / 2), (0.0, w / 2)]
            sides = [(0, 1)]
        else:
            raise ValueError("truss section: 'square', 'triangle' or 'flat'")
        n = int(bays) if bays else max(1, int(round(L / max(w, 1e-6))))
        rc = 0.045 * w if chord is None else float(chord)
        rl = 0.025 * w if lace is None else float(lace)
        pk = {k: kw[k] for k in ("paint", "emit") if k in kw}
        sub = Mesh()

        def P(i, k):                                         # corner k at panel joint i
            u = L * i / n
            return a + d * u + sv * cs[k][0] + vv * cs[k][1]
        ls = max(5, seg - 2)
        for k in range(len(cs)):
            sub.tube([P(0, k), P(n, k)], r=rc, seg=seg, **pk)
        for i in range(n + 1):
            if rungs:
                for p, q in sides:
                    sub.tube([P(i, p), P(i, q)], r=rl, seg=ls, **pk)
            if i == n:
                continue
            for j, (p, q) in enumerate(sides):
                if pattern == "x":
                    sub.tube([P(i, p), P(i + 1, q)], r=rl * 0.8, seg=ls, **pk)
                    sub.tube([P(i, q), P(i + 1, p)], r=rl * 0.8, seg=ls, **pk)
                elif pattern == "zigzag":
                    s0, s1 = (p, q) if (i + j) % 2 == 0 else (q, p)
                    sub.tube([P(i, s0), P(i + 1, s1)], r=rl * 0.8, seg=ls, **pk)
                elif pattern != "none":
                    raise ValueError("truss pattern: 'zigzag', 'x' or 'none'")
        return self._place(sub, at, rot)

    def wheel(self, r=0.3, width=0.2, hub=None, axis="x", at=(0, 0, 0), rot=(0, 0, 0), seg=None, bolts=5, spokes=0,
              hub_paint=None, kind=None, rim=None, whitewall=None, flange=None, flange_side=-1, crank=0.0,
              counterweight=False, **kw):
        """Tyre + hub CENTRED on `at` (the middle of the axle), axle along `axis`: "x" (default) for a wheel that rolls
        along +Y - the way every vehicle faces. hub = hub radius as a fraction of r (0 = none; default .45); bolts = studs on both
        hub faces (they show the wheel turning); spokes = bars from hub to rim instead of a solid web (cart, bicycle);
        hub_paint colours the web, hub, bolts and spokes (the tyre keeps the node colour / paint=). To make it turn: give each wheel its own node, at the axle, parented
        to the vehicle - s.add(Mesh().wheel(.3, .2), at=(x, y, .3), parent=cart).roll(.3) - and it rolls by itself.
        kind= builds a real wheel of that type (r = rolling radius, width = tyre / tread width; the outer face is +axis):
          "car"   tyre with a true sidewall (shoulder at .92 r, bead on the rim at rim= .62 r), dished rim, domed hubcap
                  (hub= its radius, default .26), bolts on the dish, spokes= N alloy spokes; whitewall=True or "#hex"
                  paints the sidewalls. hub_paint default silver.    m.wheel(.31, .19, kind="car", whitewall=True)
          "rail"  steel railway / locomotive wheel: coned tread, flange (flange= its height as a fraction of r,
                  default .07) on the inner side (flange_side=-1: toward -axis - the right-hand wheels; +1 for the
                  left), thin tyre, a disc web or spokes= N tapered spokes, hub boss (hub= .2); crank= the crank pin
                  radius as a fraction of r (a boss and pin on the outer face), counterweight=True a crescent
                  opposite it.                           m.wheel(.94, .14, kind="rail", spokes=18, crank=.33, counterweight=True)
          "wire"  bicycle / vintage wire wheel: round tyre, thin rim, spokes= (default 32) thin crossed spokes laced
                  to a narrow hub (hub= .05). hub_paint default silver.    m.wheel(.34, .035, kind="wire", spokes=36)
        seg = points round the wheel: default 24 (classic), 28 (car), 32 (rail), 36 (wire); a kind= wheel takes any
        seg from 12 up (seg=12: a light car wheel, ~600 triangles, for crowds of cars and far shots).
        Triangles: classic ~700; car ~1,300; rail with 16 spokes ~1,400; wire with 32 spokes ~1,400."""
        ax = {"x": (0, 90, 0), "y": (-90, 0, 0), "z": (0, 0, 0)}
        if kind is not None:
            if axis not in ax:
                raise ValueError("wheel axis: 'x', 'y' or 'z'")
            if kind not in ("car", "rail", "wire"):
                raise ValueError(f"wheel: kind={kind!r} - give 'car', 'rail' or 'wire' (or leave it out for the classic wheel)")
            pk = {kk: kw[kk] for kk in ("paint", "emit") if kk in kw}
            if hub_paint is None and kind in ("car", "wire"):
                hub_paint = "#b9bcc0"
            hk = dict(pk, paint=hub_paint) if hub_paint is not None else pk
            sub = Mesh()
            {"car": _wheel_car, "rail": _wheel_rail, "wire": _wheel_wire}[kind](
                sub, float(r), float(width), hub, None if seg is None else max(12, int(seg)), int(bolts), int(spokes), rim, whitewall, flange,
                -1.0 if flange_side < 0 else 1.0, float(crank or 0.0), bool(counterweight), pk, hk)
            return self._place(sub, at, rot, ax[axis])
        hub = 0.45 if hub is None else hub
        seg = 24 if seg is None else seg
        w = float(width)
        k = min(0.22 * w, 0.18 * r)
        ri = r * (0.66 if spokes else 0.6)
        pk = {kk: kw[kk] for kk in ("paint", "emit") if kk in kw}
        hk = dict(pk, paint=hub_paint) if hub_paint is not None else pk
        sub = Mesh()
        sub._revolve([(ri, -w / 2), (r - k, -w / 2), (r - k * 0.3, -w / 2 + k * 0.3), (r, -w / 2 + k), (r, w / 2 - k),
                      (r - k * 0.3, w / 2 - k * 0.3), (r - k, w / 2), (ri, w / 2)], seg, **pk)       # the tyre: a closed ring
        rh = r * hub if hub else 0.0
        if not spokes:
            sub.cyl(ri * 1.02, w * 0.5, seg=seg, centered=True, **hk)                               # recessed web
        if rh > 1e-4:
            sub.cyl(rh, w * 1.1, seg=max(10, seg // 2), centered=True, **hk)                        # hub, proud of the tyre
            for i in range(int(spokes)):
                a = 2 * math.pi * i / int(spokes)
                ca, sa = math.cos(a), math.sin(a)
                sub.tube([(rh * 0.8 * ca, rh * 0.8 * sa, 0), (ri * 1.03 * ca, ri * 1.03 * sa, 0)], r=min(w * 0.14, r * 0.045), seg=6, **hk)
            for i in range(int(bolts)):
                a = 2 * math.pi * (i + 0.5) / int(bolts)
                for z0 in (w * 0.5, -w * 0.6):
                    sub.cyl(rh * 0.13, w * 0.1, at=(rh * 0.6 * math.cos(a), rh * 0.6 * math.sin(a), z0), seg=6, **hk)
        ax = {"x": (0, 90, 0), "y": (-90, 0, 0), "z": (0, 0, 0)}
        if axis not in ax:
            raise ValueError("wheel axis: 'x', 'y' or 'z'")
        return self._place(sub, at, rot, ax[axis])

    def pipe(self, points, r=0.05, bend=None, at=(0, 0, 0), rot=(0, 0, 0), seg=12, **kw):
        """Round pipe through 3D points (relative to `at`) with ROUNDED corners of radius `bend` (default 2 r): plumbing,
        handrails, roll cages, exhausts, bent bars. (For a smooth curve through the points use tube().)"""
        pts = [v3(p) for p in points]
        if len(pts) < 2:
            return self
        bend = 2.0 * r if bend is None else float(bend)
        out = [pts[0]]
        for i in range(1, len(pts) - 1):
            p0, p, p1 = pts[i - 1], pts[i], pts[i + 1]
            e0, e1 = norm(p0 - p), norm(p1 - p)
            cosang = float(np.clip(np.dot(e0, e1), -1, 1))
            half = math.acos(cosang) / 2
            if half < 1e-3 or half > math.pi / 2 - 1e-3 or bend <= 0:
                out.append(p)
                continue
            cut = min(bend / math.tan(half), 0.49 * float(np.linalg.norm(p0 - p)), 0.49 * float(np.linalg.norm(p1 - p)))
            q0, q1 = p + e0 * cut, p + e1 * cut
            steps = max(3, int(round((math.pi - 2 * half) / math.radians(12))))
            for k in range(steps + 1):                       # quadratic Bezier q0 -> corner -> q1 (a smooth bend)
                u = k / steps
                out.append((1 - u) ** 2 * q0 + 2 * (1 - u) * u * p + u * u * q1)
        out.append(pts[-1])
        return self.tube(out, r=r, seg=seg, at=at, rot=rot, **kw)

    # ------------------------------------------------------------------ shaped bodies (fuselages, cars, hulls, wings, sails)
    def body(self, sections, axis="y", seg=28, rings=24, at=(0, 0, 0), rot=(0, 0, 0), curve=True, nose=0.0, tail=0.0,
             floor=None, ceil=None, cap=True, **kw):
        """Smooth skin through cross-sections along `axis` - THE shape for fuselages, car bodies and cabins, boilers,
        bottles, torpedoes, fish, animal bodies, guitar bodies, bullets, bananas. One section per place where the shape
        changes; the skin is a fair spline between them (curve=False: straight joins, like loft).
        A section is a dict, or the short tuple (at, w, h[, z[, shape]]):
            at     station along the axis (m; strictly increasing from section to section)
            w, h   full width and height there (w = h = 0 closes the body to a point)
            z      height of the section's centre (default 0)        x   sideways offset of the centre (default 0)
            shape  "ellipse" (default) | "round" (superellipse 4: rounded box) | "box" (12) | "diamond" (1) | a power
            top / bottom   a different shape for the upper / lower half (a car cabin: bottom="box", top="round";
                   a hull: top="box", bottom="ellipse")
            sharp  True keeps a hard break in the skin's curvature there (a windscreen base, a step in a hull)
        axis "y" (default: length along +Y, the nose at the largest `at`; w along X, h along Z), "x" (w along Y),
        "z" (standing up: bottles, towers; w along X, h along Y and `z` shifts along Y).
        nose / tail = length (m) of a rounded dome that closes the front (largest `at`) / back end beyond the last /
        first section - an airliner nose, a bullet, a bottle's base; (length, dz) also droops the tip by dz.
        floor / ceil clip the skin flat below / above that height (a car's flat underside, a hull's deck). Open ends
        are capped flat (cap=False leaves them open). seg = points round each section (multiple of 4), rings = about
        how many sections the spline is resampled to along the length. Colour parts afterwards with paint_where().
            m.body([(-6, 0, 0, .3), (-5, .9, 1.0, .3), (-2, 2.0, 2.1, .05), (4, 2.0, 2.1), (5.5, 1.5, 1.4, -.1)], nose=1.4)  # fuselage
            m.body([dict(at=-2.1, w=1.6, h=.5, z=.55, shape="round"), dict(at=-.3, w=1.75, h=.62, z=.6, shape="round"),
                    dict(at=2.0, w=1.7, h=.42, z=.5, shape="round")], floor=.25, nose=.25, tail=.15)   # a car's lower body
        The default (28 round x ~24 along) is ~700 faces: sober for every renderer."""
        secs = [_body_section(sc, i) for i, sc in enumerate(sections)]
        if len(secs) < 2:
            raise ValueError(f"body: needs at least 2 sections, got {len(secs)} - e.g. [(0, 1, 1), (3, 1, 1)]")
        for i in range(1, len(secs)):
            if secs[i]["at"] <= secs[i - 1]["at"]:
                raise ValueError(f"body: section {i} at={secs[i]['at']} is not past section {i - 1} at={secs[i - 1]['at']} - "
                                 "list the sections in order along the axis, each `at` larger than the one before")
        if axis not in _AXES:
            raise ValueError(f"body: axis={axis!r} - give 'y' (length along +Y, the default), 'x' or 'z' (standing up)")
        seg = max(8, int(seg))
        seg += (-seg) % 4
        nl, ndz = (float(nose[0]), float(nose[1])) if isinstance(nose, (tuple, list)) else (float(nose or 0), 0.0)
        tl, tdz = (float(tail[0]), float(tail[1])) if isinstance(tail, (tuple, list)) else (float(tail or 0), 0.0)
        pt0, pt1 = _is_point(secs[0]), _is_point(secs[-1])
        nl, tl = (0.0 if pt1 else nl), (0.0 if pt0 else tl)
        keys = ("w", "h", "z", "x", "pt", "pb")
        n = len(secs)
        knots = [sc["at"] for sc in secs]
        length = knots[-1] - knots[0]
        cuts = [0] + [i for i in range(1, n - 1) if secs[i]["sharp"]] + [n - 1]
        samples = []
        for pi in range(len(cuts) - 1):
            i0, i1 = cuts[pi], cuts[pi + 1]
            xs = knots[i0:i1 + 1]
            qs = []
            for j in range(len(xs) - 1):
                k = max(1, int(rings * (xs[j + 1] - xs[j]) / length + 0.5)) if curve else 1
                qs += [xs[j] + (xs[j + 1] - xs[j]) * q / k for q in range(k)]
            if pi == len(cuts) - 2:
                qs.append(xs[-1])
            vals = {}
            for key in keys:
                ys = [secs[i][key] for i in range(i0, i1 + 1)]
                if curve:
                    vals[key] = _shape.pchip(xs, ys, qs)
                else:
                    vals[key] = ys[:len(qs)]
            for j, q in enumerate(qs):
                samples.append(dict(at=q, **{key: vals[key][j] for key in keys}))
        K = 6

        def dome(end, nxt, ln, dz, sign):
            """Rings of a rounded cap beyond sample `end`: an ellipse that starts with the body's own taper there
            (so the skin flows into it without a neck) and closes to a point `ln` further on."""
            da = abs(end["at"] - nxt["at"]) or 1.0
            slope = {k: max(-0.9, min(0.0, (end[k] - nxt[k]) / da * ln / max(end[k], 1e-9))) for k in ("w", "h")}
            out = []
            for k in range(1, K + 1):
                ph = math.pi / 2 * k / K
                q = math.sin(ph)
                f = {kk: math.cos(ph) * (1 + slope[kk] * q) for kk in ("w", "h")}
                out.append(dict(end, at=end["at"] + sign * ln * q, w=end["w"] * f["w"], h=end["h"] * f["h"], z=end["z"] + dz * q * q))
            return out
        if tl > 0:
            samples = dome(samples[0], samples[1], tl, tdz, -1.0)[::-1] + samples
        if nl > 0:
            samples = samples + dome(samples[-1], samples[-2], nl, ndz, 1.0)
        A, Lv, U = (np.array(v, dtype=float) for v in _AXES[axis])
        th = 2 * math.pi * np.arange(seg) / seg
        c, sn = np.cos(th), np.sin(th)
        c[np.abs(c) < 1e-12] = 0.0
        sn[np.abs(sn) < 1e-12] = 0.0
        upper = sn >= 0
        out = []
        for sm in samples:
            hw, hh = max(sm["w"], 0.0) / 2, max(sm["h"], 0.0) / 2
            if sm["w"] < 1e-5 and sm["h"] < 1e-5:
                up = sm["z"] if floor is None else max(sm["z"], floor)
                out.append(A * sm["at"] + Lv * sm["x"] + U * up)
                continue
            hw, hh = max(hw, 5e-5), max(hh, 5e-5)
            e = np.where(upper, 2.0 / sm["pt"], 2.0 / sm["pb"])
            u = hw * np.sign(c) * np.abs(c) ** e
            v = hh * np.sign(sn) * np.abs(sn) ** e
            up = sm["z"] + v
            if floor is not None or ceil is not None:
                up = np.clip(up, -np.inf if floor is None else floor, np.inf if ceil is None else ceil)
            out.append(A[None, :] * sm["at"] + Lv[None, :] * (sm["x"] + u)[:, None] + U[None, :] * up[:, None])
        cen = [A * sm["at"] + Lv * sm["x"] + U * sm["z"] for sm in samples]
        sf = Surface(self, "body", lambda o=out, c=cen: (o, c), _AXES[axis], at, rot, by="height")
        sf.clipped = floor is not None or ceil is not None
        self._skin_add(sf)
        verts, faces, cr = _skin(out, cap, cap, crease=kw.pop("crease", 40.0))
        return self._add(verts, faces, at, rot, crease=cr, **kw)

    def wing(self, root=(0, 0, 0), span=4.0, chord=1.5, tip_chord=None, sweep=0.0, dihedral=0.0, thickness=0.12,
             camber=None, twist=0.0, vertical=False, tip="round", mirror=False, sections=None, at=(0, 0, 0), rot=(0, 0, 0),
             steps=4, n=12, **kw):
        """A lifting surface with a real airfoil section (NACA 4-digit): wings, tailplanes, fins and rudders, propeller
        and rotor blades, hydrofoils, keels, spoilers, turbine blades, a shark's fin. `root` = the root LEADING edge
        point; the chord runs back toward -Y, the span out toward +X (vertical=True: up +Z - fins, rudders, keels
        with a negative span hang down).
        span, chord (root), tip_chord (default = chord), sweep (deg, leading edge raked back), dihedral (deg, tip up;
        for a vertical surface: cant toward +X), thickness (fraction of chord: .12 airliner, .06 fighter, .15 propeller
        root), camber (fraction, default .02, 0 for vertical surfaces), twist (deg at the tip, + = nose up; negative =
        washout). tip = "round" (default) or "flat". mirror=True adds the -X twin (both wings in one call).
        A cranked / multi-panel planform: sections=[(span_pos, chord, le_y, z[, twist]), ...] in metres from the root
        leading edge (span_pos outward, le_y = leading-edge offset along Y - negative is swept back, z = up) - then
        span / chord / sweep / dihedral are not used. steps = rings along the span, n = points per surface.
            m.wing((1.8, 2.0, -.6), span=15, chord=5.5, tip_chord=1.3, sweep=27, dihedral=6, mirror=True)  # airliner
            m.wing((0, -12.6, 1.2), span=4.2, chord=4.2, tip_chord=1.6, sweep=38, vertical=True)           # its fin
            m.wing((.06, .02, 0), span=.9, chord=.14, tip_chord=.07, twist=-18, thickness=.1)               # a prop blade
            m.wing((1.6, 3, 0), sections=[(0, 6, 0, 0), (4.5, 4, -2.2, .4), (14, 1.4, -8.5, 1.5)], mirror=True)  # cranked
        About 26 x 9 faces per wing."""
        if tip not in ("round", "flat"):
            raise ValueError(f"wing: tip={tip!r} - give 'round' or 'flat'")
        R = v3(root)
        Y = np.array([0.0, 1.0, 0.0])
        S, N = (np.array([0.0, 0, 1]), np.array([1.0, 0, 0])) if vertical else (np.array([1.0, 0, 0]), np.array([0.0, 0, 1]))
        cam = (0.0 if vertical else 0.02) if camber is None else float(camber)
        foil = np.array(_shape.foil(thickness, cam, max(4, int(n))))
        steps = max(1, int(steps))
        st = []
        if sections:
            rows = []
            for i, sc in enumerate(sections):
                t = tuple(sc)
                if len(t) not in (4, 5):
                    raise ValueError(f"wing: sections[{i}] = {t!r} - give (span_pos, chord, le_y, z) or (span_pos, chord, le_y, z, twist)")
                rows.append(tuple(float(x) for x in t) + ((0.0,) if len(t) == 4 else ()))
            if len(rows) < 2:
                raise ValueError("wing: sections needs at least 2 entries (root and tip)")
            for i in range(1, len(rows)):
                if rows[i][0] <= rows[i - 1][0]:
                    raise ValueError(f"wing: sections[{i}] span_pos {rows[i][0]} is not past sections[{i - 1}] ({rows[i - 1][0]}) - "
                                     "list them from root to tip")
            total = rows[-1][0] - rows[0][0]
            for i in range(len(rows) - 1):
                (p0, c0, y0, z0, t0), (p1, c1, y1, z1, t1) = rows[i], rows[i + 1]
                k = max(1, int(steps * (p1 - p0) / total + 0.5))
                for q in range(k):
                    f = q / k
                    st.append((R + S * (p0 + (p1 - p0) * f) + Y * (y0 + (y1 - y0) * f) + N * (z0 + (z1 - z0) * f),
                               c0 + (c1 - c0) * f, t0 + (t1 - t0) * f))
            p1, c1, y1, z1, t1 = rows[-1]
            st.append((R + S * p1 + Y * y1 + N * z1, c1, t1))
        else:
            tc = float(chord if tip_chord is None else tip_chord)
            d = math.radians(dihedral)
            tip_le = R + S * span * math.cos(d) + N * span * math.sin(d) - Y * span * math.tan(math.radians(sweep))
            for k in range(steps + 1):
                f = k / steps
                st.append((R + (tip_le - R) * f, chord + (tc - chord) * f, twist * f))
        if min(s_[1] for s_ in st) <= 0:
            raise ValueError("wing: every chord must be > 0 (m)")

        def ring(le, c, tw, tk=1.0):
            x, y = foil[:, 0] * c - 0.25 * c, foil[:, 1] * c * tk
            a = math.radians(tw)
            x2 = x * math.cos(a) + y * math.sin(a) + 0.25 * c
            y2 = -x * math.sin(a) + y * math.cos(a)
            return le[None, :] - Y[None, :] * x2[:, None] + N[None, :] * y2[:, None]
        rings_ = [ring(*s_) for s_ in st]
        if tip == "round" and len(st) >= 2:
            le, c, tw = st[-1]
            d = st[-1][0] - st[-2][0]
            d = d - Y * d[1]
            d = d / np.linalg.norm(d) if np.linalg.norm(d) > 1e-9 else S
            r = 0.6 * float(thickness) * c
            for ph in (35.0, 65.0, 85.0):
                sp, cp = math.sin(math.radians(ph)), math.cos(math.radians(ph))
                shrink = 0.14 * (1 - cp)
                rings_.append(ring(le + d * r * sp - Y * c * shrink * 0.5, c * (1 - shrink), tw, cp))
        self._skin_add(Surface(self, "wing", lambda o=list(rings_): (o, [np.asarray(r).mean(axis=0) for r in o]), (S, Y, N),
                               at, rot, by="across", mirror=mirror))
        verts, faces, cr = _skin(rings_, crease=kw.pop("crease", 60.0))
        if mirror:
            m2 = verts * np.array([-1.0, 1.0, 1.0])
            nv = len(verts)
            faces = faces + [tuple(nv + i for i in reversed(f)) for f in faces]
            verts = np.concatenate([verts, m2])
            cr = cr + cr
        return self._add(verts, faces, at, rot, crease=cr, **kw)

    def hull(self, length=10.0, beam=None, depth=None, draught=None, at=(0, 0, 0), rot=(0, 0, 0), stern="transom",
             bow="raked", fullness=1.0, bow_fullness=1.0, stern_fullness=1.0, sheer=1.0, stations=None, seg=28, rings=28, **kw):
        """A ship's or boat's hull with its deck closed flat on top, bow toward +Y, CENTRED on `at` along Y, with z = 0
        at the WATERLINE (the keel is `draught` below `at`, the deck `depth - draught` above): drop it on the sea.
        length (m, on deck), beam (max width; default .24 length), depth (keel to deck amidships; default .42 beam),
        draught (keel to waterline; default .8 depth). stern = "transom" (flat stern face) | "round" (cruiser stern) |
        "canoe" (pointed both ends); bow = "raked" (curved forefoot) | "plumb" (straight stem: steamers, liners).
        fullness scales every section's bilge (2 = slack V-ish, 1 default, >1 boxier: tankers, barges);
        bow_fullness / stern_fullness > 1 fatten the ends (a tug, a barge), < 1 fine them (a yacht, a destroyer);
        sheer scales how much the deck rises toward bow and stern (0 = flat deck line).
        stations = your own lines: [(u, width, keel, sheer, fullness), ...], u = 0 stern .. 1 bow, width = fraction of
        beam, keel = keel depth as a fraction of the draught (1 = full, < 0 = above the waterline), sheer = weight of the
        sheer rise, fullness = section power (2 round bilge .. 4 full). Default: an 11-station merchant/sailing form.
            m.hull(28, 7, 3.2, 2.4)                                  # a coaster
            m.hull(6, 2.1, .9, .35, stern="round", bow_fullness=.8)  # a launch
        Paint the boot-top / waterline afterwards: m.paint_where(lambda x, y, z: z < .15, "#7a1f1f")."""
        L = float(length)
        if L <= 0:
            raise ValueError(f"hull: length={length} must be > 0 (m)")
        B = float(beam) if beam else 0.24 * L
        D = float(depth) if depth else 0.42 * B
        T = float(draught) if draught is not None else 0.8 * D
        if stern not in ("transom", "round", "canoe"):
            raise ValueError(f"hull: stern={stern!r} - give 'transom', 'round' or 'canoe'")
        if bow not in ("raked", "plumb"):
            raise ValueError(f"hull: bow={bow!r} - give 'raked' or 'plumb'")
        if stations:
            st = [tuple(float(x) for x in r) for r in stations]
            if any(len(r) != 5 for r in st):
                raise ValueError("hull: stations rows are (u, width, keel, sheer, fullness) - 5 numbers each")
        else:
            st = [list(r) for r in _shape.HULL]
            if stern == "round":
                st[0][1], st[0][2] = 0.12, -0.02
            elif stern == "canoe":
                st[0][1], st[0][2] = 0.03, -0.08
                st[1][1] = 0.5
            if bow == "plumb":
                st[-2][2] = 0.9
                st[-1][2] = 0.6
            st = [tuple(r) for r in st]
        st = sorted(st)
        us = [r[0] for r in st]
        for i in range(1, len(us)):
            if us[i] <= us[i - 1]:
                raise ValueError("hull: two stations share the same u - each u (0 stern .. 1 bow) once")
        wf = [(r[1] ** (1.0 / max(bow_fullness, 0.05)) if r[0] > 0.5 else r[1] ** (1.0 / max(stern_fullness, 0.05))) for r in st]
        tops = [D + float(sheer) * (L * 0.018 if r[0] >= 0.5 else L * 0.008) * r[3] for r in st]
        bots = [T * (1 - r[2]) for r in st]
        fulls = [max(r[4] * float(fullness), 1.0) for r in st]
        qs = []
        span = us[-1] - us[0]
        for j in range(len(us) - 1):
            k = max(1, int(rings * (us[j + 1] - us[j]) / span + 0.5))
            qs += [us[j] + (us[j + 1] - us[j]) * q / k for q in range(k)]
        qs.append(us[-1])
        W, TP, BT, FU = (_shape.pchip(us, ys, qs) for ys in (wf, tops, bots, fulls))
        seg = max(12, int(seg))
        nd = max(3, seg // 4)
        nb = seg - nd
        if nb % 2 == 0:
            nb, nd = nb - 1, nd + 1
        out = []
        for u, w_, top, bot, fu in zip(qs, W, TP, BT, FU):
            hw = max(B * w_ / 2, 1e-3)
            dep = max(top - bot, 1e-3)
            e = 2.0 / fu
            y = L * (u - 0.5)
            pts = []
            for i in range(nb):
                t = math.pi * i / (nb - 1)
                cc, ss = math.cos(t), math.sin(t)
                pts.append((hw * math.copysign(abs(cc) ** e, cc), y, top - dep * abs(ss) ** e - T))
            for k in range(1, nd + 1):
                pts.append((-hw + 2 * hw * k / (nd + 1), y, top - T))
            out.append(np.array(pts))
        def hull_rings(o=out):
            cs = [np.array([0.0, r[0, 1], (r[:, 2].min() + r[:, 2].max()) / 2]) for r in o]
            return o, cs
        self._skin_add(Surface(self, "hull", hull_rings, _AXES["y"], at, rot, by="height"))
        verts, faces, cr = _skin(out, crease=kw.pop("crease", 40.0))
        return self._add(verts, faces, at, rot, crease=cr, **kw)

    def slab(self, outline, thickness=0.2, axis="x", at=(0, 0, 0), rot=(0, 0, 0), bevel=0.0, round=0.0, bulge=0.0,
             holes=(), seg=4, **kw):
        """A 2D outline pushed ACROSS `axis` by `thickness`, CENTRED on `at`: draw an object's side view and give it
        its width. axis="x" (default) takes the outline as (y, z) - a side profile, +Y forward - and gives it width along
        X; "y" takes (x, z) - a front view - and depth along Y; "z" takes (x, y) - a plan - and height along Z (centred).
        Car and locomotive bodies, guitar bodies, boats' cabins, signs, gears, cut-outs, furniture sides.
        bevel = chamfer, round = radius of rounded edges where the outline meets the two flat faces;
        bulge = crown: the outline shrinks by `bulge` metres toward both flat faces along a smooth curve, so the solid
        swells at its middle (a car's crowned roof, rounded nose and tail seen from above, a pillow, a guitar's arched
        back) and its flat faces blend in without an edge. seg = steps of that curve per half.
            side = notch(notch(curve(car_side, closed=True), (-1.25, .32), .36), (1.3, .32), .36)   # wheel arches
            m.slab(side, 1.7, bulge=.12)                       # a car body, 1.7 m wide, centred on x = 0
            m.slab(fillet(sign_outline, .05), .04, axis="y", round=.01)
        holes = inner outlines cut through (windows of a cut-out)."""
        T = float(thickness)
        if T <= 0:
            raise ValueError(f"slab: thickness={thickness} must be > 0 (m)")
        if axis not in ("x", "y", "z"):
            raise ValueError(f"slab: axis={axis!r} - 'x' (outline is a side view (y, z)), 'y' (front view (x, z)) or 'z' (plan (x, y))")
        self._chk_outline(outline, "slab")
        if bulge > 0:
            K = max(2, int(seg))
            phis = [math.pi / 2 * k / K for k in range(-K, K + 1)]
            phis = [-math.pi / 2, -math.pi / 2 * 0.94] + phis[1:-1] + [math.pi / 2 * 0.94, math.pi / 2]
            lv = [(float(bulge) * (1 - math.cos(p)), T / 2 * math.sin(p)) for p in phis]
        elif bevel > 0 or round > 0:
            lv = _round_levels(-T / 2, T / 2, float(round if round > 0 else bevel), 3 if round > 0 else 1)
        else:
            lv = [(0.0, -T / 2), (0.0, T / 2)]
        verts, faces, cr = _levels_solid(outline, holes, lv, "slab")
        if axis == "x":
            verts = verts[:, [2, 0, 1]]
        elif axis == "y":
            verts = verts[:, [0, 2, 1]]
        faces = _closed_out(verts, faces)
        soft = bulge > 0 or bevel > 0 or round > 0
        kw.setdefault("smooth", soft)
        c = kw.pop("crease", 40.0)
        return self._add(verts, faces, at, rot, crease=[c if x is None else x for x in cr], **kw)

    def panel(self, corners, thickness=0.02, billow=0.0, at=(0, 0, 0), rot=(0, 0, 0), grid=8, **kw):
        """A thin sheet through 3 or 4 corner points (in order round the edge) that can belly out: sails, awnings,
        flags, banners, tarps, canopies, curtains, solar wings, a hammock. billow = bulge along the sheet's normal as a
        fraction of its shorter side (sin x sin shape, highest in the middle; negative bellies the other way).
        thickness = full thickness (m). grid = subdivisions per side (8: about 160 faces).
            m.panel([(0, 0, 1.2), (0, -3.2, 1.2), (0, 0, 9)], billow=.12)                 # a jib (3 corners)
            m.panel([(-2, 0, 2.4), (2, 0, 2.4), (2, 1.5, 2.1), (-2, 1.5, 2.1)], .01, billow=-.05)   # an awning"""
        cs = [v3(c) for c in corners]
        if len(cs) not in (3, 4):
            raise ValueError(f"panel: give 3 or 4 corners in order round the edge, got {len(cs)}")
        c = cs if len(cs) == 4 else [cs[0], cs[1], cs[2], cs[2]]
        nrm = np.cross(c[1] - c[0], c[3] - c[0])
        if np.linalg.norm(nrm) < 1e-12:
            nrm = np.cross(c[1] - c[0], c[2] - c[0])
        if np.linalg.norm(nrm) < 1e-12:
            raise ValueError("panel: the corners lie on one line - they must span a sheet")
        nrm = nrm / np.linalg.norm(nrm)
        side = min(np.linalg.norm(c[1] - c[0]), max(np.linalg.norm(c[3] - c[0]), np.linalg.norm(c[2] - c[1])))
        g = max(2, int(grid))
        t = max(float(thickness), 0.002) * 0.5
        if len(cs) == 3:
            return self._panel3(cs, nrm, side, g, t, float(billow), at, rot, **kw)
        verts = []
        for sgn in (1.0, -1.0):
            for j in range(g + 1):
                for i in range(g + 1):
                    u, v = i / g, j / g
                    a = c[0] + (c[1] - c[0]) * u
                    b = c[3] + (c[2] - c[3]) * u
                    p = a + (b - a) * v + nrm * (billow * side * math.sin(math.pi * u) * math.sin(math.pi * v))
                    verts.append(p + nrm * t * sgn)

        def idx(i, j, s_):
            return s_ * (g + 1) * (g + 1) + j * (g + 1) + i
        faces = []
        for j in range(g):
            for i in range(g):
                faces.append((idx(i, j, 0), idx(i + 1, j, 0), idx(i + 1, j + 1, 0), idx(i, j + 1, 0)))
                faces.append((idx(i, j, 1), idx(i, j + 1, 1), idx(i + 1, j + 1, 1), idx(i + 1, j, 1)))
        rim = [(i, 0) for i in range(g)] + [(g, j) for j in range(g)] + [(i, g) for i in range(g, 0, -1)] + [(0, j) for j in range(g, 0, -1)]
        for k in range(len(rim)):
            (i0, j0), (i1, j1) = rim[k], rim[(k + 1) % len(rim)]
            faces.append((idx(i0, j0, 0), idx(i0, j0, 1), idx(i1, j1, 1), idx(i1, j1, 0)))
        verts, faces = _weld(np.array(verts), faces)
        faces = _closed_out(verts, [f for f in faces if f is not None])
        kw.setdefault("crease", 50.0)
        return self._add(verts, faces, at, rot, **kw)

    def _panel3(self, cs, nrm, side, g, t, billow, at, rot, **kw):
        """panel() with 3 corners: a triangular grid (rows shrink toward the third corner), so no face collapses to a
        sliver or a point there. The belly is 27 w0 w1 w2 (barycentric): 0 on the edges, 1 at the centroid."""
        c0, c1, c2 = cs
        ids, verts = {}, []
        for sgn in (1.0, -1.0):
            for j in range(g + 1):
                for i in range(g + 1 - j):
                    w1, w2 = i / g, j / g
                    w0 = 1.0 - w1 - w2
                    p = c0 * w0 + c1 * w1 + c2 * w2 + nrm * (billow * side * 27.0 * max(w0, 0.0) * w1 * w2)
                    ids[(i, j, sgn)] = len(verts)
                    verts.append(p + nrm * t * sgn)
        faces = []
        for sgn in (1.0, -1.0):
            for j in range(g):
                for i in range(g - j):
                    tri = [(ids[(i, j, sgn)], ids[(i + 1, j, sgn)], ids[(i, j + 1, sgn)])]
                    if i + j + 1 < g:
                        tri.append((ids[(i + 1, j, sgn)], ids[(i + 1, j + 1, sgn)], ids[(i, j + 1, sgn)]))
                    faces += tri if sgn > 0 else [f[::-1] for f in tri]
        rim = [(i, 0) for i in range(g)] + [(g - k, k) for k in range(g)] + [(0, g - k) for k in range(g)]
        for k in range(len(rim)):
            (i0, j0), (i1, j1) = rim[k], rim[(k + 1) % len(rim)]
            faces.append((ids[(i0, j0, 1.0)], ids[(i0, j0, -1.0)], ids[(i1, j1, -1.0)], ids[(i1, j1, 1.0)]))
        verts = np.array(verts)
        faces = _closed_out(verts, faces)
        kw.setdefault("crease", 50.0)
        return self._add(verts, faces, at, rot, **kw)

    def decal(self, outline, view="+y", paint=None, emit=0.0, since=0, lift=0.0035):
        """Paint an outline onto the faces of this Mesh it lands on when seen from `view` - a projected decal with
        crisp edges, for any shape (slabs, extrusions, lofts, imported-style meshes), e.g. a car's headlamps on a
        slab nose, a number on a door, a logo on a tail fin. view = "+x" | "-x" | "+y" | "-y" | "+z" | "-z" (where the
        viewer stands); the outline is drawn in that view's plane: (y, z) for +-x, (x, z) for +-y, (x, y) for +-z.
        Only the first surface along the line of sight is painted (faces turned toward the viewer, nothing hidden
        behind them). since = only faces added after that mark(). Lifted `lift` (m, >= 3.5 mm)
        off the faces, no outline ink; outline = one outline or a list of them.
            m.decal(rounded_rect(.6, .64, .32, .14), view="+y", paint="#f6f1dc", emit=1)            # a headlamp
            m.decal([rounded_rect(x, .62, .3, .14) for x in (-.6, .6)], view="+y", paint="#fff", emit=1)   # the pair
        For a body / lathe / hull / wing, m.skin() paints in the skin's own coordinates (wraps round, follows heights)."""
        views = {"+x": ((1, 0, 0), (0, 1, 0), (0, 0, 1)), "-x": ((-1, 0, 0), (0, 1, 0), (0, 0, 1)),
                 "+y": ((0, 1, 0), (1, 0, 0), (0, 0, 1)), "-y": ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
                 "+z": ((0, 0, 1), (1, 0, 0), (0, 1, 0)), "-z": ((0, 0, -1), (1, 0, 0), (0, 1, 0))}
        if view not in views:
            raise ValueError(f"decal: view={view!r} - give '+x', '-x', '+y', '-y', '+z' or '-z' (where the viewer stands)")
        d, e1, e2 = (np.array(v, dtype=float) for v in views[view])
        loops = [outline] if _is_pt(outline[0]) else list(outline)
        loops = [_shape.oriented(_shape.dedup([tuple(float(c) for c in p[:2]) for p in lp]), True) for lp in loops]
        loops = [lp for lp in loops if len(lp) >= 3]
        if not loops or not self.v:
            raise ValueError("decal: needs an outline of 3+ points [(a, b), ...] and a Mesh with faces to paint on")
        self._sync_crease()
        V = np.concatenate(self.v)
        Lb = np.array([[min(p[0] for p in lp), min(p[1] for p in lp), max(p[0] for p in lp), max(p[1] for p in lp)] for lp in loops])
        tri = [(fi, f[0], f[k], f[k + 1]) for fi in range(max(int(since), 0), len(self.f)) if not self.fnoink[fi]
               for f in (self.f[fi],) for k in range(1, len(f) - 1)]
        if not tri:
            raise ValueError("decal: no faces to paint on (since= is past the last face?)")
        T = np.array(tri)
        A, B, C = V[T[:, 1]], V[T[:, 2]], V[T[:, 3]]
        nrm = np.cross(B - A, C - A)
        ln = np.linalg.norm(nrm, axis=1)
        ok = ln > 1e-14
        nrm[ok] /= ln[ok, None]
        ok &= (nrm @ d) > 0.06
        A2, B2, C2 = (np.stack([X @ e1, X @ e2], axis=1) for X in (A, B, C))
        lo = np.minimum(np.minimum(A2, B2), C2); hi = np.maximum(np.maximum(A2, B2), C2)
        ok &= (lo[:, 0] <= Lb[:, 2].max()) & (hi[:, 0] >= Lb[:, 0].min()) & (lo[:, 1] <= Lb[:, 3].max()) & (hi[:, 1] >= Lb[:, 1].min())
        cand = np.nonzero(ok)[0]
        dA, dB, dC = A @ d, B @ d, C @ d
        # a piece grows 3 mm past the edges where its face folds by more than 0.6 deg into the next (no seam there)
        ekey = {}
        for q in cand:
            pts = (A[q], B[q], C[q])
            for e in range(3):
                k = tuple(sorted((tuple(np.round(pts[e] * 1e5).astype(np.int64).tolist()),
                                  tuple(np.round(pts[(e + 1) % 3] * 1e5).astype(np.int64).tolist()))))
                ekey.setdefault(k, []).append(q)
        cmin = math.cos(math.radians(0.6))
        grow = {}
        for q in cand:
            pts = (A[q], B[q], C[q])
            off = []
            for e in range(3):
                k = tuple(sorted((tuple(np.round(pts[e] * 1e5).astype(np.int64).tolist()),
                                  tuple(np.round(pts[(e + 1) % 3] * 1e5).astype(np.int64).tolist()))))
                nb = [o for o in ekey.get(k, ()) if o != q]
                off.append(0.003 if any(float(nrm[o] @ nrm[q]) < cmin for o in nb) else 0.0)
            if any(off):
                t2 = [tuple(A2[q]), tuple(B2[q]), tuple(C2[q])]
                ar = (t2[1][0] - t2[0][0]) * (t2[2][1] - t2[0][1]) - (t2[1][1] - t2[0][1]) * (t2[2][0] - t2[0][0])
                if ar < 0:
                    t2, off = t2[::-1], [off[1], off[0], off[2]]
                grow[q] = _grow_tri(t2, off)
        pieces = []
        for q in cand:
            t2 = [tuple(A2[q]), tuple(B2[q]), tuple(C2[q])]
            t3 = [A[q], B[q], C[q]]
            ar = (t2[1][0] - t2[0][0]) * (t2[2][1] - t2[0][1]) - (t2[1][1] - t2[0][1]) * (t2[2][0] - t2[0][0])
            if abs(ar) < 1e-14:
                continue
            if ar < 0:
                t2, t3, ar = t2[::-1], t3[::-1], -ar
            for li, lp in enumerate(loops):
                if Lb[li, 0] > hi[q, 0] or Lb[li, 2] < lo[q, 0] or Lb[li, 1] > hi[q, 1] or Lb[li, 3] < lo[q, 1]:
                    continue
                pc = _shape.dedup(_shape.clip_convex(lp, grow[q] if q in grow else t2), 1e-10)
                if len(pc) < 3 or abs(_shape.area2(pc)) < 1e-12:
                    continue
                p3 = []
                for x, y in pc:
                    w1 = ((x - t2[0][0]) * (t2[2][1] - t2[0][1]) - (y - t2[0][1]) * (t2[2][0] - t2[0][0])) / ar
                    w2 = ((t2[1][0] - t2[0][0]) * (y - t2[0][1]) - (t2[1][1] - t2[0][1]) * (x - t2[0][0])) / ar
                    p3.append(t3[0] + (t3[1] - t3[0]) * w1 + (t3[2] - t3[0]) * w2)
                pieces.append((q, pc, p3))
        # only the first surface along the line of sight: drop pieces another facing triangle covers nearer the viewer
        Ac, Bc, Cc = A2[cand], B2[cand], C2[cand]
        den = (Bc[:, 0] - Ac[:, 0]) * (Cc[:, 1] - Ac[:, 1]) - (Bc[:, 1] - Ac[:, 1]) * (Cc[:, 0] - Ac[:, 0])
        good = np.abs(den) > 1e-14
        Ac, Bc, Cc, den, dAc, dBc, dCc = Ac[good], Bc[good], Cc[good], den[good], dA[cand][good], dB[cand][good], dC[cand][good]
        keep = []
        for q, pc, p3 in pieces:
            c2 = np.mean(np.array(pc), axis=0)
            dep = float(np.mean([x @ d for x in p3]))
            w1 = ((c2[0] - Ac[:, 0]) * (Cc[:, 1] - Ac[:, 1]) - (c2[1] - Ac[:, 1]) * (Cc[:, 0] - Ac[:, 0])) / den
            w2 = ((Bc[:, 0] - Ac[:, 0]) * (c2[1] - Ac[:, 1]) - (Bc[:, 1] - Ac[:, 1]) * (c2[0] - Ac[:, 0])) / den
            inside = (w1 >= -1e-9) & (w2 >= -1e-9) & (w1 + w2 <= 1 + 1e-9)
            if inside.any():
                dz = dAc + (dBc - dAc) * w1 + (dCc - dAc) * w2
                if float(dz[inside].max()) > dep + 2e-3 + 1e-3 * abs(dep):
                    continue
            keep.append((q, pc, p3))
        sm = {}                                              # smooth shading normal per point (summed over pieces)
        for q, pc, p3 in keep:
            for p in p3:
                k = tuple(np.round(p * 1e6).astype(np.int64).tolist())
                sm[k] = sm.get(k, 0) + nrm[q]
        faces = []
        if keep:
            allp = np.array([p for _, _, p3 in keep for p in p3])
            layer = _decal_layer(self, allp, (0, 0, 0), (0, 0, 0))
            lf = max(float(lift), 0.0035) + 0.0025 * layer
            Vs, CN = [], []
            for q, pc, p3 in keep:
                p3 = np.array(p3)
                cn = np.array([sm[tuple(np.round(p * 1e6).astype(np.int64).tolist())] for p in p3])
                cn /= np.maximum(np.linalg.norm(cn, axis=1, keepdims=True), 1e-12)
                f = self.f[int(T[q, 0])]
                base = len(Vs)
                Vs.extend(_on_plane(p3, cn, [V[i] for i in f], lf)); CN.extend(cn)
                faces += _piece_faces(pc, base)
        if not faces:
            raise ValueError(f"decal: the outline lands on no face turned toward {view} - check its coordinates "
                             f"({'(y, z)' if 'x' in view else '(x, z)' if 'y' in view else '(x, y)'} seen from {view})")
        _decal_add(self, np.array(Vs), faces, np.array(CN), paint, emit)
        return self

    def lattice(self, chords, bays=None, pattern="x", chord=None, lace=None, rings=True, closed=None, seg=4,
                flat=False, at=(0, 0, 0), rot=(0, 0, 0), **kw):
        """A lattice between 2+ chords that follow ANY curves: tapering, curved tower legs (a lattice tower is one
        call per leg pier, or one for the whole top), pylons, crane jibs and masts, radio masts, a bridge arch with its
        spandrel bracing. chords = [path0, path1, ...] in order round the section; each path is a list of 3D points
        (followed through every point; panel joints spread by length along it) or a function u -> (x, y, z) for
        u = 0..1 (full control: joints at equal u). closed (default True for 3+ chords) also laces the last chord to the
        first; 2 chords = one flat face (a girder, an arch rib to its deck).
        bays = number of panels (default: about square panels) or a list of joint positions u (0..1) - e.g. panels
        that shrink toward the top. pattern per panel and face: "x" (cross-braced, default) | "zigzag" (Warren) |
        "k" (chevron: two diagonals meeting under the middle of the ring member above) | "none".
        rings = members across each face at every joint. chord / lace = bar radius (m): a number, (bottom, top) or a
        function of u (default 4.5 % / 2.5 % of the mean face width).
        Cost (triangles): a bar of `seg` sides is 4 seg - 4 (seg 4: 12; seg 6: 20); chords get seg + 2 sides. One panel
        of one face with "x" and rings is 3 bars: seg 4 -> 36 triangles; a 4-face, 30-panel tower ~ 4,500.
        flat=True makes every bar a flat strip lying in its face (rectangular, 2 r wide, 0.6 r thick; 12 triangles):
        crisp riveted-lattice look for big structures seen from afar. Outlines (looks with ink, the studio view) of
        lattice bars stay thinner than the bars themselves on screen (Mesh.fthin), so a far-off tower whose bars are
        2-3 px wide reads as bars, not as one mass of ink.
            leg = lambda k: [(sx * (4 - 3.2 * u ** .6), sy * (4 - 3.2 * u ** .6), 30 * u) for u in [i / 12 for i in range(13)]]
            m.lattice([leg((1, 1)), leg((-1, 1)), leg((-1, -1)), leg((1, -1))], bays=14, pattern="x")   # (see tests)
            m.lattice([lambda u: (8 * u - 4, 0, 3 * (1 - (2 * u - 1) ** 2)), lambda u: (8 * u - 4, 0, 3.2)], bays=10)  # arch"""
        K = len(chords)
        if K < 2:
            raise ValueError(f"lattice: needs at least 2 chords (paths), got {K}")
        fns = [_path_fn(c, f"lattice: chords[{i}]") for i, c in enumerate(chords)]
        closed = K >= 3 if closed is None else bool(closed)
        sides = [(k, (k + 1) % K) for k in range(K if closed else K - 1)]
        if pattern not in ("x", "zigzag", "k", "none"):
            raise ValueError(f"lattice: pattern={pattern!r} - give 'x', 'zigzag', 'k' or 'none'")
        probe = np.linspace(0, 1, 17)
        Lc = np.mean([sum(np.linalg.norm(fn(probe[i + 1]) - fn(probe[i])) for i in range(16)) for fn, _ in fns])
        W = np.mean([np.linalg.norm(fns[a][0](u) - fns[b][0](u)) for u in (0.0, 0.5, 1.0) for a, b in sides])
        if bays is None or isinstance(bays, (int, float, np.integer)):
            nb = max(1, int(bays) if bays is not None else int(round(Lc / max(W, 1e-6))))
            us = [i / nb for i in range(nb + 1)]
        else:
            us = sorted(float(u) for u in bays)
            if not us or us[0] < -1e-9 or us[-1] > 1 + 1e-9:
                raise ValueError("lattice: bays as a list = joint positions u between 0 and 1, e.g. [0, .3, .55, .75, .9, 1]")
            if us[0] > 1e-9:
                us = [0.0] + us
            if us[-1] < 1 - 1e-9:
                us = us + [1.0]

        def radius(spec, default, what):
            if spec is None:
                return lambda u: default
            if callable(spec):
                return lambda u: float(spec(u))
            if isinstance(spec, (tuple, list)):
                if len(spec) != 2:
                    raise ValueError(f"lattice: {what}= is a radius, (bottom, top) or a function of u")
                a, b = float(spec[0]), float(spec[1])
                return lambda u: a + (b - a) * u
            return lambda u, v=float(spec): v
        rc = radius(chord, 0.045 * W, "chord")
        rl = radius(lace, 0.025 * W, "lace")
        pk = {k: kw[k] for k in ("paint", "emit") if k in kw}
        seg = max(3, int(seg))
        sub = Mesh()
        J = [[fn(u) for u in us] for fn, _ in fns]
        cen = [np.mean([J[k][i] for k in range(K)], axis=0) for i in range(len(us))]

        def face_n(a, b, i):
            """Outward normal of face (a, b) at joint i (for flat strips)."""
            i2 = min(i + 1, len(us) - 1) if i + 1 < len(us) else i - 1
            n = np.cross(J[b][i] - J[a][i], J[a][i2] - J[a][i])
            if float(np.dot(n, (J[a][i] + J[b][i]) / 2 - cen[i])) < 0:
                n = -n
            ln = np.linalg.norm(n)
            return n / ln if ln > 1e-12 else None
        for k, (fn, knots) in enumerate(fns):
            uu = sorted(set([round(u, 9) for u in us] + [round(u, 9) for u in knots]))
            nk = None
            if flat:
                nk = fns[k][0](0.5) - (cen[len(us) // 2] if len(us) else 0)
            _bar(sub, [fn(u) for u in uu], [rc(u) for u in uu], seg + (0 if flat else 2), nk, flat, thin=True, **pk)
        for i in range(len(us)):
            for j, (a, b) in enumerate(sides):
                nf = face_n(a, b, i) if flat else None
                u0 = us[i]
                if rings:
                    _bar(sub, [J[a][i], J[b][i]], [rl(u0)] * 2, seg, nf, flat, thin=True, **pk)
                if i == len(us) - 1 or pattern == "none":
                    continue
                u1 = us[i + 1]
                r = rl((u0 + u1) / 2) * 0.85
                if pattern == "x":
                    _bar(sub, [J[a][i], J[b][i + 1]], [r, r], seg, nf, flat, thin=True, **pk)
                    _bar(sub, [J[b][i], J[a][i + 1]], [r, r], seg, nf, flat, thin=True, **pk)
                elif pattern == "zigzag":
                    p, q = (a, b) if (i + j) % 2 == 0 else (b, a)
                    _bar(sub, [J[p][i], J[q][i + 1]], [r, r], seg, nf, flat, thin=True, **pk)
                else:
                    mid = (J[a][i + 1] + J[b][i + 1]) / 2
                    _bar(sub, [J[a][i], mid], [r, r], seg, nf, flat, thin=True, **pk)
                    _bar(sub, [J[b][i], mid], [r, r], seg, nf, flat, thin=True, **pk)
        return self._place(sub, at, rot)

    def sweep(self, profile, path, closed=False, scale=None, up=None, at=(0, 0, 0), rot=(0, 0, 0), cap=True, **kw):
        """Push a 2D cross-section along a 3D path, with true mitred corners: handrails, cornices and mouldings,
        bumpers, gutters, rails, running boards, window and door trim, guitar binding, a skirting board, a kerb.
        profile = closed 2D outline [(x, y), ...] (concave ok) in the plane across the path: x to the right of the
        direction of travel, y up (toward `up`, default +Z; +Y for a vertical path). path = 3D points (straight between
        them, mitred at each corner; feed curve(...) for a smooth one). closed=True joins the path's end back to its
        start (a picture frame, a ring of cornice). scale = number or function u -> factor (u = 0..1 along the path's
        length) that grows / shrinks the section (a tapering horn, a bumper's ends). Ends are capped (cap=False: open).
            m.sweep(fillet([(-.04, 0), (.04, 0), (.04, .05), (-.04, .05)], .015), [(0, 0, 1), (2, 0, 1), (2, 1.5, 1)])
            m.sweep([(0, 0), (.12, 0), (.12, .03), (.05, .06), (0, .12)], frame4, closed=True)   # a cornice round a room
        Cost: (points of the profile) x (path points) quads."""
        pr, _ = _shape._pts(profile, "sweep profile")
        if len(pr[0]) != 2:
            raise ValueError("sweep: the profile is a 2D outline [(x, y), ...] across the path")
        prof = _shape.oriented(_shape.dedup(pr), True)
        if len(prof) < 3:
            raise ValueError(f"sweep: the profile needs at least 3 distinct points, got {len(prof)}")
        P = []
        for p in path:
            p = v3(p)
            if not P or np.linalg.norm(p - P[-1]) > 1e-9:
                P.append(p)
        if closed and len(P) > 2 and np.linalg.norm(P[0] - P[-1]) < 1e-9:
            P.pop()
        n = len(P)
        if n < 2:
            raise ValueError(f"sweep: the path needs at least 2 distinct points, got {n}")
        nseg = n if closed else n - 1
        D = [norm(P[(k + 1) % n] - P[k]) for k in range(nseg)]
        upv = np.array([0.0, 0, 1]) if up is None else norm(v3(up))
        if abs(float(np.dot(D[0], upv))) > 0.95:
            upv = np.array([0.0, 1, 0]) if up is None else (np.array([1.0, 0, 0]) if abs(D[0][0]) < 0.9 else np.array([0.0, 1, 0]))
        S = norm(np.cross(D[0], upv))
        frames = [(S, np.cross(S, D[0]))]
        for k in range(1, nseg):
            a, b = D[k - 1], D[k]
            ax = np.cross(a, b)
            s_, c_ = np.linalg.norm(ax), float(np.dot(a, b))
            S0, U0 = frames[-1]
            if s_ > 1e-12:
                ax = ax / s_
                ang = math.atan2(s_, c_)

                def rv(v):
                    return v * math.cos(ang) + np.cross(ax, v) * math.sin(ang) + ax * np.dot(ax, v) * (1 - math.cos(ang))
                S0, U0 = rv(S0), rv(U0)
            frames.append((S0, U0))
        cum = [0.0]
        for k in range(n - 1):
            cum.append(cum[-1] + float(np.linalg.norm(P[k + 1] - P[k])))
        tot = cum[-1] + (float(np.linalg.norm(P[0] - P[-1])) if closed else 0.0) or 1.0
        rings = []
        for i in range(n):
            f = (scale(cum[i] / tot) if callable(scale) else (1.0 if scale is None else float(scale)))
            if not closed and i in (0, n - 1):
                Sv, Uv = frames[0 if i == 0 else nseg - 1]
                rings.append([P[i] + (Sv * x + Uv * y) * f for x, y in prof])
                continue
            kin, kout = (i - 1) % nseg, i % nseg
            Din, Dout = D[kin], D[kout]
            Sv, Uv = frames[kin]
            t = Din + Dout
            t = norm(t) if np.linalg.norm(t) > 1e-9 else Din
            dt = max(float(np.dot(Din, t)), 0.25)
            ring = []
            for x, y in prof:
                o = (Sv * x + Uv * y) * f
                ring.append(P[i] + o - Din * float(np.dot(o, t)) / dt)
            rings.append(ring)
        m = len(prof)
        verts = [p for r in rings for p in r]
        faces, cr = [], []
        skin_c = kw.pop("crease", 40.0)
        for i in range(n if closed else n - 1):
            a, b = i * m, ((i + 1) % n) * m
            for j in range(m):
                j1 = (j + 1) % m
                faces.append((a + j1, a + j, b + j, b + j1)); cr.append(skin_c)
        if cap and not closed:
            tris = _earclip(prof)
            if tris is None:
                from mathutils import Vector
                from mathutils.geometry import tessellate_polygon
                tris = [tuple(t) for t in tessellate_polygon([[Vector((x, y, 0.0)) for x, y in prof]])]
                tris = [t if _shape.area2([prof[q] for q in t]) > 0 else t[::-1] for t in tris]
            last = (n - 1) * m
            for a, b, c in tris:
                faces.append((a, b, c)); cr.append(1.0)
                faces.append((last + c, last + b, last + a)); cr.append(1.0)
        verts = np.array(verts, dtype=float)
        if cap or closed:
            faces = _closed_out(verts, faces)
        kw.setdefault("smooth", True)
        return self._add(verts, faces, at, rot, crease=cr, **kw)

    def _skin_add(self, s):
        if getattr(self, "_skins", None) is None:
            self._skins = []
        self._skins.append(s)

    def skin(self, k=-1):
        """The Surface of the last body / lathe / hull / wing added to this Mesh (k=-2: the one before, 0: the first):
        query points ON it and paint crisp decals on it - windows, windscreens, stripes, door lines, belly paint. See
        Surface (`python -m umbra api Surface`).
            m.body(sections, nose=1.4); sk = m.skin()
            sk.row(8, -1.0, 4.0, height=.28, size=(.3, .36), paint="#1b232c")"""
        sk = getattr(self, "_skins", None) or []
        if not sk:
            raise ValueError("skin: this Mesh has no body / lathe / hull / wing yet - call m.skin() right after one of them")
        try:
            return sk[k]
        except IndexError:
            raise ValueError(f"skin: k={k} - this Mesh has {len(sk)} skin(s) (body / lathe / hull / wing calls)") from None

    def mark(self):
        """The number of faces so far: pass it as paint_where(..., since=m.mark()) to recolour only what you add after."""
        return len(self.f)

    def paint_where(self, fn, color, emit=0.0, since=0, facing=None):
        """Recolour the faces already added whose CENTRE (x, y, z, in this Mesh's coordinates) makes fn(x, y, z) true -
        detail without new geometry: window bands, cockpit glass, cheat lines, liveries, racing stripes, a boot-top
        at the waterline, tyre walls, lit windows on a tower. color = "#hex" (None clears paint back to the node colour);
        emit=1 makes them glow. since = only faces added after that mark() (default: all). facing = (x, y, z): only
        faces that look that way (within ~70 deg) - e.g. (1, 0, 0) paints the right side only.
            m.body(fuselage_sections, nose=2)
            m.paint_where(lambda x, y, z: .25 < z < .55 and -14 < y < 12 and (y * 1.9) % 1 < .5, "#d8e6f0", emit=1)  # windows
            m.paint_where(lambda x, y, z: y > 13 and z > .3, "#1b2430")                                        # cockpit glass
        A face is coloured whole, so the edge of a painted patch follows the faces: more seg= / rings= / grid= (or a
        finer curve()) makes it crisper; a band narrower than one face is missed."""
        if not callable(fn):
            raise ValueError("paint_where: fn must be a function (x, y, z) -> True/False, e.g. lambda x, y, z: z > 1.2")
        if not self.v:
            return self
        verts = np.concatenate(self.v)
        p = lin(color) if color is not None else (0.0, 0.0, 0.0, 0.0)
        fv = None if facing is None else norm(v3(facing))
        for i in range(max(int(since), 0), len(self.f)):
            f = self.f[i]
            pts = verts[list(f)]
            if fv is not None:
                nrm = np.zeros(3)
                for k in range(len(pts)):
                    nrm += np.cross(pts[k], pts[(k + 1) % len(pts)])
                ln = np.linalg.norm(nrm)
                if ln < 1e-12 or float(np.dot(nrm / ln, fv)) < 0.34:
                    continue
            cx, cy, cz = pts.mean(axis=0)
            if fn(float(cx), float(cy), float(cz)):
                self.fpaint[i] = p
                self.femit[i] = float(emit)
        return self

    def _chk_outline(self, pts, name):
        try:
            ok = len(pts) >= 3 and all(len(tuple(p)) >= 2 and all(isinstance(c, (int, float, np.floating)) for c in tuple(p)[:2]) for p in pts)
        except TypeError:
            ok = False
        if not ok:
            raise ValueError(f"{name}: the outline must be 3 or more 2D points [(a, b), ...] - got {str(pts)[:80]}")

    def _lathe_new(self, prof, at, rot, seg, arc, start, **kw):
        """Lathe for curve= / arc=: true points on the axis, caps that are always hard edges, closed cut faces."""
        full = arc >= 359.999
        arc = min(max(arc, 1.0), 360.0)
        seg = max(3, int(seg))
        cols = seg if full else seg + 1
        angs = [math.radians(start + arc * j / seg) for j in range(cols)]
        verts, idx = [], []
        for r, z in prof:
            r, z = max(float(r), 0.0), float(z)
            if r <= 1e-6:
                idx.append(len(verts))
                verts.append((0.0, 0.0, z))
            else:
                idx.append(list(range(len(verts), len(verts) + cols)))
                verts += [(r * math.cos(a), r * math.sin(a), z) for a in angs]
        skin = kw.pop("crease", 40.0)
        nx = (lambda j: (j + 1) % cols) if full else (lambda j: j + 1)
        faces, cr = [], []
        for i in range(len(prof) - 1):
            a, b = idx[i], idx[i + 1]
            if isinstance(a, int) and isinstance(b, int):
                continue
            if isinstance(a, int):
                faces += [(a, b[nx(j)], b[j]) for j in range(seg)]
            elif isinstance(b, int):
                faces += [(a[j], a[nx(j)], b) for j in range(seg)]
            else:
                faces += [(a[j], a[nx(j)], b[nx(j)], b[j]) for j in range(seg)]
            cr += [skin] * seg
        axis_v = {}
        for end, low in ((0, True), (len(prof) - 1, False)):
            e = idx[end]
            if isinstance(e, int):
                continue
            if full:
                faces.append(tuple(reversed(e)) if low else tuple(e)); cr.append(1.0)
            else:
                cv = len(verts)
                verts.append((0.0, 0.0, float(prof[end][1])))
                axis_v[end] = cv
                for j in range(seg):
                    faces.append((cv, e[j + 1], e[j]) if low else (cv, e[j], e[j + 1])); cr.append(1.0)
        if not full:
            last = len(prof) - 1
            for j, rev in ((0, False), (seg, True)):
                loop = [idx[i] if isinstance(idx[i], int) else idx[i][j] for i in range(len(prof))]
                if last in axis_v:
                    loop.append(axis_v[last])
                if 0 in axis_v:
                    loop.append(axis_v[0])
                faces.append(tuple(loop[::-1]) if rev else tuple(loop)); cr.append(1.0)   # one flat n-gon
        verts = np.array(verts, dtype=float)
        faces = _closed_out(verts, faces)
        return self._add(verts, faces, at, rot, crease=cr, **kw)

    def mirror(self, axis="x", at=0.0):
        """Add the mirror image of everything added so far, reflected across the plane axis = `at` (default x = 0):
        build one side of a symmetric thing, then mirror it. Faces are re-wound so the copy points outward too."""
        i = "xyz".index(axis)
        if not self.v:
            return self
        verts = np.concatenate(self.v).copy()
        verts[:, i] = 2.0 * float(at) - verts[:, i]
        base = self.nv
        self.v.append(verts)
        self.nv += len(verts)
        self._sync_crease()
        self.fcrease += list(self.fcrease)
        self.fnoink += list(self.fnoink)
        self.fthin += list(self.fthin)
        M3 = np.eye(3)
        M3[i, i] = -1.0
        self.fcn += self._cn_of(self, M3, flip=True)
        for f, p, e, s in list(zip(self.f, self.fpaint, self.femit, self.fsmooth)):
            self.f.append(tuple(base + j for j in reversed(f)))
            self.fpaint.append(p); self.femit.append(e); self.fsmooth.append(s)
        return self

    def radial(self, part, n=6, r=0.0, axis="z", at=(0, 0, 0), start=0.0):
        """n copies of the Mesh `part` spaced evenly around `axis` through `at`, each pushed out by `r` first (along +X
        for axis z, +Y for axis x, +Z for axis y) and turned with its slot: spokes, bolts, blades, fins, chairs round
        a table, columns round a dome."""
        i = "xyz".index(axis)
        off = np.zeros(3)
        off[(i + 1) % 3] = float(r)
        shifted = Mesh().add(part, at=off) if r else part
        for k in range(int(n)):
            ang = start + 360.0 * k / int(n)
            rr = [0.0, 0.0, 0.0]
            rr[i] = ang
            self.add(shifted, at=at, rot=tuple(rr))
        return self

    def _revolve(self, loop, seg=24, **kw):
        """Closed ring: revolve a CLOSED profile loop [(radius, z), ...] (no repeated last point) around Z."""
        m = len(loop)
        verts, faces = [], []
        for i in range(seg):
            a = 2 * math.pi * i / seg
            c, s_ = math.cos(a), math.sin(a)
            for rr, z in loop:
                verts.append((rr * c, rr * s_, z))
        for i in range(seg):
            i2 = (i + 1) % seg
            for j in range(m):
                k = (j + 1) % m
                faces.append((i * m + j, i2 * m + j, i2 * m + k, i * m + k))
        return self._add(verts, faces, **kw)

    def _place(self, sub, at, rot, pre_rot=(0, 0, 0), pre_at=(0, 0, 0), **kw):
        """Merge `sub` turned by pre_rot about its origin, shifted by pre_at, then placed at at / rot;
        paint / emit given here colour all of it (faces that carry their own paint keep it)."""
        v = np.concatenate(sub.v) if sub.v else np.zeros((0, 3))
        v = apply(trs(at, rot), apply(trs(pre_at, pre_rot), v))
        base = self.nv
        self.v.append(v)
        self.nv += len(v)
        self._sync_crease()
        self.fcrease += list(self._crease_of(sub))
        self.fnoink += self._noink_of(sub)
        self.fthin += self._thin_of(sub)
        self.fcn += self._cn_of(sub, (trs(at, rot) @ trs(pre_at, pre_rot))[:3, :3])
        p = lin(kw["paint"]) if kw.get("paint") is not None else None
        e = float(kw["emit"]) if "emit" in kw else None
        for f, fp, fe, fs in zip(sub.f, sub.fpaint, sub.femit, sub.fsmooth):
            self.f.append(tuple(base + j for j in f))
            self.fpaint.append(fp if p is None or fp[3] > 0 else p)
            self.femit.append(fe if e is None else e)
            self.fsmooth.append(fs)
        return self

    # ------------------------------------------------------------------ output
    def build(self, name="mesh", ink=False, ink_angle=28.0, ink_color="#f2f2f2", uv=None, recalc=False, outward=True,
              ink_thin=False):
        """-> bpy mesh. ink=True adds outline geometry (material slots: 0 fill, 1 ink, 2 ink hull). Faces tagged thin
        (lattice bars) - and with ink_thin=True (the studio view) every slender part, measured - keep their outline
        a fraction of their own width on screen (vertex attribute ink_r, read by the ink shaders)."""
        import bpy
        verts = np.concatenate(self.v) if self.v else np.zeros((0, 3))
        faces = list(self.f)
        fpaint, femit, fsmooth = list(self.fpaint), list(self.femit), list(self.fsmooth)
        fcrease = list(self.fcrease) if len(getattr(self, "fcrease", ())) == len(faces) else None
        noink = list(self.fnoink) if len(getattr(self, "fnoink", ())) == len(faces) and any(self.fnoink) else None
        fcn = list(self.fcn) if len(getattr(self, "fcn", ())) == len(faces) and any(c is not None for c in self.fcn) else None
        thin = list(self.fthin) if ink and len(getattr(self, "fthin", ())) == len(faces) and any(self.fthin) else None
        if ink and ink_thin:
            thin = thin or [0.0] * len(faces)
        # safeguard: drop degenerate faces, then make every closed shell point outward (consistent normals
        # for shading, back-face tests and the outline hull) - open sheets keep the winding they were built with
        keep = [i for i, f in enumerate(faces) if len(set(f)) >= 3]
        if len(keep) != len(faces):
            faces = [faces[i] for i in keep]
            fpaint, femit, fsmooth = [fpaint[i] for i in keep], [femit[i] for i in keep], [fsmooth[i] for i in keep]
            fcrease = [fcrease[i] for i in keep] if fcrease is not None else None
            noink = [noink[i] for i in keep] if noink is not None else None
            fcn = [fcn[i] for i in keep] if fcn is not None else None
            thin = [thin[i] for i in keep] if thin is not None else None
        n_fill = len(faces)
        ink_r = None
        ink_d = None
        n_tube = 0
        # the two slow steps (per-face Python) are remembered on disk, keyed by the geometry itself: every render
        # process builds the same meshes, run after run
        slow = n_fill and ((outward and n_fill > 1500) or ink)
        key = _build_key(verts, faces, fsmooth, ink, ink_angle, outward, noink,
                         None if thin is None else list(thin) + [float(bool(ink_thin))]) if slow else None
        hit = _build_cache(key) if key else None
        if hit is not None:
            verts, faces, ink_d, n_tube, ink_r = hit
        else:
            if n_fill and outward:
                faces = _outward(verts, faces)
            if ink and n_fill:
                if thin is not None and ink_thin:
                    thin = _thin_auto(verts, faces, thin, noink)
                verts, faces, ink_d, n_tube, ink_r = _add_ink(verts, faces, ink_angle, fsmooth, noink, thin)
            if key:
                _build_cache(key, (verts, faces, ink_d, n_tube, ink_r))
        if ink and n_fill:
            extra = len(faces) - n_fill
            fpaint += [lin(ink_color)] * extra; femit += [0.0] * extra; fsmooth += [True] * extra
        me = bpy.data.meshes.new(name)
        me.from_pydata(verts.tolist(), [], faces)
        me.polygons.foreach_set("use_smooth", fsmooth)
        if any(fsmooth):
            if fcrease is not None and any(c != _DEFAULT_CREASE for c in fcrease):
                _sharp_edges(me, np.asarray(fcrease + [_DEFAULT_CREASE] * (len(faces) - len(fcrease)), dtype=np.float64))
            else:
                try:
                    me.set_sharp_from_angle(angle=math.radians(_DEFAULT_CREASE))
                except Exception:
                    pass
        if fcn is not None:                     # decals shade with the skin's smooth normal (zero = Blender's own)
            ln = []
            for k, f in enumerate(faces):
                c = fcn[k] if k < len(fcn) else None
                if c is None or len(c) != len(f):
                    ln.extend(((0.0, 0.0, 0.0),) * len(f))
                else:
                    ln.extend(c)
            try:
                me.normals_split_custom_set(ln)
            except Exception:
                pass
        ensure_attrs(me, fpaint, femit)
        if ink_d is not None:
            mi = np.zeros(len(faces), dtype=np.int32)
            mi[n_fill:n_fill + n_tube] = 1
            mi[n_fill + n_tube:] = 2
            me.polygons.foreach_set("material_index", mi)
            att = me.attributes.new("ink_d", "FLOAT_VECTOR", "POINT")
            att.data.foreach_set("vector", ink_d.astype(np.float32).ravel())
            if ink_r is not None:
                att = me.attributes.new("ink_r", "FLOAT", "POINT")
                att.data.foreach_set("value", np.asarray(ink_r, dtype=np.float32))
        if uv is not None:                      # per-vertex (u, v), used by stroke materials
            layer = me.uv_layers.new(name="UVMap")
            li = np.empty(len(me.loops), dtype=np.int32)
            me.loops.foreach_get("vertex_index", li)
            layer.data.foreach_set("uv", np.asarray(uv, dtype=np.float32)[li].ravel())
        me.update()
        return me


class Surface:
    """The skin of one body / lathe / hull / wing in a Mesh, as something to measure and to paint on: get it with
    `sk = m.skin()` right after the operator that made it. Everything goes in the SHAPE'S OWN coordinates (stations
    and heights as you wrote its sections) and comes out in the Mesh's coordinates (its at= / rot= applied).

    Where on the skin - every method takes the station `at` (metres along the shape's axis: a body's section `at`,
    a hull's y, a lathe's z, a wing's x (z for a vertical one)) plus ONE of:
        angle=deg    round the axis, about the section's centre (a body clipped by floor= / ceil=: the middle of
                     what is drawn): 0 = right side (+X for a body along Y), 90 = top, 180 = left, 270 / -90 =
                     bottom (a lathe: 0 = +X, 90 = +Y); 0 .. 360 is one whole turn
        height=z     on one side (side=1 right / -1 left) at that height (a body's z, a hull's z)
        across=x     on the top (side=1) or the bottom (side=-1) at that sideways position (a wing: across = y,
                     side 1 = upper surface)
    Queries (points are (x, y, z) tuples, ON the faces that are drawn):
        sk.point(at, angle=90)            sk.point(at, height=.3, side=-1, out=.05)   (out = that far off the skin)
        sk.normal(at, height=.3)          outward unit normal there
        sk.top(at) / sk.bottom(at)        highest / lowest point of the section on its centre line
        sk.side(at, height=None, side=1)  the flank at that height (default: the section's centre height)
        sk.width(at) / sk.height(at)      full width / height of the section (m)
        sk.range()                        (first, last) station
    Decals - thin painted patches that hug the skin with crisp edges (finely cut along the skin's own faces, lifted
    0.3 % of the local radius, at least 3.5 mm, so they never flicker; no outline ink). paint="#hex", emit=1 glows.
    side=0 paints both flanks. Each returns the Surface, so they chain:
        sk.patch(outline, by="height", side=0)     any outline [(at, v), ...] (or a list of outlines); v is a height
                                                   (by="height"), an angle (by="angle") or a sideways x (by="across")
        sk.row(12, -1.2, 4.2, height=.28, size=(.3, .36))   n rounded windows, centres evenly from station a to b
        sk.band(6.1, 7.4, 20, 160, by="angle")     everything between two stations and two heights / angles; a bound
                                                   may be None (to the bottom / top) or a function of the station
        sk.line([(1, -.4), (1, .6), (2, .6), (2, -.4)], .02, closed=True)   a seam / door line / trim strip
            m.body(fuselage, nose=2); sk = m.skin()
            sk.row(30, -10, 12, height=.35, size=(.25, .32), side=0, paint="#1b232c")         # cabin windows
            sk.band(-12, 13, -.45, -.25, side=0, paint="#1d4f91")                             # cheat line
            sk.band(-13, 14, None, -.9, side=0, paint="#8a8f96")                              # belly
            m.wing(*sk.point(2, height=-.6, side=1), span=12, ...)                              # a wing root ON the skin
    Overlapping decals are stacked 2.5 mm apart in the order they are made. Cost: a window over 2 x 2 faces of the skin
    is ~4 small polygons (~20 triangles); a band costs about the faces it covers."""

    def __init__(self, mesh, kind, make, frame, at, rot, closed=True, by="height", mirror=False):
        self.mesh, self.kind, self._make = mesh, kind, make
        self.A, self.L, self.U = (np.array(v, dtype=float) for v in frame)
        self.at, self.rot = at, rot
        self.closed, self.by, self.mirror = closed, by, mirror
        self._d = None

    # ------------------------------------------------------------------ data
    def _data(self):
        if self._d is None:
            rings, centres = self._make()
            m = max(len(r) for r in rings if np.ndim(r) == 2)
            R = np.array([np.repeat(np.asarray(r, float)[None, :], m, axis=0) if np.ndim(r) == 1 else np.asarray(r, float)
                          for r in rings])
            C = np.asarray(centres, dtype=float)
            st = R[:, 0, :] @ self.A
            size = np.linalg.norm(R - C[:, None, :], axis=2).mean(axis=1)
            self._d = (R, C, st, size, trs(self.at, self.rot))
        return self._d

    def range(self):
        """(first, last) station of the skin."""
        st = self._data()[2]
        return float(st.min()), float(st.max())

    def _s(self, at, onto=True):
        """Station -> fractional ring index (the outermost stretch of skin if the profile passes it twice). onto=False:
        a closed tip stays the tip (decal outlines reach it) instead of stepping onto the skin beside it."""
        memo = self.__dict__.setdefault("_s_memo", {})
        k = (float(at), bool(onto))
        if k not in memo:
            memo[k] = self._s_calc(*k)
        return memo[k]

    def _s_calc(self, at, onto):
        if getattr(self, "_stl", None) is None:            # (plain floats: the loop below runs for every outline point)
            self._stl = [float(x) for x in self._data()[2]]
            self._szl = [float(x) for x in self._data()[3]]
        st, size = self._stl, self._szl
        lo, hi = min(st), max(st)
        if not lo - 1e-6 <= at <= hi + 1e-6:
            raise ValueError(f"{self.kind} skin: station {at:g} is off the skin - it runs from {lo:g} to {hi:g} along its axis")
        best = None
        for i in range(len(st) - 1):
            a, b = st[i], st[i + 1]
            if abs(b - a) < 1e-12 or not min(a, b) - 1e-9 <= at <= max(a, b) + 1e-9:
                continue
            f = min(max((at - a) / (b - a), 0.0), 1.0)
            sz = size[i] * (1 - f) + size[i + 1] * f
            if best is None or sz > best[0] + 1e-9:
                best = (sz, i + f)
        if best is None:
            return 0.0
        s = best[1]
        n = len(st)
        if not onto:
            return s
        for _ in range(60):                                    # a closed tip has no flank: step onto the skin
            i = min(int(s), n - 2)
            f = s - i
            if size[i] * (1 - f) + size[i + 1] * f > 1e-6:
                break
            s = min(s + 0.02, n - 1) if s < (n - 1) / 2 else max(s - 0.02, 0)
        return s

    def _ring(self, s):
        R, C, *_ = self._data()
        n = len(R)
        i = min(max(int(math.floor(s)), 0), n - 2)
        f = s - i
        ring = R[i] * (1 - f) + R[i + 1] * f
        c = C[i] * (1 - f) + C[i + 1] * f
        return ring, c

    def _ring2(self, s):
        """The ring at s and its centre, in 2D (sideways, up) -> (P, c2); remembered (decals ask for the same s often)."""
        memo = self.__dict__.setdefault("_r2_memo", {})
        s = float(s)
        if s not in memo:
            if len(memo) > 4096:
                memo.clear()
            ring, c = self._ring(s)
            P = np.stack([ring @ self.L, ring @ self.U], axis=1)
            a = P if self.closed else P[:-1]
            b = np.roll(P, -1, axis=0) if self.closed else P[1:]
            memo[s] = (P, np.array([c @ self.L, c @ self.U]), a, b - a)
        return memo[s][:2]

    def _t(self, s, by, v, side):
        """(s, value) -> fractional column index on the ring at s."""
        P, c2 = self._ring2(s)
        side = 1.0 if side is None or side >= 0 else -1.0
        if by == "angle":
            a = math.radians(float(v))
            o, d = self._angle_origin(P, c2), np.array([math.cos(a), math.sin(a)])
        elif by == "height":
            lo, hi = P[:, 1].min(), P[:, 1].max()
            e = (hi - lo) * 1e-6 + 1e-9
            o, d = np.array([c2[0], min(max(float(v), lo + e), hi - e)]), np.array([side, 0.0])
        elif by == "across":
            lo, hi = P[:, 0].min(), P[:, 0].max()
            e = (hi - lo) * 1e-6 + 1e-9
            o, d = np.array([min(max(float(v), lo + e), hi - e), c2[1]]), np.array([0.0, side])
        else:
            raise ValueError(f"{self.kind} skin: by={by!r} - give 'height', 'angle' or 'across'")
        a, e_ = self._r2_memo[float(s)][2:]
        den = d[0] * e_[:, 1] - d[1] * e_[:, 0]
        ao = a - o
        with np.errstate(divide="ignore", invalid="ignore"):
            k = (ao[:, 0] * e_[:, 1] - ao[:, 1] * e_[:, 0]) / den
            w = (ao[:, 0] * d[1] - ao[:, 1] * d[0]) / den
        ok = (np.abs(den) > 1e-15) & (w >= -1e-9) & (w <= 1 + 1e-9)
        if not ok.any():
            j = int(np.argmax(P @ d))
            return float(j)
        idx = np.nonzero(ok)[0]
        j = int(idx[np.argmax(k[idx])])
        return j + float(min(max(w[j], 0.0), 1.0))

    clipped = False                                         # a body with floor= / ceil=: see _angle_origin

    def _angle_origin(self, P, c2):
        """Where angles are measured from on a ring P (2D): the section's centre - or, when floor= / ceil= clipped the
        section so that its centre is off the middle of what is drawn (even outside it), the middle of the drawn
        section's height, so that every angle meets the skin once and bands stay clean."""
        if not self.clipped:
            return c2
        lo, hi = float(P[:, 1].min()), float(P[:, 1].max())
        mid = (lo + hi) / 2
        if abs(mid - float(c2[1])) > 0.02 * (hi - lo) + 1e-9:
            return np.array([float(c2[0]), mid])
        return c2

    def _t_angle(self, s, v):
        """Like _t(s, "angle", v), plus which turn round a closed skin the angle is on -> (t, turn): 0 and 360 are
        one turn apart, not the same column (a band from 0 to 360 wraps all the way round)."""
        t = self._t(s, "angle", v, 1)
        if not self.closed:
            return t, 0
        P, c2 = self._ring2(s)
        o = self._angle_origin(P, c2)
        m = len(P)
        a0 = math.degrees(math.atan2(P[0, 1] - o[1], P[0, 0] - o[0]))
        x, y = P[:, 0], P[:, 1]
        ccw = float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)) >= 0
        te = ((float(v) - a0) if ccw else (a0 - float(v))) / 360.0 * m
        return t, int(round((te - t) / m))

    def _P(self, s, t):
        """Bilinear point on the drawn faces at fractional (s, t), local coordinates; arrays in, (k, 3) out."""
        R = self._data()[0]
        n, m = R.shape[0], R.shape[1]
        s = np.atleast_1d(np.asarray(s, float)); t = np.atleast_1d(np.asarray(t, float))
        i = np.clip(np.floor(s).astype(int), 0, n - 2)
        fs = (s - i)[:, None]
        if self.closed:
            tt = np.mod(t, m)
            j = np.floor(tt).astype(int) % m
            ft = (tt - np.floor(tt))[:, None]
            j1 = (j + 1) % m
        else:
            tt = np.clip(t, 0, m - 1)
            j = np.clip(np.floor(tt).astype(int), 0, m - 2)
            ft = (tt - j)[:, None]
            j1 = j + 1
        a = R[i, j] * (1 - ft) + R[i, j1] * ft
        b = R[i + 1, j] * (1 - ft) + R[i + 1, j1] * ft
        return a * (1 - fs) + b * fs

    def _N(self, s, t):
        """Outward unit normals and local radius at fractional (s, t) (central differences over ~1/3 face)."""
        R, C, st, size, _ = self._data()
        n, m = R.shape[0], R.shape[1]
        s = np.atleast_1d(np.asarray(s, float)); t = np.atleast_1d(np.asarray(t, float))
        e = 0.3
        s0, s1 = np.clip(s - e, 0, n - 1), np.clip(s + e, 0, n - 1)
        if self.closed:
            t0, t1 = t - e, t + e
        else:
            t0, t1 = np.clip(t - e, 0, m - 1), np.clip(t + e, 0, m - 1)
        nv = np.cross(self._P(s1, t) - self._P(s0, t), self._P(s, t1) - self._P(s, t0))
        p = self._P(s, t)
        i = np.clip(np.floor(s).astype(int), 0, n - 2)
        f = (s - i)[:, None]
        c = C[i] * (1 - f) + C[i + 1] * f
        rad = p - c
        ln = np.linalg.norm(nv, axis=1)
        bad = ln < 1e-12
        if bad.any():
            nv[bad] = rad[bad]
            ln = np.linalg.norm(nv, axis=1)
            still = ln < 1e-12
            nv[still] = self.A
            ln = np.linalg.norm(nv, axis=1)
        nv = nv / ln[:, None]
        flip = np.einsum("ij,ij->i", nv, rad) < 0
        nv[flip] *= -1
        return nv, np.linalg.norm(rad, axis=1)

    def _where(self, at, angle, height, across, side, what):
        given = [(k, v) for k, v in (("angle", angle), ("height", height), ("across", across)) if v is not None]
        if len(given) > 1:
            raise ValueError(f"{what}: give one of angle= / height= / across=, not {' and '.join(k for k, _ in given)}")
        by, v = given[0] if given else ("angle", 90.0)
        s = self._s(at)
        return s, self._t(s, by, v, side)

    def _out(self, p, vec=False):
        M = self._data()[4]
        p = np.asarray(p, float)
        q = p @ M[:3, :3].T if vec else apply(M, p[None, :])[0]
        return tuple(float(x) for x in q)

    # ------------------------------------------------------------------ queries
    def point(self, at, angle=None, height=None, across=None, side=1, out=0.0):
        """(x, y, z) on the skin at station `at` and angle= / height= (+side) / across= (+side); default angle 90 (the
        top). out = metres off the skin along its normal (negative: into it).
            sk.point(2.0, height=-.5, side=-1)        # where the left wing root meets a fuselage"""
        s, t = self._where(at, angle, height, across, side, f"{self.kind} skin point")
        p = self._P([s], [t])[0]
        if out:
            p = p + self._N([s], [t])[0][0] * float(out)
        return self._out(p)

    def normal(self, at, angle=None, height=None, across=None, side=1):
        """Outward unit normal (x, y, z) of the skin there (same arguments as point)."""
        s, t = self._where(at, angle, height, across, side, f"{self.kind} skin normal")
        return self._out(self._N([s], [t])[0][0], vec=True)

    def _c(self, at):
        ring, c = self._ring(self._s(at))
        return ring, c

    def top(self, at):
        """Highest point of the section at `at` on its centre line (the roof, the deck, a wing's upper surface)."""
        ring, c = self._c(at)
        return self.point(at, across=float(c @ self.L), side=1)

    def bottom(self, at):
        """Lowest point of the section at `at` on its centre line (the keel, the belly)."""
        ring, c = self._c(at)
        return self.point(at, across=float(c @ self.L), side=-1)

    def side(self, at, height=None, side=1):
        """The flank at station `at`, height `height` (default the section's centre); side=1 right, -1 left."""
        ring, c = self._c(at)
        return self.point(at, height=float(c @ self.U) if height is None else height, side=side)

    def width(self, at):
        """Full width of the section at `at` (m, across)."""
        ring, _ = self._c(at)
        x = ring @ self.L
        return float(x.max() - x.min())

    def height(self, at):
        """Full height of the section at `at` (m)."""
        ring, _ = self._c(at)
        z = ring @ self.U
        return float(z.max() - z.min())

    # ------------------------------------------------------------------ decals
    def _t_seam(self, s, by, v, side):
        """_t for one half of a side=0 decal: a point that lies past the top / bottom of the skin (where the two
        halves meet, on the centre line) goes SEAM columns on into the other half, so the halves overlap there
        instead of leaving a hairline of skin between them (each half lies on its own facet's plane)."""
        t = self._t(s, by, v, side)
        if not self.closed or by not in ("height", "across"):
            return t
        P, _ = self._ring2(s)
        k = 1 if by == "height" else 0
        lo, hi = float(P[:, k].min()), float(P[:, k].max())
        if lo + 1e-9 < float(v) < hi - 1e-9:
            return t
        ring, c = self._ring(s)
        x0 = float((c @ self.L) if by == "height" else (c @ self.U))
        a, b = self._P([s, s], [t + self.SEAM, t - self.SEAM])
        sd = 1.0 if side is None or side >= 0 else -1.0
        da, db = (float(q[1 - k]) - x0 for q in (np.array([a @ self.L, a @ self.U]), np.array([b @ self.L, b @ self.U])))
        return (t + self.SEAM if da * sd < db * sd else t - self.SEAM,)

    SEAM = 0.06                                             # columns a side=0 half reaches past the centre line

    def _loops_st(self, loop, by, side, both=False):
        """A user outline [(at, v), ...] -> densified (s, t) loop (t unwrapped round a closed skin). both: one half
        of a side=0 decal (see _t_seam)."""
        R = self._data()[0]
        m = R.shape[1]
        pts = [tuple(float(c) for c in p[:2]) for p in loop]
        pts = _shape.dedup(pts)
        if len(pts) < 3:
            return None
        lo, hi = self.range()
        pts = [(min(max(a, lo), hi), v) for a, v in pts]
        turn = by == "angle" and self.closed                 # unwrapped by the angle's value, not the nearest column
        seam = []

        def t_seam(s, v):
            t = self._t_seam(s, by, v, side)
            if t is not None and isinstance(t, tuple):
                seam.append(True)
                return t[0], 0
            return t, 0
        tf = ((lambda s, v: self._t_angle(s, v)) if turn else t_seam if both
              else (lambda s, v: (self._t(s, by, v, side), 0)))

        def at_(a, v):
            # the column from the skin beside a closed tip (a tip has no flank), the ring index of the tip itself:
            # an outline that reaches the tip covers it, instead of leaving a speck of bare skin there
            return (self._s(a, onto=False), *tf(self._s(a), v))

        def gap(p, q):
            dt = q[1] + m * q[2] - p[1] - m * p[2]
            if self.closed and not turn:
                dt = (dt + m / 2) % m - m / 2
            return math.hypot(q[0] - p[0], dt)
        TOL = 0.02                                           # cells: an outline edge follows its true curve this close

        def refine(pa, pb, A, B, depth=0):
            """Points strictly between pa and pb (both (s, t, turn)) along the outline from A to B (at, v): split
            where the skin bends the straight (s, t) chord away from the true edge (near a tip, a height line
            closing over the top) - crisp, not a polygon of long chords."""
            if depth >= 7:
                return []
            M = ((A[0] + B[0]) / 2, (A[1] + B[1]) / 2)
            pm = at_(*M)
            mid = ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2, pa[2]) if pa[2] == pb[2] else None
            if mid is None:
                mid = ((pa[0] + pb[0]) / 2, (pa[1] + m * pa[2] + pb[1] + m * pb[2]) / 2 - m * pm[2], pm[2])
            if gap(pm, mid) <= TOL:
                return []
            return refine(pa, pm, A, M, depth + 1) + [pm] + refine(pm, pb, M, B, depth + 1)
        conv = [at_(a, v) for a, v in pts]
        out = []
        n = len(pts)
        for i in range(n):
            (a0, v0), (a1, v1) = pts[i], pts[(i + 1) % n]
            (s0, t0, k0_), (s1, t1, k1_) = conv[i], conv[(i + 1) % n]
            dt = abs(t1 + m * k1_ - t0 - m * k0_)
            if self.closed and not turn:
                dt = min(dt, m - dt)
            k = max(1, int(math.ceil(max(abs(s1 - s0), dt) / 0.34)))
            seg = [conv[i]]
            for q in range(1, k):
                f = q / k
                a, v = a0 + (a1 - a0) * f, v0 + (v1 - v0) * f
                seg.append(at_(a, v))
            seg.append(conv[(i + 1) % n])
            for q in range(len(seg) - 1):
                f0, f1 = q / k, (q + 1) / k
                out.append(seg[q])
                out += refine(seg[q], seg[q + 1], (a0 + (a1 - a0) * f0, v0 + (v1 - v0) * f0),
                              (a0 + (a1 - a0) * f1, v0 + (v1 - v0) * f1))
        if turn:                                            # (turns counted from the first point's: it stays exact)
            k0 = out[0][2]
            out = [(s, t if k == k0 else t + m * (k - k0)) for s, t, k in out]
        else:
            out = [(s, t) for s, t, _ in out]
        if seam and self.closed:
            # a half reaching the centre line: its points lie within a quarter turn (+ SEAM) of its own flank, so
            # unwrap round that - the nearest-neighbour unwrap below can go round the wrong way between the two seams
            ring, c = self._ring(out[0][0])
            mid = float(c @ self.U) if by == "height" else float(c @ self.L)
            tc = self._t(out[0][0], by, mid, side)
            out = [(s_, t + m * round((tc - t) / m)) for s_, t in out]
        elif self.closed and not turn:
            un = [out[0]]
            for s, t in out[1:]:
                pt = un[-1][1]
                un.append((s, t + m * round((pt - t) / m)))
            out = un
        return out

    def _decal(self, loops, by, side, paint, emit, mirror=None, st_loops=None):
        by = by or self.by
        if by not in ("height", "angle", "across"):
            raise ValueError(f"{self.kind} skin: by={by!r} - give 'height', 'angle' or 'across'")
        mir = self.mirror if mirror is None else mirror
        # every render process builds the same decals, and cutting them is slow Python: the finished pieces are kept
        # on disk, keyed by the skin and the outline (+ the stacking layer, which depends on earlier decals)
        key = self._decal_key(loops, by, side, st_loops)
        P = _disk_cache("decalP_" + key) if key else None
        if P is not None:
            layer = _decal_layer(self.mesh, P, self.at, self.rot, mir)
            hit = _disk_cache(f"decalV_{key}_{layer}")
            if hit is not None:
                V, faces, CN = hit
                _decal_add(self.mesh, V, faces, CN, paint, emit, self.at, self.rot, mir, oriented=True)
                return self
        else:
            layer = None
        pieces, S, T = self._decal_pieces(loops, by, side, st_loops)
        R = self._data()[0]
        m = R.shape[1]
        P = self._P(S, T)
        N, rad = self._N(S, T)
        if layer is None:
            layer = _decal_layer(self.mesh, P, self.at, self.rot, mir)
        out_sign = self._outward_sign()
        V, CN, faces = [], [], []
        k = 0
        for pc, i, j, tri in pieces:
            n_ = len(pc)
            Pp, Np, rp = P[k:k + n_], N[k:k + n_], rad[k:k + n_]
            k += n_
            j1 = (j + 1) % m if self.closed else j + 1
            corners = [R[i, j], R[i, j1], R[i + 1, j1], R[i + 1, j]]
            if tri is not None:                      # a bent face: this half lies ON one of its two triangles
                base = len(V)
                V.extend(self._on_tri(pc, i, corners, tri, out_sign, layer))
                CN.extend(Np)
                faces += _piece_faces(pc, base)
                continue
            # outward = the way the skin's own face there points (its winding), not "away from the section centre",
            # which is no guide at a closed tip (a drooped nose, a tail cone): a piece never comes out inside-out
            nq = out_sign * _newell(corners)
            if float(nq @ nq) > 1e-24:
                back = Np @ nq < 0
                if back.any():
                    Np = Np.copy()
                    Np[back] *= -1
            lift = max(0.003 * float(rp.mean()), 0.0035) + 0.0025 * layer
            Q = _on_plane(Pp, Np, corners, lift)
            for e in (i, i + 1):                     # a closed tip: every facet's piece meets at ONE lifted point
                pole = self._pole(e, lift)
                if pole is not None:
                    at_e = np.array([abs(p_[0] - e) < 1e-7 for p_ in pc])
                    if at_e.any():
                        Q = np.array(Q, float)
                        Q[at_e] = pole
            base = len(V)
            V.extend(Q); CN.extend(Np)
            faces += _piece_faces(pc, base)
        V, CN = np.array(V), np.array(CN)
        faces = _decal_orient(V, faces, CN)
        if key:
            _disk_cache("decalP_" + key, P)
            _disk_cache(f"decalV_{key}_{layer}", (V, faces, CN))
        _decal_add(self.mesh, V, faces, CN, paint, emit, self.at, self.rot, mir, oriented=True)
        return self

    def _decal_key(self, loops, by, side, st_loops):
        """Disk-cache key of one decal: the skin's drawn rings, its frame and flags, the outline(s) and how they are read."""
        import hashlib
        try:
            if getattr(self, "_gk", None) is None:
                R, C = self._data()[:2]
                g = hashlib.sha1(b"skin-decal-1")
                for a in (R, C, self.A, self.L, self.U):
                    a = np.ascontiguousarray(a, dtype=np.float64)
                    g.update(repr(a.shape).encode()); g.update(a.tobytes())
                g.update(repr((bool(self.closed), bool(self.clipped), float(self.SEAM), float(self.WARP))).encode())
                self._gk = g
            h = self._gk.copy()
            h.update(repr((by, side, st_loops is not None)).encode())
            for lp in (st_loops if st_loops is not None else loops):
                a = np.array([[float(p[0]), float(p[1])] for p in lp], dtype=np.float64)
                h.update(repr(a.shape).encode()); h.update(a.tobytes())
            return h.hexdigest()[:24]
        except Exception:
            return None

    def _decal_pieces(self, loops, by, side, st_loops):
        """The decal's outline(s) cut into pieces, one per skin face it covers -> (pieces, S, T): pieces =
        [(outline in (s, t), i, j, tri)], S / T = every piece's points in order."""
        R = self._data()[0]
        n, m = R.shape[0], R.shape[1]
        sides = (1, -1) if side == 0 and by != "angle" else (side,)
        pieces = []
        for sd in sides:
            for loop in (st_loops if st_loops is not None else loops):
                st = loop if st_loops is not None else self._loops_st(loop, by, sd, both=len(sides) == 2)
                if not st:
                    continue
                if _shape.area2(st) < 0:
                    st = st[::-1]
                ss = [p[0] for p in st]
                i0, i1 = max(0, int(math.floor(min(ss)))), min(n - 1, int(math.ceil(max(ss))))
                E = 0.05                                       # a piece overlaps the next face a little where the
                fold = self._folds()                           # skin folds (no seam between two lifted faces)
                for i in range(i0, i1):
                    row = _shape.clip_slab(st, 0, float(i) - E, float(i + 1) + E)
                    if len(row) < 3:
                        continue
                    ts = [p[1] for p in row]
                    j0, j1 = int(math.floor(min(ts))), int(math.ceil(max(ts)))
                    if not self.closed:
                        j0, j1 = max(j0, 0), min(j1, m - 1)
                    for j in range(j0, j1):
                        jj = j % m if self.closed else j
                        es0, es1, ej0, ej1 = (E if f else 0.0 for f in fold(i, jj))
                        cell = _shape.clip_slab(row, 1, float(j) - ej0, float(j + 1) + ej1)
                        cell = _shape.clip_slab(cell, 0, float(i) - es0, float(i + 1) + es1)
                        cell = _shape.dedup(cell, 1e-10)
                        if len(cell) >= 3 and abs(_shape.area2(cell)) > 1e-10:
                            pieces += self._split_bent(cell, i, j)
        if not pieces:
            raise ValueError(f"{self.kind} skin: the decal outline covers no part of the skin - check its stations "
                             f"(the skin runs {self.range()[0]:g} .. {self.range()[1]:g}) and heights / angles")
        S = np.array([p[0] for pc, *_ in pieces for p in pc])
        T = np.array([p[1] for pc, *_ in pieces for p in pc])
        return pieces, S, T

    def _pole(self, i, lift):
        """Ring i, if it is a closed tip (all one point): that point lifted so it is `lift` clear of every facet
        round it (along the tip's axis) - the facets converge there at different angles, and each lifted along its
        own normal would leave a speck of bare skin at the tip. Else None."""
        R, C, st, size, _ = self._data()
        if size[i] > 1e-9 or not 0 <= i < len(R):
            return None
        nb = i + 1 if i + 1 < len(R) and size[i + 1] > 1e-9 else i - 1
        if not 0 <= nb < len(R) or size[nb] <= 1e-9:
            return None
        P0 = R[i, 0]
        ax = P0 - R[nb].mean(axis=0)
        ln = float(np.linalg.norm(ax))
        if ln < 1e-12:
            return None
        ax = ax / ln
        cmin = 1.0
        m = R.shape[1]
        for j in range(m if self.closed else m - 1):
            nv = np.cross(R[nb, j] - P0, R[nb, (j + 1) % m] - P0)
            lv = float(np.linalg.norm(nv))
            if lv > 1e-14:
                cmin = min(cmin, abs(float(nv @ ax)) / lv)
        return P0 + ax * lift / max(cmin, 0.3)

    WARP = 0.001                                            # a skin face bent more than this (m) is two triangles

    def _split_bent(self, cell, i, j):
        """One decal piece (cell, in (s, t), over the skin face between rings i, i+1 and columns j, j+1 - j unwrapped)
        -> [(piece, i, j, tri)]. A flat face: the piece as it is (tri None). A face bent more than WARP is drawn as
        two triangles; the piece is cut along the diagonal of the pair that lies on top (the ridge of the bend), each
        half then lies parallel to its own triangle (tri = its corners, 0..3 = (i, j), (i, j+1), (i+1, j+1),
        (i+1, j)), so no part of the drawn face pokes through the decal whichever diagonal the renderer picks."""
        R = self._data()[0]
        m = R.shape[1]
        jm = j % m if self.closed else j
        j1 = (jm + 1) % m if self.closed else jm + 1
        C = [R[i, jm], R[i, j1], R[i + 1, j1], R[i + 1, jm]]
        whole = [(cell, i, jm, None)]
        if any(np.linalg.norm(C[a] - C[b]) < 1e-9 for a in range(4) for b in range(a + 1, 4)):
            return whole                                     # a triangle (a closed tip): flat
        nq = _newell(C)
        ln = float(np.linalg.norm(nq))
        if ln < 1e-14:
            return whole
        nq = nq / ln * self._outward_sign()
        cq = np.mean(C, axis=0)
        if float(np.abs((np.array(C) - cq) @ nq).max()) <= self.WARP:
            return whole
        u = lambda p: (p[0] - i, p[1] - j)                   # noqa: E731
        if float(((C[0] + C[2]) / 2 - (C[1] + C[3]) / 2) @ nq) >= 0:    # diagonal (i, j)-(i+1, j+1) on top
            halves = ((lambda p: u(p)[1] - u(p)[0], (0, 1, 2)), (lambda p: u(p)[0] - u(p)[1], (0, 2, 3)))
        else:                                                # diagonal (i, j+1)-(i+1, j)
            halves = ((lambda p: 1 - u(p)[0] - u(p)[1], (0, 1, 3)), (lambda p: u(p)[0] + u(p)[1] - 1, (1, 2, 3)))
        out = []
        for fn, tri in halves:
            h = _shape.dedup(_clip_half(cell, fn), 1e-10)
            if len(h) >= 3 and abs(_shape.area2(h)) > 1e-10:
                out.append((h, i, jm, (tri, j)))
        return out or whole

    def _on_tri(self, pc, i, corners, tri, out_sign, layer):
        """Points of one half of a decal piece on a bent face (see _split_bent): mapped linearly onto the triangle
        it lies on (not the bilinear patch), lifted along that triangle's normal - and the points on the diagonal
        along the mean of both triangles' normals, so the two halves meet exactly (no hairline)."""
        tri, jr = tri
        C = self._data()[1]
        UV = ((0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0))
        X = [np.asarray(c, float) for c in corners]
        nq = out_sign * _newell(X)
        other = {(0, 1, 2): (0, 2, 3), (0, 2, 3): (0, 1, 2), (0, 1, 3): (1, 2, 3), (1, 2, 3): (0, 1, 3)}[tri]

        def tnorm(tt):
            a, b, c = (X[q] for q in tt)
            nv = np.cross(b - a, c - a)
            ln = float(np.linalg.norm(nv))
            nv = nv / ln if ln > 1e-14 else nq / max(float(np.linalg.norm(nq)), 1e-14)
            return nv if float(nv @ nq) >= 0 else -nv
        n1, n2 = tnorm(tri), tnorm(other)
        diag = n1 + n2
        diag = diag / max(1.0 + float(n1 @ n2), 1e-6)
        cen = (C[i] + C[i + 1]) / 2
        rbar = float(np.mean([np.linalg.norm(x - cen) for x in X]))
        lift = max(0.003 * rbar, 0.0035) + 0.0025 * layer
        a, b, c = tri
        (ua, va), (ub, vb), (uc, vc) = UV[a], UV[b], UV[c]
        M = np.array([[ub - ua, uc - ua], [vb - va, vc - va]])
        Mi = np.linalg.inv(M)
        ac = 0 in tri and 2 in tri                      # cut along (i, j)-(i+1, j+1), else (i, j+1)-(i+1, j)
        ondiag = (lambda u, v: abs(u - v) < 1e-7) if ac else (lambda u, v: abs(u + v - 1) < 1e-7)
        out = []
        for s_, t_ in pc:
            u, v = s_ - i, t_ - jr
            l1, l2 = Mi @ np.array([u - ua, v - va])
            p = X[a] + (X[b] - X[a]) * l1 + (X[c] - X[a]) * l2
            out.append(p + (diag if ondiag(u, v) else n1) * lift)
        return out

    def _outward_sign(self):
        """+1 if the skin's faces (ring i -> i+1, column j -> j+1) as wound here point outward, else -1: what most of
        the skin's area says, measured from the section centres (true on the flanks, whatever happens at a tip)."""
        if getattr(self, "_osign", None) is None:
            R, C = self._data()[:2]
            m = R.shape[1]
            mc = m if self.closed else m - 1
            j1 = (np.arange(mc) + 1) % m
            a, b, c, d = R[:-1, :mc], R[:-1, j1], R[1:, j1], R[1:, :mc]
            nv = np.cross(a, b) + np.cross(b, c) + np.cross(c, d) + np.cross(d, a)
            mid = (a + b + c + d) / 4 - ((C[:-1] + C[1:]) / 2)[:, None, :]
            self._osign = 1.0 if float(np.einsum("ijk,ijk->", nv, mid)) >= 0 else -1.0
        return self._osign

    def _folds(self):
        """-> fn(i, j): for the face between rings i, i+1 and columns j, j+1, whether the skin folds by more than
        0.6 deg into its neighbour before / after in s and in t (only there do decal pieces overlap the next face)."""
        if getattr(self, "_fold", None) is None:
            R = self._data()[0]
            n, m = R.shape[0], R.shape[1]
            mc = m if self.closed else m - 1
            j1 = (np.arange(mc) + 1) % m
            a, b, c, d = R[:-1, :mc], R[:-1, j1], R[1:, j1], R[1:, :mc]
            nv = np.cross(a, b) + np.cross(b, c) + np.cross(c, d) + np.cross(d, a)
            ln = np.linalg.norm(nv, axis=2, keepdims=True)
            QN = np.where(ln > 1e-14, nv / np.maximum(ln, 1e-300), 0.0)
            cmin = math.cos(math.radians(0.6))

            def fold(i, j):
                out = []
                for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    i2, j2 = i + di, j + dj
                    if self.closed:
                        j2 %= m
                    if not (0 <= i2 < n - 1 and 0 <= j2 < mc):
                        out.append(False)
                        continue
                    out.append(float(QN[i, j] @ QN[i2, j2]) < cmin)
                return out
            self._fold = fold
        return self._fold

    # ------------------------------------------------------------------ metric help for decals
    def _jac(self, a, v, by, side):
        """How the skin point moves per unit of station and of v (height m / angle deg / across m) at (a, v) ->
        (J (3, 2) in metres per unit, unit skin normal). Central differences, unwrapped round a closed skin."""
        lo, hi = self.range()
        ha = max((hi - lo) * 2e-4, 1e-5)
        hv = 0.05 if by == "angle" else 1e-3
        m = self._data()[0].shape[1]
        a0, a1 = max(a - ha, lo), min(a + ha, hi)

        def P(aa, vv, ref=None):
            s_ = self._s(aa)
            t_ = self._t(s_, by, vv, side)
            if ref is not None and self.closed:
                t_ += m * round((ref - t_) / m)
            return self._P([s_], [t_])[0], t_
        p0, t0 = P(a, v)
        pa0, _ = P(a0, v, t0); pa1, _ = P(a1, v, t0)
        pv0, _ = P(a, v - hv, t0); pv1, _ = P(a, v + hv, t0)
        J = np.stack([(pa1 - pa0) / max(a1 - a0, 1e-12), (pv1 - pv0) / (2 * hv)], axis=1)
        n = np.cross(J[:, 0], J[:, 1])
        ln = float(np.linalg.norm(n))
        return J, (n / ln if ln > 1e-12 else np.array([0.0, 0.0, 1.0]))

    def _distorted(self, J, g):
        """Is (station, v) far from square metres here? g = metres per unit of v the plain tools assume (1, or the
        radius per degree): stretched or squashed more than 25 %, or slanted (the two directions > 75 deg apart)."""
        A = J @ np.diag([1.0, 1.0 / g])
        n0, n1 = float(np.linalg.norm(A[:, 0])), float(np.linalg.norm(A[:, 1]))
        if min(n0, n1) < 1e-9:
            return True
        cos = abs(float(A[:, 0] @ A[:, 1])) / (n0 * n1)
        return not (0.8 <= n0 <= 1.25 and 0.8 <= n1 <= 1.25 and cos < 0.26)

    def _warn_param(self, pts, by, side, what):
        """One warning line when an outline lies where its coordinates are badly distorted on the skin (a height
        near the top of a section, an angle round a centre that moves fast): the decal comes out skewed / smeared."""
        try:
            bad, total = [], 0
            for a, v in pts[:: max(1, len(pts) // (96 if what == "row" else 24))]:
                total += 1
                J, _ = self._jac(float(a), float(v), by, side)
                n0, n1 = float(np.linalg.norm(J[:, 0])), float(np.linalg.norm(J[:, 1]))
                cos = abs(float(J[:, 0] @ J[:, 1])) / max(n0 * n1, 1e-12)
                if by == "angle" and cos > 0.92 and what != "line":
                    bad.append((a, "the section's centre moves fast there, so angle lines run slanted across the skin "
                                   "- use height= (or by=\"height\") there"))
                elif by == "height" and n1 > 8.0:
                    bad.append((a, "the skin is nearly level across there, so a little height is a lot of skin "
                                   "- use angle= (or by=\"angle\") there"))
                elif by == "across" and n1 > 8.0:
                    bad.append((a, "the skin is nearly upright across there - use height= there"))
            # an outline merely touching such a place (a band's corner at the top of a tapering nose) is fine: only
            # one mostly lying there (or a window / a line point in it) gets smeared
            if bad and (what in ("row", "line") or len(bad) * 2 >= total):
                a, why = bad[0]
                msg = f"{self.kind} skin {what} by {by} at station {float(a):.2f}: {why}"
                if msg not in _WARNED and not _QUIET:
                    _WARNED.add(msg)
                    print("UMBRA_WARN " + msg, flush=True)
        except Exception:
            pass

    def _metric_stroke(self, pts, width, by, side, closed, g):
        """_shape.stroke done in metres ON the skin: the path densified (pieces no longer than ~3 widths), each
        point offset sideways by width / 2 along the skin, then turned back into (station, v) with the local
        derivatives - a line keeps its width where the coordinates stretch or slant (a shoulder, a nose).
        -> None where the coordinates are square metres anyway (the plain stroke is used: same result as always)."""
        pts = _shape.dedup([tuple(map(float, p[:2])) for p in pts], closed=closed)
        n = len(pts)
        if n < 2:
            return None
        Js = [self._jac(a, v, by, side) for a, v in pts]
        if not any(self._distorted(J, g) for J, _ in Js):
            return None
        step = max(3.0 * float(width), 0.02)
        dense = []
        segs = n if closed else n - 1
        for i in range(segs):
            a, b = pts[i], pts[(i + 1) % n]
            Jm = (Js[i][0] + Js[(i + 1) % n][0]) / 2
            L = float(np.linalg.norm(Jm @ np.array([b[0] - a[0], b[1] - a[1]])))
            k = max(1, min(int(math.ceil(L / step)), 200))
            dense += [(a[0] + (b[0] - a[0]) * q / k, a[1] + (b[1] - a[1]) * q / k) for q in range(k)]
        if not closed:
            dense.append(pts[-1])
        n = len(dense)
        J = [self._jac(a, v, by, side) for a, v in dense]
        hw = float(width) / 2

        def side_dir(i, a, b):                   # sideways unit vector (m) at point i for the segment a -> b
            Ji, ni = J[i]
            sv = np.cross(ni, Ji @ np.array([dense[b][0] - dense[a][0], dense[b][1] - dense[a][1]]))
            ln = float(np.linalg.norm(sv))
            return sv / ln if ln > 1e-12 else None
        off = []
        for i in range(n):
            has_in, has_out = closed or i > 0, closed or i < n - 1
            s_in = side_dir(i, (i - 1) % n, i) if has_in else None
            s_out = side_dir(i, i, (i + 1) % n) if has_out else None
            if s_in is None and s_out is None:
                return None
            if s_in is None or s_out is None:
                mv, k = (s_out if s_in is None else s_in), 1.0
            else:
                mv = s_in + s_out
                lm = float(np.linalg.norm(mv))
                if lm < 1e-9:
                    mv, k = s_in, 1.0
                else:
                    mv = mv / lm
                    k = 1.0 / max(float(mv @ s_in), 0.3)
            dp = np.linalg.lstsq(J[i][0], mv * hw * k, rcond=None)[0]
            off.append((float(dp[0]), float(dp[1])))
        out = []
        for i in range(n if closed else n - 1):
            j = (i + 1) % n
            a, b = dense[i], dense[j]
            out.append([(a[0] - off[i][0], a[1] - off[i][1]), (b[0] - off[j][0], b[1] - off[j][1]),
                        (b[0] + off[j][0], b[1] + off[j][1]), (a[0] + off[i][0], a[1] + off[i][1])])
        return out

    def patch(self, outline, by=None, side=1, paint=None, emit=0.0, mirror=None):
        """Paint any outline on the skin: outline = [(at, v), ...] (or a list of such outlines), v read by `by`
        ("height" (default for body / hull), "angle" (default for lathe), "across" (default for wing)); side picks the
        flank (1 / -1; 0 = both) for height / across. Outlines from fillet / curve / arc_pts / rounded_rect work:
            sk.patch(arc_pts((3.0, .2), .18, 0, 360, 16)[:-1], side=0, paint="#222")      # round portholes
            sk.patch([(6.2, 30), (7.3, 50), (7.3, 130), (6.2, 150)], by="angle", paint=GLASS)   # a windscreen
        mirror (wings built with mirror=True: default True) paints the twin as well."""
        loops = [outline] if _is_pt(outline[0]) else list(outline)
        self._warn_param([p_ for lp in loops for p_ in lp], by or self.by, 1 if side == 0 else side, "patch")
        return self._decal(loops, by, side, paint, emit, mirror)

    def row(self, n, start, end, height=None, angle=None, across=None, size=(0.3, 0.35), r=None, side=0, paint=None,
            emit=0.0, skip=()):
        """n rounded rectangles (windows, portholes with r = half the size, vents, lamps) with their CENTRES evenly
        from station `start` to `end`, at height= (side 1 / -1 / 0 = both flanks) / angle= / across=. size =
        (along the axis (m), across it (m for height / across, degrees for angle)); r = corner radius (default 30 %
        of the smaller size). skip = indices to leave out (a door where window 7 would be).
            sk.row(10, -1.1, 4.0, height=.28, size=(.28, .34), paint="#1b232c")"""
        if height is not None:
            by, v = "height", height
        elif angle is not None:
            by, v, side = "angle", angle, 1
        elif across is not None:
            by, v = "across", across
        else:
            raise ValueError("row: say where - height= (with side=), angle= or across=")
        n = int(n)
        w, h = (float(size), float(size)) if isinstance(size, (int, float)) else (float(size[0]), float(size[1]))
        cs = [start + (end - start) * (k / (n - 1) if n > 1 else 0.0) for k in range(n)]
        loops = []
        for k, c in enumerate(cs):
            if k in set(skip):
                continue
            lp = _shape.rounded_rect(c, v, w, h, r)
            if by != "angle":
                lp = self._metric_window(c, v, w, h, r, by, 1 if side == 0 else side) or lp
            loops.append(lp)
        self._warn_param([p_ for lp in loops for p_ in lp[:: max(1, len(lp) // 8)]], by, 1 if side == 0 else side, "row")
        return self._decal(loops, by, side, paint, emit)

    def _metric_window(self, c, v, w, h, r, by, side):
        """A row window where (station, height / across) are far from square metres (near the top of a section, on
        a steep nose): the rounded rectangle laid out in metres on the skin round its centre and turned back into
        (station, v) with the local derivatives, so it keeps its size and shape. None where nothing needs it."""
        try:
            J, nrm = self._jac(float(c), float(v), by, side)
            if not self._distorted(J, 1.0):
                return None
            e1 = J[:, 0] / max(float(np.linalg.norm(J[:, 0])), 1e-12)
            e2 = np.cross(nrm, e1)
            e2 = e2 / max(float(np.linalg.norm(e2)), 1e-12)
            if float(e2 @ J[:, 1]) < 0:
                e2 = -e2
            Ji = np.linalg.pinv(J)
            out = []
            for x, y in _shape.rounded_rect(0.0, 0.0, w, h, r):
                d = Ji @ (e1 * x + e2 * y)
                out.append((float(c + d[0]), float(v + d[1])))
            return out
        except Exception:
            return None

    def band(self, start, end, lo=None, hi=None, by=None, side=0, paint=None, emit=0.0, steps=24):
        """Everything between stations start .. end and between lo .. hi (heights for by="height", angles for "angle",
        sideways x for "across"). lo / hi may be numbers, None (= the bottom / top of the skin; by="angle": 0 .. lo + 360,
        all the way round) or functions of the station (a cheat line that sweeps up toward the tail: lo=lambda a: -.3 + .02 * max(a - 8, 0)).
            sk.band(-12, 13, -.45, -.25, paint="#1d4f91")            # a stripe along both flanks
            sk.band(-14, 15, None, -1.0, paint="#9aa0a6")            # the belly
            sk.band(6.2, 7.4, 25, 155, by="angle", paint=GLASS)     # a windscreen band over the top"""
        by = by or self.by
        if by == "angle":
            side = 1
            lo = 0.0 if lo is None else lo
            if hi is None:
                hi = (lambda a, f=lo: f(a) + 360.0) if callable(lo) else float(lo) + 360.0
        big = 1e6

        def val(b, a, default):
            if b is None:
                return default
            return float(b(a)) if callable(b) else float(b)
        if (by == "angle" and self.closed and not callable(lo) and not callable(hi)
                and abs(float(hi) - float(lo) - 360.0) < 1e-9):
            # all the way round: no seam of its own - the band's two ends would meet inside a face (a hairline
            # there); cut it along a column of the skin instead, straight to a closed tip if it reaches one
            m = self._data()[0].shape[1]
            s0, s1 = sorted((self._s(start, onto=False), self._s(end, onto=False)))
            j0 = math.floor(self._t(self._s(start), "angle", float(lo), 1))
            # (its end runs a hair past its start, as pieces on folding faces overlap their neighbours: no crack)
            ts = [float(j0 + q) for q in range(m + 1)] + [j0 + m + 0.05]
            return self._decal(None, by, side, paint, emit,
                               st_loops=[[(s0, t_) for t_ in ts] + [(s1, t_) for t_ in reversed(ts)]])
        k = max(2, int(steps))
        aa = [start + (end - start) * q / k for q in range(k + 1)]
        bottom = [(a, val(lo, a, -big)) for a in aa]
        top = [(a, val(hi, a, big)) for a in reversed(aa)]
        self._warn_param([p_ for p_ in bottom + top if abs(p_[1]) < big], by, 1 if side == 0 else side, "band")
        return self._decal([bottom + top], by, side, paint, emit)

    def line(self, path, width=0.02, by=None, side=1, closed=False, paint=None, emit=0.0):
        """A painted line of `width` (m) along path = [(at, v), ...]: door and panel shut lines, trim and chrome strips,
        seams, pinstripes, a waterline. closed=True for a loop (a door outline). With by="angle" the width is
        still in metres (converted with the local radius).
            sk.line(fillet([(.4, -.5), (1.4, -.5), (1.4, .55), (.4, .55)], .08), .012, closed=True, paint="#222")"""
        by = by or self.by
        pts = [tuple(float(c) for c in p[:2]) for p in path]
        if by == "angle":
            rs = []
            for a, v in pts:
                s = self._s(a)
                rs.append(float(self._N([s], [self._t(s, "angle", v, 1)])[1][0]))
            kk = max(sum(rs) / len(rs), 1e-6) * math.pi / 180
            quads = [[(a, v / kk) for a, v in q] for q in _shape.stroke([(a, v * kk) for a, v in pts], width, closed)]
        else:
            kk = 1.0
            quads = _shape.stroke(pts, width, closed)
        self._warn_param([(a0 + (a1 - a0) * q / 8, v0 + (v1 - v0) * q / 8)
                          for (a0, v0), (a1, v1) in zip(pts, pts[1:] + (pts[:1] if closed else [])) for q in range(8)]
                         or pts, by, 1 if side == 0 or by == "angle" else side, "line")
        sides = (1, -1) if side == 0 else (side,)
        for sd in sides:
            # where (station, v) are far from square metres (a shoulder, a nose, an angle round a moving centre) the
            # line is thickened in metres on the skin instead, so it keeps its width and runs smooth
            try:
                mq = self._metric_stroke(pts, width, by, 1 if by == "angle" else sd, closed, kk)
            except Exception:
                mq = None
            self._decal(mq or quads, by, sd, paint, emit)
        return self


def _path_fn(c, what):
    """A lattice chord -> (function u -> point, the u of its own points)."""
    if callable(c):
        return (lambda u: v3(c(float(u)))), []
    try:
        pts = [v3(p) for p in c]
    except Exception:
        raise ValueError(f"{what}: a chord is a list of 3D points or a function u -> (x, y, z)") from None
    if len(pts) < 2:
        raise ValueError(f"{what}: a chord needs at least 2 points")
    P = np.array(pts)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    if cum[-1] < 1e-12:
        raise ValueError(f"{what}: all its points are the same point")
    cum = cum / cum[-1]

    def fn(u):
        u = min(max(float(u), 0.0), 1.0)
        i = int(np.clip(np.searchsorted(cum, u, side="right") - 1, 0, len(P) - 2))
        d = cum[i + 1] - cum[i]
        f = (u - cum[i]) / d if d > 1e-15 else 0.0
        return P[i] + (P[i + 1] - P[i]) * f
    return fn, [float(x) for x in cum]


def _bar(sub, pts, radii, seg, nrm=None, flat=False, thin=False, **pk):
    """A straight / bent bar through pts with a radius per point: round (seg sides, faces aligned with the frame) or,
    flat=True, a strip 2 r wide and 0.6 r thick lying in the plane whose normal is `nrm`. thin=True tags its faces
    with their radius (Mesh.fthin): the outline then never swamps the bar when it is only a few pixels wide."""
    P = []
    R = []
    for p, r in zip(pts, radii):
        p = v3(p)
        if not P or np.linalg.norm(p - P[-1]) > 1e-9:
            P.append(p); R.append(float(r))
    if len(P) < 2:
        return
    n = len(P)
    rings = []
    prev = None
    for i, p in enumerate(P):
        d = norm(P[min(i + 1, n - 1)] - P[max(i - 1, 0)])
        if prev is None:
            u = None
            if nrm is not None:
                w0 = np.asarray(nrm, float) - d * float(np.dot(nrm, d))
                if np.linalg.norm(w0) > 1e-6:
                    u = norm(np.cross(norm(w0), d))
            if u is None:
                ref = np.array([0, 0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0, 0])
                u = norm(np.cross(ref, d))
        else:
            u = norm(prev - d * np.dot(prev, d))
        w = np.cross(d, u)
        prev = u
        r = R[i]
        if flat:
            sec = [(r, 0.3 * r), (-r, 0.3 * r), (-r, -0.3 * r), (r, -0.3 * r)]
        else:
            sec = [(r * math.cos(2 * math.pi * (j + 0.5) / seg), r * math.sin(2 * math.pi * (j + 0.5) / seg)) for j in range(seg)]
        rings.append([p + u * a + w * b for a, b in sec])
    if thin:
        m = len(rings[0])
        pk = dict(pk, thin=[max(R[i], R[i + 1]) for i in range(n - 1) for _ in range(m)] + [R[0], R[-1]])
    sub.loft(rings, **pk)


def _revolve_painted(sub, loop, seg, paint_edges, color, **pk):
    """Revolve a closed (radius, z) loop; the faces swept by the edges in paint_edges get `color`."""
    k = len(sub.f)
    sub._revolve(loop, seg, **pk)
    if color is not None and paint_edges:
        p = lin(color)
        m = len(loop)
        for i in range(seg):
            for j in paint_edges:
                sub.fpaint[k + i * m + j] = p
    return sub


def _wheel_car(sub, r, w, hub, seg, bolts, spokes, rim, whitewall, flange, fs, crank, cw, pk, hk):
    seg = 28 if seg is None else seg
    rr = r * (0.62 if rim is None else float(rim))
    H = r - rr
    side = [(rr, 0.40), (rr + 0.25 * H, 0.47), (rr + 0.55 * H, 0.50), (rr + 0.80 * H, 0.48), (rr + 0.93 * H, 0.42), (r, 0.33)]
    loop = [(a, -b * w) for a, b in side] + [(a, b * w) for a, b in reversed(side)]
    ww = None if not whitewall else ("#f2f0e8" if whitewall is True else whitewall)
    _revolve_painted(sub, loop, seg, (1, 2, 8, 9), ww, **pk)
    hc = r * (0.26 if hub is None else float(hub))
    hc = min(hc, rr * 0.7)
    prof = [(0, -0.25 * w), (rr * 0.985, -0.25 * w, "corner"), (rr * 0.985, 0.41 * w, "corner"), (rr * 1.03, 0.45 * w, "corner"),
            (rr * 0.93, 0.45 * w, "corner"), (rr * 0.82, 0.22 * w, "corner"), (hc, 0.22 * w, "corner"), (hc * 0.96, 0.28 * w),
            (hc * 0.62, 0.37 * w), (0, 0.40 * w)]
    sub.lathe(prof, curve=True, seg=seg, n=24, **hk)
    rb = (hc + rr * 0.82) / 2
    for i in range(max(bolts, 0) if not spokes else 0):
        a = 2 * math.pi * (i + 0.5) / bolts
        sub.cyl(r * 0.022, 0.05 * w, at=(rb * math.cos(a), rb * math.sin(a), 0.2 * w), seg=6, **hk)
    for i in range(max(spokes, 0)):
        a = 2 * math.pi * i / spokes
        ca, sa = math.cos(a), math.sin(a)
        sub.tube([(hc * 0.9 * ca, hc * 0.9 * sa, 0.27 * w), (rr * 0.9 * ca, rr * 0.9 * sa, 0.36 * w)], r=r * 0.035,
                 r_end=r * 0.025, seg=6, **hk)


def _wheel_rail(sub, r, w, hub, seg, bolts, spokes, rim, whitewall, flange, fs, crank, cw, pk, hk):
    seg = 32 if seg is None else seg
    fl = r * (0.07 if flange is None else float(flange))
    ti = r * 0.86
    loop = [(ti, -0.5 * w), (0.985 * r, -0.5 * w), (r, -0.40 * w), (r * 1.004, 0.12 * w), (r + 0.35 * fl, 0.2 * w),
            (r + 0.85 * fl, 0.28 * w), (r + fl, 0.36 * w), (r + 0.9 * fl, 0.46 * w), (r + 0.6 * fl, 0.5 * w), (ti, 0.5 * w)]
    loop = [(a, fs * z) for a, z in loop]
    sub._revolve(loop, seg, **pk)                                            # the tyre with its flange
    rim_o = ti - r * 0.004
    sub._revolve([(r * 0.76, -0.4 * w), (rim_o, -0.4 * w), (rim_o, 0.4 * w), (r * 0.76, 0.4 * w)], seg, **hk)   # wheel rim
    hr = r * (0.2 if hub is None else float(hub))
    if spokes > 0:
        for i in range(spokes):
            a = 2 * math.pi * (i + 0.5) / spokes
            ca, sa = math.cos(a), math.sin(a)
            sub.tube([(hr * 0.8 * ca, hr * 0.8 * sa, 0), (r * 0.78 * ca, r * 0.78 * sa, 0)], r=r * 0.042, r_end=r * 0.026,
                     seg=6, **hk)
    else:
        sub.cyl(r * 0.78, 0.3 * w, seg=seg, centered=True, **hk)                # disc web
    if hr > 1e-4:
        sub.cyl(hr, w * 1.1, seg=max(12, seg // 2), centered=True, **hk)       # hub boss
        for i in range(max(bolts, 0) if not crank else 0):
            a = 2 * math.pi * (i + 0.5) / bolts
            sub.cyl(hr * 0.12, w * 0.08, at=(hr * 0.62 * math.cos(a), hr * 0.62 * math.sin(a), -fs * 0.55 * w - (w * 0.08 if fs > 0 else 0)),
                    seg=6, **hk)
    if crank > 0:
        cx = r * crank
        sub.cyl(r * 0.13, 0.5 * w, at=(cx, 0, -fs * 0.15 * w), seg=16, centered=True, **hk)               # crank boss
        z0 = 0.3 * w if fs < 0 else -0.68 * w
        sub.cyl(r * 0.05, 0.38 * w, at=(cx, 0, z0), seg=10, **hk)                                       # crank pin
    if cw:
        rm, bw = r * 0.6, r * 0.3
        sub.arc(rm, 110, bw, 0.36 * w, at=(0, 0, -0.18 * w), start=180 - 55, seg=14, **hk)              # counterweight


def _wheel_wire(sub, r, w, hub, seg, bolts, spokes, rim, whitewall, flange, fs, crank, cw, pk, hk):
    n = 36 if seg is None else seg
    sub.torus(r - w / 2, w / 2, seg=n, sides=10, **pk)                                                      # tyre
    ri, ro = r - 1.12 * w, r - 0.8 * w
    sub._revolve([(ri, -0.3 * w), (ro, -0.34 * w), (ro, 0.34 * w), (ri, 0.3 * w)], n, **hk)                # rim
    hr = r * (0.05 if hub is None else float(hub))
    hw = max(1.0 * w, 0.06 * r)
    sub.cyl(hr * 0.6, hw * 2.4, seg=10, centered=True, **hk)                                               # axle tube
    for zz in (-hw, hw):
        sub.cyl(hr, hw * 0.12, at=(0, 0, zz - hw * 0.06), seg=12, **hk)                                    # hub flanges
    N = spokes if spokes > 0 else 32
    rs = max(r * 0.004, 0.0012)
    for i in range(N):
        a = 2 * math.pi * i / N
        sd = 1.0 if i % 2 else -1.0
        da = (0.5 if (i // 2) % 2 else -0.5) * 2 * math.pi / N * 3
        hp = (hr * 0.85 * math.cos(a + da), hr * 0.85 * math.sin(a + da), sd * hw)
        rp = (ri * 1.01 * math.cos(a), ri * 1.01 * math.sin(a), sd * 0.1 * w)
        sub.tube([hp, rp], r=rs, seg=3, **hk)


def _pivot(pts, pivot):
    if isinstance(pivot, str):
        if pivot in ("centre", "center"):
            return _shape.centroid([tuple(map(float, p[:2])) for p in pts])
        if pivot == "origin":
            return (0.0, 0.0)
        raise ValueError(f"extrude: pivot={pivot!r} - give 'centre', 'origin' or a point (x, y)")
    try:
        return (float(pivot[0]), float(pivot[1]))
    except (TypeError, ValueError, IndexError):
        raise ValueError(f"extrude: pivot={pivot!r} - give 'centre', 'origin' or a point (x, y)") from None


def _is_pt(p):
    try:
        return len(p) >= 2 and isinstance(p[0], (int, float, np.floating, np.integer))
    except TypeError:
        return False


def _xf_normals(n, M3):
    """Normals (k, 3) through the linear map M3 (inverse transpose), unit length."""
    try:
        A = np.linalg.inv(M3).T
    except np.linalg.LinAlgError:
        A = M3
    out = n @ A.T
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def _grow_tri(t, off):
    """A counter-clockwise 2D triangle with edge k (t[k] -> t[k+1]) pushed outward by off[k]."""
    lines = []
    for k in range(3):
        a, b = np.array(t[k]), np.array(t[(k + 1) % 3])
        e = b - a
        ln = np.linalg.norm(e) or 1.0
        nrm = np.array([e[1], -e[0]]) / ln                     # outward for a counter-clockwise triangle
        lines.append((a + nrm * off[k], e))
    out = []
    for k in range(3):
        (p, u), (q, v) = lines[k - 1], lines[k]
        den = u[0] * v[1] - u[1] * v[0]
        if abs(den) < 1e-15:
            out.append(tuple(q))
            continue
        s = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / den
        out.append(tuple(p + u * s))
    return out


def _decal_layer(mesh, P, at, rot, mirror=False):
    """Stacking level of a new decal (points P, local): one above every earlier decal of this Mesh whose box it
    touches. Registers its box."""
    M = trs(at, rot)
    boxes = [apply(M, P)]
    if mirror:
        boxes.append(apply(M, P * np.array([-1.0, 1.0, 1.0])))
    reg = getattr(mesh, "_decals", None)
    if reg is None:
        reg = mesh._decals = []
    layer = 0
    for Pw in boxes:
        lo, hi = Pw.min(axis=0), Pw.max(axis=0)
        for a, b, ly in reg:
            if np.all(lo <= b + 1e-4) and np.all(hi >= a - 1e-4):
                layer = max(layer, ly + 1)
    for Pw in boxes:
        reg.append((Pw.min(axis=0), Pw.max(axis=0), layer))
    return layer


def _on_plane(Pp, Np, corners, lift, warp_max=0.001):
    """Decal piece points -> lifted onto the plane of the face under them (that face's own Newell normal and mean,
    exactly as the z-fight check sees it), so the piece is parallel to it, `lift` above. A face bent more than
    warp_max keeps the points as they are, lifted along their normals."""
    C = []
    for c in corners:
        c = np.asarray(c, float)
        if not any(np.linalg.norm(c - q) < 1e-9 for q in C):
            C.append(c)
    if len(C) >= 3:
        Cl = [c.tolist() for c in C]
        C = np.array(C)
        x = y = z = 0.0
        for i in range(len(Cl)):
            c = _cross3(Cl[i], Cl[(i + 1) % len(Cl)])
            x += c[0]; y += c[1]; z += c[2]
        nv = np.array((x, y, z))
        ln = np.linalg.norm(nv)
        if ln > 1e-14:
            nv /= ln
            if float(nv @ Np.sum(axis=0)) < 0:
                nv = -nv
            cq = C.mean(axis=0)
            if float(np.abs((C - cq) @ nv).max()) <= warp_max:
                return Pp - ((Pp - cq) @ nv)[:, None] * nv[None, :] + nv[None, :] * lift
    return Pp + Np * lift


def _clip_half(poly, fn):
    """The part of a 2D polygon where the linear function fn(p) >= 0 (Sutherland-Hodgman, one edge)."""
    out = []
    n = len(poly)
    for k in range(n):
        p, q = poly[k], poly[(k + 1) % n]
        fp, fq = fn(p), fn(q)
        if fp >= 0:
            out.append(tuple(p))
        if (fp >= 0) != (fq >= 0):
            w = fp / (fp - fq)
            out.append((p[0] + (q[0] - p[0]) * w, p[1] + (q[1] - p[1]) * w))
    return out


def _newell(corners):
    """Area-weighted normal (Newell) of a polygon given as 3D points (repeated corners are harmless)."""
    C = np.asarray(corners, float)
    return np.cross(C, np.roll(C, -1, axis=0)).sum(axis=0)


def _piece_faces(pc, base):
    """Faces (global indices from base) of one decal piece, its outline pc in 2D: the piece itself if convex, else
    triangles."""
    n = len(pc)
    if _shape.convex(pc):
        return [tuple(range(base, base + n))]
    tri = _earclip(pc)
    if tri is None:
        from mathutils import Vector
        from mathutils.geometry import tessellate_polygon
        tri = [tuple(x) for x in tessellate_polygon([[Vector((x, y, 0.0)) for x, y in pc]])]
    return [(base + a, base + b, base + c) for a, b, c in tri if len({a, b, c}) == 3]


_WARNED = set()
_QUIET = []          # non-empty while the kit builds its own vehicles: no decal warnings meant for scene authors


def _cross3(a, b):
    """3D cross product of two short sequences, as plain floats (np.cross costs ~20 us a call; same arithmetic)."""
    a0, a1, a2 = a
    b0, b1, b2 = b
    return (a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0)


def _decal_orient(V, faces, CN):
    """Decal faces wound to face along CN (the skin's smooth normal at each point)."""
    Vl = V.tolist()
    out = []
    for f in faces:
        q = [Vl[i] for i in f]
        x = y = z = 0.0
        for i in range(len(q)):
            c = _cross3(q[i], q[(i + 1) % len(q)])
            x += c[0]; y += c[1]; z += c[2]
        out.append(tuple(f) if float(np.array((x, y, z)) @ CN[list(f)].sum(axis=0)) >= 0 else tuple(f[::-1]))
    return out


def _decal_add(mesh, V, faces, CN, paint, emit, at=(0, 0, 0), rot=(0, 0, 0), mirror=False, oriented=False):
    """Add decal faces (points V, local, already lifted; CN = the skin's smooth normal at each point, kept as the
    faces' shading normals): wound to face along CN (oriented=True: they already are), marked no-ink."""
    out = list(faces) if oriented else _decal_orient(V, faces, CN)
    kw = dict(paint=paint, emit=emit, smooth=True)
    mesh._add(V, out, at, rot, noink=True, cnormals=CN, **kw)
    if mirror:
        fl = np.array([-1.0, 1.0, 1.0])
        mesh._add(V * fl, [f[::-1] for f in out], at, rot, noink=True, cnormals=CN * fl, **kw)
    return mesh

_DEFAULT_CREASE = 38.0
_LATHE_FRAME = ((0, 0, 1), (1, 0, 0), (0, 1, 0))


def _lathe_rings(prof, seg, arc, start):
    """Rings (one per profile point) and centres of a lathe, as the faces are drawn."""
    full = arc >= 359.999
    cols = seg if full else seg + 1
    ang = np.radians(start + arc * np.arange(cols) / seg)
    rings, cs = [], []
    for r, z in prof:
        r, z = float(r), float(z)
        rings.append(np.stack([r * np.cos(ang), r * np.sin(ang), np.full(cols, z)], axis=1))
        cs.append(np.array([0.0, 0.0, z]))
    return rings, cs
_AXES = {"y": ((0, 1, 0), (1, 0, 0), (0, 0, 1)),          # axis: (along, sideways = w, up = h)
         "x": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
         "z": ((0, 0, 1), (1, 0, 0), (0, 1, 0))}
_SEC_KEYS = ("at", "w", "h", "z", "x", "shape", "top", "bottom", "sharp")


def _body_section(sc, i):
    what = f"body: section {i}"
    if isinstance(sc, dict):
        bad = [k for k in sc if k not in _SEC_KEYS]
        if bad:
            raise ValueError(f"{what}: unknown key(s) {', '.join(map(str, bad))} - a section takes {', '.join(_SEC_KEYS)}")
        d = dict(sc)
    else:
        try:
            t = tuple(sc)
        except TypeError:
            t = (sc,)
        if not 3 <= len(t) <= 5:
            raise ValueError(f"{what} = {sc!r}: the short form is (at, w, h[, z[, shape]]) - or a dict(at=, w=, h=, z=, x=, shape=)")
        d = dict(zip(("at", "w", "h", "z", "shape"), t))
    for k in ("at", "w", "h"):
        if d.get(k) is None:
            raise ValueError(f"{what}: `{k}` is missing - every section needs at (station), w (width) and h (height)")
    try:
        out = {k: float(d.get(k, 0.0) or 0.0) for k in ("at", "w", "h", "z", "x")}
    except (TypeError, ValueError):
        raise ValueError(f"{what} = {sc!r}: at, w, h, z, x must be numbers (metres)") from None
    if out["w"] < 0 or out["h"] < 0:
        raise ValueError(f"{what}: w and h are full sizes and cannot be negative")
    shp = d.get("shape", "ellipse")
    out["pt"] = _shape.power(d.get("top", shp), what)
    out["pb"] = _shape.power(d.get("bottom", shp), what)
    out["sharp"] = bool(d.get("sharp", False))
    return out


def _is_point(sc):
    return sc["w"] < 1e-5 and sc["h"] < 1e-5


def _sharp_edges(me, crease):
    """Per-face crease: mark an edge sharp where its two faces meet at more than the smaller of their crease angles
    (what set_sharp_from_angle does with one angle for the whole mesh). Only manifold edges are marked."""
    np_, ne, nl = len(me.polygons), len(me.edges), len(me.loops)
    if not ne or not np_:
        return
    ls = np.empty(np_, dtype=np.int64); me.polygons.foreach_get("loop_start", ls)
    lt = np.empty(np_, dtype=np.int64); me.polygons.foreach_get("loop_total", lt)
    le = np.empty(nl, dtype=np.int64); me.loops.foreach_get("edge_index", le)
    fn = np.empty(np_ * 3, dtype=np.float64); me.polygons.foreach_get("normal", fn)
    fn = fn.reshape(-1, 3)
    lf = np.empty(nl, dtype=np.int64)                  # loop -> its polygon
    lf[np.arange(nl) - np.repeat(np.cumsum(lt) - lt, lt) + np.repeat(ls, lt)] = np.repeat(np.arange(np_), lt)
    order = np.argsort(le, kind="stable")
    cnt = np.bincount(le, minlength=ne)
    start = np.concatenate([[0], np.cumsum(cnt)[:-1]])
    man = np.nonzero(cnt == 2)[0]
    f1, f2 = lf[order[start[man]]], lf[order[start[man] + 1]]
    dot = (fn[f1] * fn[f2]).sum(axis=1)
    thr = np.cos(np.radians(np.minimum(crease[f1], crease[f2])))
    sharp = np.zeros(ne, dtype=bool)
    sharp[man] = dot < thr - 1e-7
    att = me.attributes.get("sharp_edge")
    if att is None:
        att = me.attributes.new("sharp_edge", "BOOLEAN", "EDGE")
    att.data.foreach_set("value", sharp)


def _volume(verts, faces):
    """Signed volume of a closed shell (only its sign is used: which way the faces are wound)."""
    v = np.asarray(verts, dtype=float)
    tri = [(f[0], f[i], f[i + 1]) for f in faces for i in range(1, len(f) - 1)]
    if tri:                                  # all at once; only a volume near zero (a flat shell) takes the exact
        T = np.asarray(tri)                  # per-face sum below, so the sign it gives never changes
        per = np.einsum("ij,ij->i", v[T[:, 0]], np.cross(v[T[:, 1]], v[T[:, 2]]))
        vol = float(per.sum())
        if abs(vol) > 1e-6 * float(np.abs(per).sum()):
            return vol / 6.0
    vol = 0.0
    for f in faces:
        a = v[f[0]]
        for i in range(1, len(f) - 1):
            vol += float(np.dot(a, np.cross(v[f[i]], v[f[i + 1]])))
    return vol / 6.0


def _closed_out(verts, faces):
    """Faces of a closed shell built with one consistent winding -> wound outward (flipped if the volume is negative)."""
    return [tuple(f[::-1]) for f in faces] if _volume(verts, faces) < 0 else [tuple(f) for f in faces]


def _skin(rings, cap0=True, cap1=True, crease=40.0, cap_crease=1.0):
    """Skin a list of rings (each an (m, 3) array, all the same m) or single points (a (3,) array: a closed tip).
    -> (verts, faces, crease per face), wound outward. Caps close open end rings (cap_crease 1: always a hard edge)."""
    verts, idx = [], []
    for r in rings:
        r = np.asarray(r, dtype=float)
        if r.ndim == 1:
            idx.append(len(verts))
            verts.append(r)
        else:
            idx.append(list(range(len(verts), len(verts) + len(r))))
            verts.extend(r)
    faces, cr = [], []
    for i in range(len(rings) - 1):
        a, b = idx[i], idx[i + 1]
        if isinstance(a, int) and isinstance(b, int):
            continue
        if isinstance(a, int):
            m = len(b)
            faces += [(a, b[(j + 1) % m], b[j]) for j in range(m)]
        elif isinstance(b, int):
            m = len(a)
            faces += [(a[j], a[(j + 1) % m], b) for j in range(m)]
        else:
            m = len(a)
            faces += [(a[j], a[(j + 1) % m], b[(j + 1) % m], b[j]) for j in range(m)]
    cr = [float(crease)] * len(faces)
    if cap0 and not isinstance(idx[0], int):
        faces.append(tuple(reversed(idx[0]))); cr.append(cap_crease)
    if cap1 and not isinstance(idx[-1], int):
        faces.append(tuple(idx[-1])); cr.append(cap_crease)
    verts = np.array(verts)
    return verts, _closed_out(verts, faces), cr


def _weld(verts, faces, eps=1e-7):
    """Merge coincident vertices; faces that lose corners shrink (a quad with two equal corners -> a triangle)."""
    key = np.round(np.asarray(verts, dtype=float) / eps).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    nv = np.asarray(verts, dtype=float)[first]
    out = []
    for f in faces:
        g = []
        for i in f:
            j = int(inv[i])
            if not g or g[-1] != j:
                g.append(j)
        if len(g) > 1 and g[0] == g[-1]:
            g.pop()
        if len(set(g)) >= 3:
            out.append(tuple(g))
        else:
            out.append(None)
    return nv, out


def _levels_solid(outer, holes, levels, name):
    """Extrusion core: a 2D outline (+ holes) placed at several levels (inset, w) - inset > 0 shrinks the solid there -
    joined by side bands and capped at the first and last level. -> (verts (u, v, w), faces, crease per face)."""
    from mathutils import Vector
    from mathutils.geometry import tessellate_polygon
    outer = _shape.oriented(_shape.dedup([tuple(map(float, p[:2])) for p in outer]), True)
    holes = [_shape.oriented(_shape.dedup([tuple(map(float, p[:2])) for p in h]), False) for h in holes]
    holes = [h for h in holes if len(h) >= 3]
    if len(outer) < 3:
        raise ValueError(f"{name}: the outline needs at least 3 distinct points, got {len(outer)}")
    loops = [outer] + holes
    limits = _shape.inset_limits(loops) if any(lv[0] > 0 for lv in levels) else None

    def rings(limits):
        verts, ring_idx = [], []
        for inset, w in levels:
            rl = []
            for li, lp in enumerate(loops):
                q = _shape.offset_left(lp, [min(inset, m) for m in limits[li]] if limits and inset > 0 else inset)
                rl.append(list(range(len(verts), len(verts) + len(q))))
                verts += [(x, y, w) for x, y in q]
            ring_idx.append(rl)
        return verts, ring_idx
    verts, ring_idx = rings(limits)
    faces, cr = [], []
    for li in range(len(levels) - 1):
        for a, b in zip(ring_idx[li], ring_idx[li + 1]):
            m = len(a)
            for i in range(m):
                j = (i + 1) % m
                faces.append((a[i], a[j], b[j], b[i])); cr.append(None)
    def tri_ring(pts2):
        """Triangulate one cap ring (outline + holes, flattened) -> [(a, b, c, ccw)], or None if it folds."""
        tris = _earclip(pts2) if len(loop_ix) == 1 else None
        if tris is None:
            tris = [tuple(t) for t in tessellate_polygon([[Vector((pts2[i][0], pts2[i][1], 0.0)) for i in lp] for lp in loop_ix])]
        tris = _no_slivers(pts2, tris)
        out, signs = [], []
        for a, b, c in tris:
            A, B, C = pts2[a], pts2[b], pts2[c]
            ar = (B[0] - A[0]) * (C[1] - A[1]) - (B[1] - A[1]) * (C[0] - A[0])
            out.append((a, b, c, ar))
        big = max((abs(t[3]) for t in out), default=0.0)
        if not out or any(abs(t[3]) <= big * 1e-9 for t in out):
            return None
        ring_area = sum(abs(_shape.area2([pts2[i] for i in lp])) * (1 if j == 0 else -1) for j, lp in enumerate(loop_ix))
        if abs(sum(abs(t[3]) for t in out) - abs(ring_area)) > abs(ring_area) * 1e-6 + 1e-12:
            return None                                    # triangles overlap or miss a part: the ring folds
        return [(a, b, c, ar > 0) for a, b, c, ar in out]
    loop_ix, k = [], 0
    for lp in loops:
        loop_ix.append(list(range(k, k + len(lp))))
        k += len(lp)
    flat0 = [p for lp in loops for p in lp]

    def folds(verts, ring_idx):
        return any(levels[li][0] != 0 and tri_ring([verts[i][:2] for lp in ring_idx[li] for i in lp]) is None
                   for li in (0, len(levels) - 1))
    if limits and folds(verts, ring_idx) and tri_ring(flat0) is not None:
        # an inset cap ring folds over itself (a tight bend inset past its radius): its cap would fall back to the
        # outline's triangles, some turned over - dark lines fanning across the flat face. Inset less there.
        lim2 = _shape.tighten_limits(loops, limits)
        for _ in range(6):
            v2, r2 = rings(lim2)
            if not folds(v2, r2):
                verts, ring_idx = v2, r2
                break
            lim2 = [[m * 0.6 for m in lm] for lm in lim2]
    base = tri_ring(flat0)
    if base is None:                                       # the outline itself: orient by the majority
        tris = tessellate_polygon([[Vector((x, y, 0.0)) for x, y in lp] for lp in loops])
        tris = _no_slivers(flat0, [tuple(t) for t in tris])
        ars = [(flat0[b][0] - flat0[a][0]) * (flat0[c][1] - flat0[a][1]) - (flat0[b][1] - flat0[a][1]) * (flat0[c][0] - flat0[a][0])
               for a, b, c in tris]
        major = sum(ars) > 0
        base = [(a, b, c, ar > 0 if abs(ar) > 1e-14 else major) for (a, b, c), ar in zip(tris, ars)]
    for li, top in ((0, False), (len(levels) - 1, True)):
        flat = [i for lp in ring_idx[li] for i in lp]
        # the cap's own ring (an inset outline) gets its own triangulation: long thin triangles of the outline
        # would fold over once the ring is inset; if the inset ring itself folds, fall back to the outline's
        own = tri_ring([verts[i][:2] for i in flat]) if levels[li][0] != 0 else None
        for a, b, c, ccw in (own or base):
            f = (flat[a], flat[b], flat[c]) if ccw == top else (flat[a], flat[c], flat[b])
            faces.append(f); cr.append(1.0)
    verts = np.array(verts, dtype=float)
    # the bands wind consistently with the caps only if the first level is the lowest
    if levels[0][1] > levels[-1][1]:
        faces = [f[::-1] for f in faces]
    return verts, _closed_out(verts, faces), cr


def _earclip(pts):
    """Ear-clipping triangulation of one simple 2D polygon (indices into pts, any winding); collinear points are
    fine (left for _no_slivers). None if the polygon is not simple enough to clip."""
    n = len(pts)
    idx = list(range(n))
    if _shape.area2(pts) < 0:
        idx.reverse()

    def cross(o, a, b):
        return (pts[a][0] - pts[o][0]) * (pts[b][1] - pts[o][1]) - (pts[a][1] - pts[o][1]) * (pts[b][0] - pts[o][0])
    span = max(max(p[0] for p in pts) - min(p[0] for p in pts), max(p[1] for p in pts) - min(p[1] for p in pts)) or 1.0
    eps = span * span * 1e-12
    tris = []
    guard = 0
    while len(idx) > 3 and guard < 4 * n * n:
        guard += 1
        m = len(idx)
        clipped = False
        for k in range(m):
            a, b, c = idx[k - 1], idx[k], idx[(k + 1) % m]
            if cross(a, b, c) <= eps:
                continue
            ok = True
            for q in idx:
                if q in (a, b, c):
                    continue
                if cross(a, b, q) >= -eps and cross(b, c, q) >= -eps and cross(c, a, q) >= -eps:
                    ok = False
                    break
            if ok:
                tris.append((a, b, c))
                idx.pop(k)
                clipped = True
                break
        if not clipped:
            return None
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


def _no_slivers(pts, tris):
    """Remove zero-area triangles from a 2D triangulation (scanfill makes them where outline points are collinear;
    their bogus normals ink and shade as stray lines) by flipping the long edge with the neighbour across it."""
    def ar(t):
        a, b, c = pts[t[0]], pts[t[1]], pts[t[2]]
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    big = max((abs(ar(t)) for t in tris), default=0.0)
    eps = big * 1e-7 + 1e-14
    tris = list(tris)
    for _ in range(4 * len(tris)):
        k = next((i for i, t in enumerate(tris) if abs(ar(t)) <= eps), None)
        if k is None:
            break
        t = tris[k]
        # the middle vertex M lies between the other two (P, Q): the long edge is P-Q
        best = None
        for j in range(3):
            m, p, q = t[j], t[(j + 1) % 3], t[(j + 2) % 3]
            d = (pts[p][0] - pts[m][0]) * (pts[q][0] - pts[m][0]) + (pts[p][1] - pts[m][1]) * (pts[q][1] - pts[m][1])
            if best is None or d < best[0]:
                best = (d, m, p, q)
        _, m, p, q = best
        nb = next((i for i, u in enumerate(tris) if i != k and p in u and q in u), None)
        if nb is None:
            tris.pop(k)                                    # a lone sliver on the boundary: nothing to flip with
            continue
        x = next(v for v in tris[nb] if v not in (p, q))
        new = [(q, m, x), (m, p, x)]
        for i in sorted((k, nb), reverse=True):
            tris.pop(i)
        tris += new
    return tris


def _round_levels(lo, hi, b, segs, near_cap=True):
    """(inset, w) levels for a solid from w = lo to hi whose two rims are rounded (segs > 1) or chamfered (segs = 1)
    with size b; near_cap adds a thin last band so smooth shading does not tilt at the flat caps."""
    b = min(b, (hi - lo) * 0.49)
    if b <= 0:
        return [(0.0, lo), (0.0, hi)]
    ths = [math.pi / 2 * k / segs for k in range(segs + 1)]
    if segs > 1 and near_cap:
        ths = ths[:-1] + [math.pi / 2 * 0.94, math.pi / 2]
    bottom = [(b * (1 - math.cos(t)), lo + b - b * math.sin(t)) for t in reversed(ths)]
    top = [(b * (1 - math.cos(t)), hi - b + b * math.sin(t)) for t in ths]
    return bottom + top


def _build_key(verts, faces, fsmooth, ink, ink_angle, outward, noink=None, thin=None):
    import hashlib
    h = hashlib.sha1()
    h.update(np.ascontiguousarray(verts, dtype=np.float64).tobytes())
    h.update(np.fromiter((len(f) for f in faces), dtype=np.int32, count=len(faces)).tobytes())
    h.update(np.fromiter((i for f in faces for i in f), dtype=np.int64).tobytes())
    h.update(np.asarray(fsmooth, dtype=np.bool_).tobytes())
    h.update(repr((bool(ink), float(ink_angle), bool(outward), 2)).encode())
    if noink is not None:                                # (only meshes with decals: old keys stay the same)
        h.update(np.asarray(noink, dtype=np.bool_).tobytes())
    if thin is not None:                                 # (only meshes with thin bars / the studio view: same)
        h.update(b"thin1" + np.asarray(thin, dtype=np.float64).tobytes())
    return h.hexdigest()[:24]


def _disk_cache(name, value=None):
    """A small pickled value kept between processes and runs (the temp folder's umbra_cache): name -> value, or None
    when it is not there; with value: store it."""
    import os, pickle, tempfile
    path = os.path.join(tempfile.gettempdir(), "umbra_cache", name + ".pkl")
    try:
        if value is None:
            if not os.path.exists(path):
                return None
            with open(path, "rb") as fh:
                return pickle.load(fh)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".%d.tmp" % os.getpid()
        with open(tmp, "wb") as fh:
            pickle.dump(value, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, path)
    except Exception:
        pass
    return None


def _build_cache(key, value=None):
    import os, pickle, tempfile
    path = os.path.join(tempfile.gettempdir(), "umbra_cache", "mesh_" + key + ".pkl")
    try:
        if value is None:
            if not os.path.exists(path):
                return None
            with open(path, "rb") as fh:
                got = pickle.load(fh)
            verts, sizes, flat, ink_d, n_tube = got[:5]
            flat = flat.tolist()
            faces, k = [], 0
            for n in sizes.tolist():
                faces.append(tuple(flat[k:k + n]))
                k += n
            return verts, faces, ink_d, n_tube, (got[5] if len(got) > 5 else None)
        verts, faces, ink_d, n_tube = value[:4]
        extra = (value[4],) if len(value) > 4 and value[4] is not None else ()
        if len(verts) > 3_000_000:
            return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".%d.tmp" % os.getpid()
        with open(tmp, "wb") as fh:
            pickle.dump((verts, np.fromiter((len(f) for f in faces), dtype=np.int32, count=len(faces)),
                         np.fromiter((i for f in faces for i in f), dtype=np.int64), ink_d, n_tube) + extra, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, path)
    except Exception:
        pass
    return None


def _outward(verts, faces):
    """Re-wind faces so every closed shell points outward (needed by the inverted-hull outline)."""
    import bmesh
    bm = bmesh.new()
    vs = [bm.verts.new(v) for v in verts]
    bm.verts.index_update()
    fs = []
    for f in faces:
        try:
            fs.append(bm.faces.new([vs[i] for i in f]))
        except ValueError:
            fs.append(None)
    live = [f for f in fs if f is not None]
    closed = set()                                   # faces that belong to a watertight shell
    seen = set()
    for f0 in live:
        if f0 in seen:
            continue
        stack, island, ok = [f0], [], True
        seen.add(f0)
        while stack:
            f = stack.pop()
            island.append(f)
            for e in f.edges:
                lf = e.link_faces
                if len(lf) != 2:
                    ok = False
                for g in lf:
                    if g not in seen:
                        seen.add(g)
                        stack.append(g)
        if ok:
            closed.update(island)
    if closed:
        bmesh.ops.recalc_face_normals(bm, faces=list(closed))
    out = [tuple(v.index for v in f.verts) if f is not None else tuple(o) for f, o in zip(fs, faces)]
    bm.free()
    return out


def ensure_attrs(me, fpaint=None, femit=None):
    """Every umbra mesh carries face attributes `paint` (rgba, a=0 -> use object colour) and `emit`.
    A missing attribute reads as opaque black in EEVEE, so they must always exist."""
    n = len(me.polygons)
    if "paint" not in me.attributes:
        att = me.color_attributes.new("paint", "FLOAT_COLOR", "FACE")
        if fpaint is not None and n:
            att.data.foreach_set("color", np.array(fpaint, dtype=np.float32).ravel())
        elif n:
            att.data.foreach_set("color", np.zeros(n * 4, dtype=np.float32))
    if "emit" not in me.attributes:
        att = me.attributes.new("emit", "FLOAT", "FACE")
        if femit is not None and n:
            att.data.foreach_set("value", np.array(femit, dtype=np.float32))
    return me


def _thin_auto(verts, faces, thin, noink=None):
    """Per face: its tag (thin > 0), else the slenderness of the part (connected piece) it belongs to - a closed
    piece: 2 x volume / area (a rod of radius r -> r, a plate t thick -> t, a cube of side a -> a / 3); an open sheet
    -> half its middle extent (a strip -> its half width; a wide sheet -> large)."""
    key = np.round(verts / 1e-4).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    par = list(range(int(inv.max()) + 1 if len(inv) else 0))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    for f in faces:
        r0 = find(int(inv[f[0]]))
        for i in f[1:]:
            r1 = find(int(inv[i]))
            if r1 != r0:
                par[r1] = r0
    isl = {}
    for fi, f in enumerate(faces):
        if noink is not None and noink[fi]:
            continue
        isl.setdefault(find(int(inv[f[0]])), []).append(fi)
    out = list(thin)
    for fl in isl.values():
        ecount = {}
        vol = area = 0.0
        for fi in fl:
            f = faces[fi]
            for i in range(len(f)):
                a, b = int(inv[f[i]]), int(inv[f[(i + 1) % len(f)]])
                e = (min(a, b), max(a, b))
                ecount[e] = ecount.get(e, 0) + 1
            p = verts[list(f)]
            for k in range(1, len(f) - 1):
                c = np.cross(p[k] - p[0], p[k + 1] - p[0])
                area += 0.5 * float(np.linalg.norm(c))
                vol += float(np.dot(p[0], np.cross(p[k], p[k + 1]))) / 6.0
        if area <= 1e-12:
            continue
        if all(c == 2 for c in ecount.values()):
            r = 2.0 * abs(vol) / area
        else:
            P = verts[sorted({i for fi in fl for i in faces[fi]})]
            P = P - P.mean(axis=0)
            ext = np.sort(np.ptp(P @ np.linalg.svd(P, full_matrices=False)[2].T, axis=0))[::-1] if len(P) > 2 else [0, 0]
            r = 0.5 * float(ext[1]) if len(ext) > 1 else 0.0
        if r > 0:
            for fi in fl:
                if out[fi] <= 0:
                    out[fi] = r
    return out


def _add_ink(verts, faces, angle_deg, smooth=None, noink=None, thin=None):
    """Outline geometry with ZERO thickness; the ink shader pushes it out by a constant number of pixels.
    - tubes along crease / boundary edges (attribute ink_d = ring direction)
    - an inverted hull for silhouettes (ink_d = smooth normal, faces flipped, back-face culled)
    Faces flagged in `noink` (decals) take no part: no lines along their edges, no hull.
    thin (per face, metres, 0 = none): the radius of the slender part a face belongs to; the ink shaders keep a line
    no wider than a fraction of it (attribute ink_r per vertex: the edge's / vertex's smallest tagged radius).
    Returns (verts, faces, ink_d, n_tube_faces, ink_r or None)."""
    key = np.round(verts / 1e-4).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    vn = np.zeros((int(inv.max()) + 1, 3))
    normals = []
    for f in faces:
        p = verts[list(f)]
        nrm = np.zeros(3)
        for i in range(len(p)):                  # Newell (area weighted)
            nrm += np.cross(p[i], p[(i + 1) % len(p)])
        for vi in f:
            vn[inv[vi]] += nrm
        normals.append(norm(nrm))
    ln = np.linalg.norm(vn, axis=1, keepdims=True)
    vn = vn / np.where(ln > 1e-12, ln, 1.0)
    edges = {}
    for fi, f in enumerate(faces):
        if noink is not None and noink[fi]:
            continue
        for i in range(len(f)):
            a, b = inv[f[i]], inv[f[(i + 1) % len(f)]]
            if a != b:
                edges.setdefault((min(a, b), max(a, b)), []).append((fi, f[i], f[(i + 1) % len(f)]))
    cosang = math.cos(math.radians(angle_deg))
    cos_soft = math.cos(math.radians(62.0))        # smooth-shaded surfaces only crease on real corners
    nv, nd, nf = [verts], [np.zeros_like(verts)], list(faces)
    nr = [np.zeros(len(verts))]
    base = len(verts)
    for lst in edges.values():
        if len(lst) > 2:
            continue
        if len(lst) == 2:
            thr = cos_soft if smooth is not None and smooth[lst[0][0]] and smooth[lst[1][0]] else cosang
            if float(np.dot(normals[lst[0][0]], normals[lst[1][0]])) > thr:
                continue
        p, q = verts[lst[0][1]], verts[lst[0][2]]
        d = q - p
        ll = np.linalg.norm(d)
        if ll < 1e-6:
            continue
        d = d / ll
        ref = np.array([0, 0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0, 0])
        u = norm(np.cross(d, ref)); w = np.cross(d, u)
        ring = np.array([u + w, -u + w, -u - w, u - w]) * 0.7071
        nv.append(np.array([p] * 4 + [q] * 4))
        nd.append(np.concatenate([ring - d * 0.5, ring + d * 0.5]))
        if thin is not None:
            rs = [thin[e[0]] for e in lst if thin[e[0]] > 0]
            nr.append(np.full(8, min(rs) if len(rs) == len(lst) else 0.0))
        for i in range(4):
            j = (i + 1) % 4
            nf.append((base + i, base + j, base + 4 + j, base + 4 + i))
        nf.append((base + 3, base + 2, base + 1, base)); nf.append((base + 4, base + 5, base + 6, base + 7))
        base += 8
    n_tube = len(nf) - len(faces)
    nv.append(verts.copy())                        # inverted hull
    nd.append(vn[inv])
    ink_r = None
    if thin is not None:
        vr = np.full(len(verts), np.inf)            # a vertex of any untagged face: 0 (no limit)
        for fi, f in enumerate(faces):
            if noink is not None and noink[fi]:
                continue
            for i in f:
                vr[i] = min(vr[i], thin[fi]) if thin[fi] > 0 else 0.0
        nr.append(np.where(np.isfinite(vr), vr, 0.0))
        ink_r = np.concatenate(nr)
    for fi, f in enumerate(faces):
        if noink is not None and noink[fi]:
            continue
        nf.append(tuple(base + i for i in reversed(f)))
    return np.concatenate(nv), nf, np.concatenate(nd), n_tube, ink_r


# ---------------------------------------------------------------------- shorthands
def box(size=(1, 1, 1), **kw): return Mesh().box(size, **kw)
def cyl(r=0.5, h=1.0, **kw): return Mesh().cyl(r, h, **kw)
def cone(r=0.5, h=1.0, **kw): return Mesh().cone(r, h, **kw)
def sphere(r=0.5, **kw): return Mesh().sphere(r, **kw)
def rock(r=0.5, **kw): return Mesh().rock(r, **kw)
def plane(size=(1, 1), **kw): return Mesh().plane(size, **kw)
def extrude(pts, h=1.0, **kw): return Mesh().extrude(pts, h, **kw)
def lathe(profile, **kw): return Mesh().lathe(profile, **kw)
def tube(path, r=0.02, **kw): return Mesh().tube(path, r, **kw)
def terrain(size=(40, 40), **kw): return Mesh().terrain(size, **kw)
def poly(verts, faces, **kw): return Mesh().poly(verts, faces, **kw)
def torus(r=0.5, minor=0.05, **kw): return Mesh().torus(r, minor, **kw)
def arc(r=1.0, angle=90.0, **kw): return Mesh().arc(r, angle, **kw)
def prism(pts, length=1.0, **kw): return Mesh().prism(pts, length, **kw)
def wedge(size=(1, 1, 1), **kw): return Mesh().wedge(size, **kw)
def frame(size=(1.0, 1.0), bar=0.06, **kw): return Mesh().frame(size, bar, **kw)
def truss(a=(0, 0, 0), b=(0, 0, 3), width=0.5, **kw): return Mesh().truss(a, b, width, **kw)
def wheel(r=0.3, width=0.2, **kw): return Mesh().wheel(r, width, **kw)
def pipe(points, r=0.05, **kw): return Mesh().pipe(points, r, **kw)
