"""`python -m umbra view` checks: the sheet, a close-up, one tile, the dimension check, node.expect in lint, and
--against on reference pictures this script makes itself (no downloaded files).

    python tests/viewcheck.py            # ~2 min; prints PASS / FAIL lines, exit code 1 on a failure
    python tests/viewcheck.py --trace    # only the `trace` checks (~20 s)

`trace` is checked first: a known polygon rasterised and traced back (corners, metres, --flip / --origin), a line
drawing with a gap, a label and a ground line (filled, gap closed, label dropped, --holes finds its window), a
--profile table of a stepped block, and the command line once on a PNG written here.

The references are the kit sedan's own side silhouette, written three ways (dark on light with noise as a drawing /
photo would be, a transparent PNG, a light-on-dark JPEG). The sedan against them must overlap ~95 %+, the van
(another body on the same wheels) clearly less, with "where" lines that point at its roof. Run inside Blender
(blender -b --python tests/viewcheck.py -- OUTDIR) it only writes the references."""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def make_refs(outdir):
    """Inside Blender: render the sedan's side silhouette through the view staging and write the references."""
    import numpy as np
    from umbra import cli, render, view
    os.makedirs(outdir, exist_ok=True)
    scene = os.path.join(outdir, "ref_scene.py")
    opts = dict(tiles=["side"], studio=True, colors=False, zoom=None, against="side", expect=[])
    with open(scene, "w", encoding="utf-8") as fh:
        fh.write(cli._VIEW_SCENE.format(root=ROOT, extra={}, body="    return s.car()", look="studio", title="ref", figure=False,
                                        duration=3, ground=False, size=(1920, 1080), against=True, opts=opts))
    cls = render.load_scene_class(scene, "View")
    s, imgs = view._shots(cls, dict(engine="live", scale=1.0), [0.5, 1.5, 2.5])
    m = np.pad(np.abs(imgs[1] - imgs[0]).sum(axis=2) < 1.2, 120)        # (the thing fills the frame: room around it)
    shade = np.pad(imgs[2].mean(axis=2), 120)
    ys, xs = np.nonzero(m)
    y0, y1, x0, x1 = ys.min() - 60, ys.max() + 61, xs.min() - 80, xs.max() + 81
    m = m[y0:y1, x0:x1]
    shade = shade[y0:y1, x0:x1]
    h, w = m.shape
    rng = np.random.default_rng(3)

    def save(rgba, path):
        img = __import__("bpy").data.images.new("ref", w, h, alpha=True)
        img.pixels.foreach_set(np.ascontiguousarray(rgba[::-1], dtype=np.float32).ravel())
        img.filepath_raw = path
        img.file_format = "JPEG" if path.endswith(".jpg") else "PNG"
        if img.file_format == "PNG":
            img.alpha_mode = "STRAIGHT"
        img.save()
    a = np.ones((h, w, 4), np.float32)                                   # 1. dark subject on off-white, noisy
    a[..., :3] = 0.94 + rng.normal(0, 0.02, (h, w, 1))
    a[m, :3] = (0.12 + 0.25 * shade[m])[:, None]
    save(np.clip(a, 0, 1), os.path.join(outdir, "ref_light.png"))
    b = np.zeros((h, w, 4), np.float32)                                  # 2. transparent PNG
    b[m] = (0.6, 0.6, 0.6, 1.0)
    save(b, os.path.join(outdir, "ref_alpha.png"))
    c = np.ones((h, w, 4), np.float32)                                   # 3. light on dark, JPEG
    c[..., :3] = 0.08
    c[m, :3] = (0.4 + 0.5 * shade[m])[:, None]
    save(c, os.path.join(outdir, "ref_dark.jpg"))
    print("REFS_OK", w, h)


