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


class Mesh:
    def __init__(self):
        self.v = []       # list of (n,3) arrays
        self.f = []       # list of index tuples (global)
        self.fpaint = []  # per face rgba (alpha 0 = no paint)
        self.femit = []   # per face float
        self.fsmooth = []
        self.nv = 0

    # ------------------------------------------------------------------ core
    def _add(self, verts, faces, at=(0, 0, 0), rot=(0, 0, 0), scale=1.0, paint=None, emit=0.0, smooth=True):
        verts = np.asarray(verts, dtype=float)
        if not (isinstance(scale, (int, float)) and scale == 1.0):
            verts = verts * np.asarray(scale if not isinstance(scale, (int, float)) else (scale,) * 3, float)
        m = trs(at, rot)
        verts = apply(m, verts)
        base = self.nv
        self.v.append(verts)
        self.nv += len(verts)
        p = lin(paint) if paint is not None else (0.0, 0.0, 0.0, 0.0)
        for f in faces:
            self.f.append(tuple(base + i for i in f))
            self.fpaint.append(p)
            self.femit.append(float(emit))
            self.fsmooth.append(smooth)
        return self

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
        """UV sphere centred on `at`; scale=(x, y, z) squashes it into an ellipsoid."""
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

    def extrude(self, pts, h=1.0, at=(0, 0, 0), rot=(0, 0, 0), holes=(), taper=1.0, **kw):
        """Extrude a 2D polygon [(x, y), ...] (any winding, concave ok) up +Z by h from `at`."""
        from mathutils import Vector
        from mathutils.geometry import tessellate_polygon
        loops = [list(pts)] + [list(hh) for hh in holes]
        flat = [p for lp in loops for p in lp]
        n = len(flat)
        tris = tessellate_polygon([[Vector((p[0], p[1], 0)) for p in lp] for lp in loops])
        verts = [(p[0], p[1], 0.0) for p in flat] + [(p[0] * taper, p[1] * taper, h) for p in flat]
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

    def lathe(self, profile, at=(0, 0, 0), rot=(0, 0, 0), seg=24, **kw):
        """Revolve [(radius, z), ...] around Z. Bottle, vase, tower, rocket body, dome..."""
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
        """Round tube along 3D points (pipes, cables, rails, limbs)."""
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

    def wheel(self, r=0.3, width=0.2, hub=0.45, axis="x", at=(0, 0, 0), rot=(0, 0, 0), seg=24, bolts=5, spokes=0,
              hub_paint=None, **kw):
        """Tyre + hub CENTRED on `at` (the middle of the axle), axle along `axis`: "x" (default) for a wheel that rolls
        along +Y - the way every vehicle faces. hub = hub radius as a fraction of r (0 = none); bolts = studs on both
        hub faces (they show the wheel turning); spokes = bars from hub to rim instead of a solid web (cart, bicycle);
        hub_paint colours the web, hub, bolts and spokes (the tyre keeps the node colour / paint=). To make it turn: give each wheel its own node, at the axle, parented
        to the vehicle - s.add(Mesh().wheel(.3, .2), at=(x, y, .3), parent=cart).roll(.3) - and it rolls by itself."""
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
        p = lin(kw["paint"]) if kw.get("paint") is not None else None
        e = float(kw["emit"]) if "emit" in kw else None
        for f, fp, fe, fs in zip(sub.f, sub.fpaint, sub.femit, sub.fsmooth):
            self.f.append(tuple(base + j for j in f))
            self.fpaint.append(fp if p is None or fp[3] > 0 else p)
            self.femit.append(fe if e is None else e)
            self.fsmooth.append(fs)
        return self

    # ------------------------------------------------------------------ output
    def build(self, name="mesh", ink=False, ink_angle=28.0, ink_color="#f2f2f2", uv=None, recalc=False, outward=True):
        """-> bpy mesh. ink=True adds outline geometry (material slots: 0 fill, 1 ink, 2 ink hull)."""
        import bpy
        verts = np.concatenate(self.v) if self.v else np.zeros((0, 3))
        faces = list(self.f)
        fpaint, femit, fsmooth = list(self.fpaint), list(self.femit), list(self.fsmooth)
        # safeguard: drop degenerate faces, then make every closed shell point outward (consistent normals
        # for shading, back-face tests and the outline hull) - open sheets keep the winding they were built with
        keep = [i for i, f in enumerate(faces) if len(set(f)) >= 3]
        if len(keep) != len(faces):
            faces = [faces[i] for i in keep]
            fpaint, femit, fsmooth = [fpaint[i] for i in keep], [femit[i] for i in keep], [fsmooth[i] for i in keep]
        n_fill = len(faces)
        ink_d = None
        n_tube = 0
        # the two slow steps (per-face Python) are remembered on disk, keyed by the geometry itself: every render
        # process builds the same meshes, run after run
        slow = n_fill and ((outward and n_fill > 1500) or ink)
        key = _build_key(verts, faces, fsmooth, ink, ink_angle, outward) if slow else None
        hit = _build_cache(key) if key else None
        if hit is not None:
            verts, faces, ink_d, n_tube = hit
        else:
            if n_fill and outward:
                faces = _outward(verts, faces)
            if ink and n_fill:
                verts, faces, ink_d, n_tube = _add_ink(verts, faces, ink_angle, fsmooth)
            if key:
                _build_cache(key, (verts, faces, ink_d, n_tube))
        if ink and n_fill:
            extra = len(faces) - n_fill
            fpaint += [lin(ink_color)] * extra; femit += [0.0] * extra; fsmooth += [True] * extra
        me = bpy.data.meshes.new(name)
        me.from_pydata(verts.tolist(), [], faces)
        me.polygons.foreach_set("use_smooth", fsmooth)
        if any(fsmooth):
            try:
                me.set_sharp_from_angle(angle=math.radians(38))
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
        if uv is not None:                      # per-vertex (u, v), used by stroke materials
            layer = me.uv_layers.new(name="UVMap")
            li = np.empty(len(me.loops), dtype=np.int32)
            me.loops.foreach_get("vertex_index", li)
            layer.data.foreach_set("uv", np.asarray(uv, dtype=np.float32)[li].ravel())
        me.update()
        return me