def geom_checks():
    """Inside Blender: the shaped operators and skin decals, measured (prints GEOM PASS / GEOM FAIL lines)."""
    import numpy as np
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from umbra.geom import Mesh
    import shapes

    def say(name, ok, detail=""):
        print(("GEOM PASS " if ok else "GEOM FAIL ") + name + ("" if ok else " :: " + str(detail)))

    def area(m, k0):
        V = np.concatenate(m.v)
        return sum(np.linalg.norm(np.cross(V[list(f)], np.roll(V[list(f)], -1, axis=0)).sum(axis=0)) / 2 for f in m.f[k0:])

    # band by angle: no bounds = all the way round; a label over 300 degrees covers 300 degrees, not the other 60
    b = Mesh().body([(-1, 2, 2), (1, 2, 2)], seg=32)
    k = len(b.f)
    b.skin().band(-0.5, 0.5, by="angle", paint="#f00")
    a = area(b, k)
    say("band(by='angle') with no bounds wraps the whole way round", 0.97 * np.pi * 2 < a < 1.15 * np.pi * 2, a)
    lt = Mesh().lathe([(0.3, 0), (0.3, 1)], seg=32)
    k = len(lt.f)
    lt.skin().band(0.2, 0.8, -60, 240, by="angle", paint="#f00")
    a = area(lt, k) / (2 * np.pi * 0.3 * 0.6)
    say("band(-60, 240, by='angle') on a lathe covers 300 of 360 degrees", 0.8 < a < 0.97, a)   # (+ fold overlaps)
    # angle bands on a floor-clipped body: every station painted, both sides alike
    g = Mesh().body([dict(at=-1.2, w=1.54, h=1.10, z=0.90, top=2.6, bottom="box"),
                     dict(at=0.35, w=1.56, h=0.76, z=0.88, top=2.6, bottom="box")], floor=0.9, rings=12, seg=32)
    k = len(g.f)
    g.skin().band(-1.1, 0.3, 20, 160, by="angle", paint="#00f")
    V = np.concatenate(g.v)
    P = np.array([V[list(f)].mean(axis=0) for f in g.f[k:]])
    cover = [bool(((P[:, 1] > y - 0.1) & (P[:, 1] < y + 0.1) & (P[:, 0] > 0.3)).any() and
                  ((P[:, 1] > y - 0.1) & (P[:, 1] < y + 0.1) & (P[:, 0] < -0.3)).any()) for y in np.linspace(-1.0, 0.2, 7)]
    say("angle band on a floor= body: every station, both flanks", all(cover) and P[:, 2].min() > 0.9, cover)
    # panel with 3 corners: a closed, outward, non-degenerate sheet
    pm = Mesh().panel([(0, 0, 1.2), (0, -3.2, 1.2), (0, 0, 9)], billow=0.12)
    V = np.concatenate(pm.v)
    from collections import Counter
    E = Counter((f[i], f[(i + 1) % len(f)]) for f in pm.f for i in range(len(f)))
    areas = [np.linalg.norm(np.cross(V[list(f)], np.roll(V[list(f)], -1, axis=0)).sum(axis=0)) / 2 for f in pm.f]
    vol = sum(float(np.dot(V[f[0]], np.cross(V[f[i]], V[f[i + 1]]))) for f in pm.f for i in range(1, len(f) - 1)) / 6
    say("panel(3 corners): closed, wound outward, no sliver faces", all(c == 1 for c in E.values())
        and all((b_, a_) in E for a_, b_ in E) and min(areas) > 1e-4 and vol > 0, (min(areas), vol))
    # wheel seg is the caller's (from 12 up); the default look is unchanged
    tri = lambda m: sum(len(f) - 2 for f in m.f)                                         # noqa: E731
    w12, wd, w4 = (tri(Mesh().wheel(0.3, 0.2, kind="car", **kw)) for kw in (dict(seg=12), {}, dict(seg=4)))
    say("wheel(kind='car', seg=12) is light; the default keeps 28 sides", w12 < 700 and wd > 1200 and w4 == w12, (w12, wd, w4))
    # skin decals face outward everywhere (nose and tail domes included): a point 1 cm out along a decal face's normal
    # is outside the skin (even number of crossings of the skin's triangles along a ray)
    m = shapes.skins_mesh()
    nk = [i for i, f in enumerate(m.fnoink) if f]
    V = np.concatenate(m.v)
    skin_t = np.array([(f[0], f[i], f[i + 1]) for j, f in enumerate(m.f) if not m.fnoink[j] for i in range(1, len(f) - 1)])
    A, B_, C = V[skin_t[:, 0]], V[skin_t[:, 1]], V[skin_t[:, 2]]
    e1, e2 = B_ - A, C - A
    d = np.array([0.31, 0.47, 0.83]); d /= np.linalg.norm(d)
    pv = np.cross(d, e2); det = np.einsum("ij,ij->i", e1, pv)
    inside = 0
    for fi in nk[::7]:
        q = V[list(m.f[fi])]
        n = np.cross(q, np.roll(q, -1, axis=0)).sum(axis=0)
        if np.linalg.norm(n) < 1e-12:
            continue
        o = q.mean(axis=0) + n / np.linalg.norm(n) * 0.01
        tv = o - A
        with np.errstate(divide="ignore", invalid="ignore"):
            u = np.einsum("ij,ij->i", tv, pv) / det
            qv = np.cross(tv, e1)
            v = (qv @ d) / det
            t = np.einsum("ij,ij->i", e2, qv) / det
        inside += int(((u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-9) & (np.abs(det) > 1e-15)).sum() % 2)
    say("skin decals face outward (fuselage, drooped nose, 0.3 m body, hull, lathe, wing)", inside == 0,
        f"{inside} of {len(nk[::7])} sampled decal faces point into the skin")
    # side=0: the two halves overlap on the centre line (no hairline of skin between them)
    c = Mesh().body([(-1, 2, 2), (1, 2, 2)], seg=32)
    sk = c.skin()
    loop = [(-0.5, 0.5), (0.5, 0.5), (0.5, 5), (-0.5, 5)]
    t1 = [t for _, t in sk._loops_st(loop, "height", 1, both=True)]
    t2 = [t for _, t in sk._loops_st(loop, "height", -1, both=True)]
    top = 8.0                                                    # the top column of a 32-sided section
    r1 = (min(t1), max(t1)); r2 = (min(t2), max(t2))
    say("side=0 halves reach past the centre line into each other", r1[0] < top - 0.03 < top + 0.03 < r2[1] or
        r2[0] < top - 0.03 < top + 0.03 < r1[1], (r1, r2))


def _raster(poly, W, H):
    """A polygon (pixel coordinates, y down) -> H x W bool mask (pixel centres inside, even-odd)."""
    import numpy as np
    ys, xs = np.mgrid[0:H, 0:W] + 0.5
    m = np.zeros((H, W), bool)
    P = np.asarray(poly, float)
    for i in range(len(P)):
        (x0, y0), (x1, y1) = P[i], P[(i + 1) % len(P)]
        m ^= ((y0 > ys) != (y1 > ys)) & (xs < (x1 - x0) * (ys - y0) / (y1 - y0 + 1e-12) + x0)
    return m


def _png(path, rgb):
    """Write an H x W x 3 uint8 picture as a PNG with the standard library (no Blender, no PIL)."""
    import struct
    import zlib
    h, w = rgb.shape[:2]
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


# a side profile with sharp corners and slopes (pixels, y down): 870 x 320 px
TRACE_POLY = [(100, 500), (900, 500), (950, 380), (700, 300), (600, 180), (300, 180), (200, 300), (80, 360)]


def trace_checks(check, out):
    """`trace`: the core on synthetic pictures (plain numpy), then the command line once on a written PNG."""
    import numpy as np
    from umbra import trace as T
    W, H = 1100, 650
    m = _raster(TRACE_POLY, W, H)
    rgba = np.ones((H, W, 4), np.float32)
    rgba[m, :3] = 0.15
    r = T.trace_picture(rgba, dict(points=12, scale=("length", 8.7)))
    px = np.array(r["outline"]["px"])
    near = [float(np.hypot(*(px - v).T).min()) for v in np.array(TRACE_POLY, float)]
    check("trace: a rasterised polygon comes back (every corner within 2 px, <= 12 points)",
          max(near) < 2.0 and len(px) <= 12, f"corner distances {np.round(near, 2)}, {len(px)} points")
    pm = np.array(r["outline"]["m"])
    area = 0.5 * abs(np.sum(pm[:, 0] * np.roll(pm[:, 1], -1) - np.roll(pm[:, 0], -1) * pm[:, 1]))
    want = m.sum() * (8.7 / 870) ** 2
    check("trace: metres (--length 8.7 over 870 px): box, origin bottom-centre, area within 1 %",
          abs(pm[:, 0].min() + 4.35) < 0.02 and abs(pm[:, 0].max() - 4.35) < 0.02 and abs(pm[:, 1].min()) < 0.02
          and abs(pm[:, 1].max() - 3.2) < 0.02 and abs(area / want - 1) < 0.01, f"{pm.min(0)} {pm.max(0)} area {area} vs {want}")
    rf = T.trace_picture(rgba, dict(points=12, scale=("length", 8.7), flip=True, origin="bottom-left"))
    pf = np.array(rf["outline"]["m"])
    check("trace: --flip --origin bottom-left mirrors (the slope at the picture's right comes out at x ~ 0)",
          abs(pf[:, 0].min()) < 0.02 and abs(pf[:, 0].max() - 8.7) < 0.02
          and any(abs(x - 0.0) < 0.05 and abs(y - 1.2) < 0.05 for x, y in pf), str(np.round(pf, 2)))
    # a line drawing: the outline only, 3 px lines, a 4 px gap in it, a window, a text label and a ground line
    edge = m & ~T.erode(m, 3)
    win = _raster([(400, 300), (500, 300), (500, 400), (400, 400)], W, H)
    edge |= win & ~T.erode(win, 2)
    edge[180:190, 400:404] = False
    edge[600:604, 20:1080] = True                                   # ground line, well under the thing
    edge[560:580, 100:180] = True                                   # a "label"
    rgba = np.ones((H, W, 4), np.float32)
    rgba[edge, :3] = 0.0
    r = T.trace_picture(rgba, dict(points=12, holes=0.005, scale=("length", 8.7)))
    b = r["box"]
    check("trace: a line drawing with a gap, a label and a ground line -> the filled outline, gap closed",
          abs(b[0] - 80) < 2 and abs(b[2] - 950) < 2 and abs(b[1] - 180) < 2 and abs(b[3] - 500) < 2 and r["close"] > 0
          and r["dropped"] is not None, json.dumps({k: r[k] for k in ("box", "notes", "close", "dropped")}))
    hs = r["holes"]
    check("trace: --holes finds the window (1.00 x 1.00 m inside a 2 px line)",
          len(hs) == 1 and abs(hs[0]["area"] - 0.96 ** 2) < 0.06, str([(h["area"], h["centre"]) for h in hs]))
    # a profile: a box 600 px long, 100 px tall, sitting on a 300 x 200 px block at one end
    pm2 = _raster([(100, 400), (700, 400), (700, 300), (400, 300), (400, 200), (100, 200)], 800, 500)
    rgba = np.ones((500, 800, 4), np.float32)
    rgba[pm2, :3] = 0.2
    r = T.trace_picture(rgba, dict(profile=7, scale=("length", 6.0)))
    rows = [tuple(round(v, 3) for v in row["m"]) for row in r["profile"]]
    want = [(-3.0, 0.0, 2.0), (-2.0, 0.0, 2.0), (-1.0, 0.0, 2.0), (0.0, 0.0, 1.0), (1.0, 0.0, 1.0), (2.0, 0.0, 1.0), (3.0, 0.0, 1.0)]
    check("trace --profile 7: (station, bottom, top) of a stepped block, to 1 cm",
          len(rows) == 7 and all(max(abs(a - b) for a, b in zip(p, q)) < 0.011 for p, q in zip(rows, want)), str(rows))
    # --threshold: 0-1, the mean R/G/B distance from the background. A mid-grey construction line (0.6 on white, 0.4
    # away) touching the subject counts at the default and drops out at 0.5
    rgba = np.ones((H, W, 4), np.float32)
    rgba[m, :3] = 0.15
    rgba[515:518, 20:1080, :3] = 0.6
    rgba[500:516, 500:503, :3] = 0.6
    wide = T.trace_picture(rgba, dict(points=12, scale=("length", 8.7)))["box"]
    clean = T.trace_picture(rgba, dict(points=12, scale=("length", 8.7), threshold=0.5))["box"]
    check("trace --threshold 0.5 drops a faint grey line the default keeps (0-1 scale)",
          wide[3] > 510 and abs(clean[0] - 80) < 2 and abs(clean[2] - 950) < 2 and abs(clean[3] - 500) < 2, f"{wide} {clean}")
    # the command line, once: a PNG written here, traced through Blender
    img = np.full((H, W, 3), 245, np.uint8)
    img[m] = (40, 40, 40)
    pic = os.path.join(out, "trace_poly.png")
    _png(pic, img)
    rc, txt = _run("trace", pic, "--length", "8.7", "--points", "12", "-o", os.path.join(out, "trace_poly.jpg"))
    pts = re.findall(r"\((-?[\d.]+), (-?[\d.]+)\)", txt.split("outline = [", 1)[-1].split("]", 1)[0]) if "outline = [" in txt else []
    check("trace on the command line: prints outline = [...] in metres and writes the check image",
          rc == 0 and 8 <= len(pts) <= 12 and os.path.isfile(os.path.join(out, "trace_poly.jpg"))
          and "aspect 2.719" in txt, txt)
    rc, txt = _run("trace", pic, "--length", "8.7", "--profile", "5", "-o", os.path.join(out, "trace_poly_prof.jpg"))
    check("trace --profile on the command line: profile and sections tables", rc == 0 and "profile = [" in txt
          and "sections = [" in txt and "(-4.35" in txt, txt)
    rc, txt = _run("trace", pic, "--length", "2", "--height", "1")
    check("trace: two scales at once is an error that says so", rc != 0 and "one of --length" in txt, txt)