def _build_key(verts, faces, fsmooth, ink, ink_angle, outward):
    import hashlib
    h = hashlib.sha1()
    h.update(np.ascontiguousarray(verts, dtype=np.float64).tobytes())
    h.update(np.fromiter((len(f) for f in faces), dtype=np.int32, count=len(faces)).tobytes())
    h.update(np.fromiter((i for f in faces for i in f), dtype=np.int64).tobytes())
    h.update(np.asarray(fsmooth, dtype=np.bool_).tobytes())
    h.update(repr((bool(ink), float(ink_angle), bool(outward), 2)).encode())
    return h.hexdigest()[:24]


def _build_cache(key, value=None):
    import os, pickle, tempfile
    path = os.path.join(tempfile.gettempdir(), "umbra_cache", "mesh_" + key + ".pkl")
    try:
        if value is None:
            if not os.path.exists(path):
                return None
            with open(path, "rb") as fh:
                verts, sizes, flat, ink_d, n_tube = pickle.load(fh)
            flat = flat.tolist()
            faces, k = [], 0
            for n in sizes.tolist():
                faces.append(tuple(flat[k:k + n]))
                k += n
            return verts, faces, ink_d, n_tube
        verts, faces, ink_d, n_tube = value
        if len(verts) > 3_000_000:
            return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".%d.tmp" % os.getpid()
        with open(tmp, "wb") as fh:
            pickle.dump((verts, np.fromiter((len(f) for f in faces), dtype=np.int32, count=len(faces)),
                         np.fromiter((i for f in faces for i in f), dtype=np.int64), ink_d, n_tube), fh, protocol=pickle.HIGHEST_PROTOCOL)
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


def _add_ink(verts, faces, angle_deg, smooth=None):
    """Outline geometry with ZERO thickness; the ink shader pushes it out by a constant number of pixels.
    - tubes along crease / boundary edges (attribute ink_d = ring direction)
    - an inverted hull for silhouettes (ink_d = smooth normal, faces flipped, back-face culled)
    Returns (verts, faces, ink_d, n_tube_faces)."""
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
        for i in range(len(f)):
            a, b = inv[f[i]], inv[f[(i + 1) % len(f)]]
            if a != b:
                edges.setdefault((min(a, b), max(a, b)), []).append((fi, f[i], f[(i + 1) % len(f)]))
    cosang = math.cos(math.radians(angle_deg))
    cos_soft = math.cos(math.radians(62.0))        # smooth-shaded surfaces only crease on real corners
    nv, nd, nf = [verts], [np.zeros_like(verts)], list(faces)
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
        for i in range(4):
            j = (i + 1) % 4
            nf.append((base + i, base + j, base + 4 + j, base + 4 + i))
        nf.append((base + 3, base + 2, base + 1, base)); nf.append((base + 4, base + 5, base + 6, base + 7))
        base += 8
    n_tube = len(nf) - len(faces)
    nv.append(verts.copy())                        # inverted hull
    nd.append(vn[inv])
    for f in faces:
        nf.append(tuple(base + i for i in reversed(f)))
    return np.concatenate(nv), nf, np.concatenate(nd), n_tube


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