def zfight_checks(check, out):
    """The z-fight check: the big-cell pair search finds exactly what the plain one does; skin decals far from the
    origin are not flagged; a real overlap far from the origin is; the face table is read once per mesh."""
    import time
    import numpy as np
    from umbra import zfight as Z
    rng = np.random.default_rng(5)

    class Tab:
        pass
    T = Tab()
    k = 3000
    T.d = np.round(rng.uniform(0, 3, k), 2) + rng.normal(0, 0.0004, k)
    T.lo = rng.uniform(-20, 20, (k, 3))
    T.hi = T.lo + rng.uniform(0.01, 3.0, (k, 3))
    g = np.arange(k)
    t0 = time.time()
    big = set(Z._pairs_big(T, g))
    t1 = time.time()
    ref = set(Z._pairs(T, g, T, g, True))
    t2 = time.time()
    check(f"z-fight: big-cell pair search = plain search ({len(ref)} pairs, {t1 - t0:.2f}s vs {t2 - t1:.2f}s)", big == ref,
          f"{len(big)} vs {len(ref)}")
    sc = os.path.join(out, "zfight_scene.py")
    with open(sc, "w", encoding="utf-8") as fh:
        fh.write("import sys\nsys.path.insert(0, %r)\nfrom umbra import *\nimport shapes\n\n\n" % os.path.join(ROOT, "tests")
                 + "class Z(Scene):\n    duration = 1\n\n    def build(s):\n"
                 + "        shapes.skins(s, at=(0, -340))\n"
                 + "        for i in range(12):\n            s.car(at=(300 + 6 * i, 300))\n"
                 + "        s.box((2, 2, 1), at=(400, 400), color='#888888')\n"
                 + "        s.box((1, 1, 1), at=(400.5, 400.5), color='#aa2222')\n")
    rc, txt = _run("lint", sc)
    flags = [ln for ln in txt.splitlines() if "z-fighting?" in ln]
    check("z-fight far from the origin: skin decals never, a real shared top (a box on a box) yes",
          len(flags) == 1 and "(400.5, 400.5, 1.0)" in flags[0], txt)


def _run(*args):
    p = subprocess.run([sys.executable, "-m", "umbra", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr


def main():
    from umbra.cli import find_blender
    out = os.path.join(ROOT, "out", "viewcheck")
    os.makedirs(out, exist_ok=True)
    fails = []

    def check(name, ok, detail=""):
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else "\n" + detail))
        if not ok:
            fails.append(name)
    trace_checks(check, out)
    if "--trace" in sys.argv:                                  # (only the trace checks)
        sys.exit(1 if fails else 0)
    p = subprocess.run([find_blender(), "-b", "--factory-startup", "--python", os.path.abspath(__file__), "--", out],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    check("references written", "REFS_OK" in p.stdout, p.stdout[-3000:])
    gl = [ln for ln in p.stdout.splitlines() if ln.startswith("GEOM ")]
    check("geometry checks ran", len(gl) >= 7, p.stdout[-3000:])
    for ln in gl:
        check("geometry: " + ln[10:].split(" :: ")[0], ln.startswith("GEOM PASS"), ln)
    zfight_checks(check, out)

    rc, txt = _run("view", "airliner", "--expect", "length=38.3", "span=64.4", "-o", os.path.join(out, "airliner.jpg"))
    check("view airliner + --expect", rc == 0 and "triangles" in txt and "MISMATCH span" in txt and "dims    length" in txt, txt)
    check("view airliner (reaches 2.75 m below its origin): stood on its lowest point, no 'faces X' guess",
          rc == 0 and "the dashed line marks z = 0" in txt and "probably" not in txt, txt)
    sc = os.path.join(out, "turned_scene.py")
    with open(sc, "w", encoding="utf-8") as fh:
        fh.write("from umbra import *\n\n\ndef sideways(s):\n    return s.car(rot=90)\n")
    rc, txt = _run("view", sc + ":sideways", "--tile", "top", "-o", os.path.join(out, "sideways.jpg"))
    check("view of a car built along X: the 'faces X' hint", rc == 0 and "probably faces +X or -X" in txt, txt)
    rc, txt = _run("view", "airliner", "--look", "noir", "--tile", "front", "-o", os.path.join(out, "airliner_noir.jpg"))
    check("view airliner --look noir --tile front", rc == 0 and "dashed line" in txt, txt)
    rc, txt = _run("view", "car", "--zoom", "front,0.6", "-o", os.path.join(out, "car_zoom.jpg"))
    check("--zoom anchor", rc == 0 and "zoom    anchor 'front'" in txt, txt)
    rc, txt = _run("view", "car", "--tile", "34", "-o", os.path.join(out, "car_34.jpg"))
    check("--tile 34", rc == 0, txt)
    rc, txt = _run("view", "car", "--expect", "kind=van")
    check("--expect with a wrong name explains itself", rc != 0 and "before --expect" in txt, txt)

    iou = lambda t: float(re.search(r"overlap ([\d.]+) % IoU", t).group(1)) if "IoU" in t else -1.0   # noqa: E731
    for ref in ("ref_light.png", "ref_alpha.png", "ref_dark.jpg"):
        rc, same = _run("view", "car", "--against", os.path.join(out, ref), "-o", os.path.join(out, "against_sedan_" + ref[:-4] + ".jpg"))
        check(f"sedan vs {ref}: IoU >= 95 %", rc == 0 and iou(same) >= 95.0, same)
    rc, van = _run("view", "car", "kind=van", "--against", os.path.join(out, "ref_light.png"), "-o", os.path.join(out, "against_van.jpg"))
    check("van vs the sedan: IoU clearly lower, says where", rc == 0 and iou(van) < 90.0 and "        - " in van, van)
    rc, mir = _run("view", "car", "--against", os.path.join(out, "ref_light.png"), "--facing", "left", "-o", os.path.join(out, "against_mirror.jpg"))
    check("--facing left mirrors the model", rc == 0 and "model mirrored - --facing left" in mir, mir)
    print(van)

    # node.expect: lint warns, view prints
    sc = os.path.join(out, "expect_scene.py")
    with open(sc, "w", encoding="utf-8") as fh:
        fh.write("from umbra import *\n\n\ndef bench(s, at=(0, 0)):\n"
                 "    n = s.box((1.8, 0.5, 0.45), at=at)\n"
                 "    n.anchors.update(end_l=(-0.9, 0, 0.45), end_r=(0.9, 0, 0.45))\n"
                 "    return n.expect(width=1.8, length=0.4, gap=(1.8, 'end_l-end_r'), src='test')\n\n\n"
                 "class T(Scene):\n    duration = 1\n\n    def build(s):\n        bench(s)\n")
    rc, txt = _run("lint", sc)
    check("node.expect -> lint 'size?' warning for the wrong one only", "size?" in txt and "length 0.400" in txt and "width 1.800" not in txt, txt)
    rc, txt = _run("view", sc + ":bench", "-o", os.path.join(out, "bench.jpg"))
    check("node.expect -> view rows", rc == 0 and "MISMATCH length" in txt and "dims    gap" in txt, txt)
    print("\n" + ("all passed" if not fails else f"{len(fails)} FAILED: " + ", ".join(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    try:
        import bpy  # noqa: F401
    except ImportError:
        main()
    else:
        make_refs(sys.argv[sys.argv.index("--") + 1])
        geom_checks()
