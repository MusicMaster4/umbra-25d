"""umbra command line (plain Python, no dependencies). It finds Blender and drives it headless.

  python -m umbra sheet  scenes/my.py            # contact sheet of the whole timeline -> look at ONE image
  python -m umbra still  scenes/my.py -t 4.5     # one full-size frame
  python -m umbra render scenes/my.py -q preview # the film in seconds, no lighting: is the staging and motion right?
  python -m umbra render scenes/my.py            # the mp4 (quality normal: umbra's real-time renderer)
  python -m umbra render scenes/my.py -q premium # Blender's EEVEE, few samples   (-q ultra: every sample, slowest)
  python -m umbra blend  scenes/my.py            # export an editable .blend
  python -m umbra doctor                         # check Blender / ffmpeg / GPU
"""
import argparse, glob, json, os, shutil, struct, subprocess, sys, tempfile, time, threading

from . import quality as Q

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRY = os.path.join(ROOT, "umbra", "_entry.py")


def find_blender():
    env = os.environ.get("UMBRA_BLENDER") or os.environ.get("BLENDER")
    if env and os.path.exists(env):
        return env
    exe = shutil.which("blender")
    if exe:
        return exe
    cands = []
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
            if base:
                cands += glob.glob(os.path.join(base, "Blender Foundation", "Blender*", "blender.exe"))
        cands += glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Programs\Blender*\blender.exe"))
        cands += glob.glob(r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe")
    elif sys.platform == "darwin":
        cands += glob.glob("/Applications/Blender*.app/Contents/MacOS/Blender")
    else:
        cands += glob.glob("/opt/blender*/blender") + glob.glob(os.path.expanduser("~/blender*/blender"))
        cands += ["/snap/bin/blender", "/usr/bin/blender", "/usr/local/bin/blender"]
    cands = [c for c in cands if os.path.exists(c)]
    if not cands:
        sys.exit("umbra: Blender not found. Install Blender 4.5+ (https://www.blender.org/download/) "
                 "or set UMBRA_BLENDER=/path/to/blender")
    cands.sort()
    return cands[-1]


_seen_warn = set()
GPU_BACKEND = os.environ.get("UMBRA_GPU_BACKEND")      # "vulkan" | "opengl" | None = Blender's default (--gpu-backend)


def run_blender(args, on_line=None, quiet=True):
    """Run one headless Blender job. Returns (returncode, umbra_lines, error_text)."""
    cmd = [find_blender(), "-b", *(["--gpu-backend", GPU_BACKEND] if GPU_BACKEND else []), "--factory-startup",
           "--python-exit-code", "3", "--python", ENTRY, "--", json.dumps(args)]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    lines, err, in_err, tail = [], [], False, []
    for line in p.stdout:
        line = line.rstrip("\n")
        k = line.find("UMBRA")
        if k > 0:                                     # glued to the end of something Blender printed without a newline
            line = line[k:]
        tail.append(line)
        tail[:] = tail[-25:]
        if line.startswith("UMBRA_ERROR_BEGIN"):
            in_err = True
            continue
        if line.startswith("UMBRA_ERROR_END"):
            in_err = False
            continue
        if in_err:
            err.append(line)
        elif line.startswith("UMBRA_LOG"):
            print("log:" + line[9:], flush=True)
        elif line.startswith("UMBRA_WARN"):
            if line not in _seen_warn:
                _seen_warn.add(line)
                print("warning:" + line[10:], flush=True)
        elif "Shadow buffer full" in line:
            if "shadow" not in _seen_warn:
                _seen_warn.add("shadow")
                print("warning: the shadow page pool is too small for this scene (" + line.strip().rsplit("(", 1)[-1].rstrip(")")
                      + " pages) - shadows may be missing; render with --set shadow_pool=512 (or 1024)", flush=True)
        elif line.startswith("UMBRA"):
            lines.append(line)
            if on_line:
                on_line(line)
        elif not quiet:
            print(line)
    p.wait()
    if p.returncode != 0 and not err:
        err = tail
    return p.returncode, lines, "\n".join(err)


def _fail(err):
    print("umbra: scene failed\n" + err.strip(), file=sys.stderr)
    sys.exit(1)


def info(scene, cls=None):
    rc, lines, err = run_blender({"mode": "info", "scene": os.path.abspath(scene), "cls": cls})
    if rc != 0:
        _fail(err)
    for ln in lines:
        if ln.startswith("UMBRA_INFO "):
            return json.loads(ln[len("UMBRA_INFO "):])
    sys.exit("umbra: could not read scene info")


def _stem(scene):
    return os.path.splitext(os.path.basename(scene))[0]


def _outdir(a):
    d = os.path.abspath(a.out_dir or "out")
    os.makedirs(d, exist_ok=True)
    if getattr(a, "out", None):                        # -o into a folder that is not there yet
        os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    return d


def _suffix(a):
    """Output files are named after the scene; anything but the default quality says which it is."""
    own = Q.QUALITY[a.quality].get("engine")
    return ("" if a.quality == Q.DEFAULT else "_" + a.quality) + ("" if a.engine in (None, own) else "_" + a.engine)


def cmd_render_live(a):
    """Render through the live engine: bake workers on the CPU, one process drawing, one encoder."""
    scene = os.path.abspath(a.scene)
    d = _outdir(a)
    fdir = os.path.join(d, ".frames", f"{_stem(scene)}_live")
    shutil.rmtree(fdir, ignore_errors=True)
    os.makedirs(fdir, exist_ok=True)
    out = os.path.abspath(a.out or os.path.join(d, f"{_stem(scene)}{_suffix(a)}.mp4"))
    ff = _ffmpeg()
    if not ff:
        sys.exit("umbra: ffmpeg was not found. Install ffmpeg (or `pip install imageio-ffmpeg`).")
    preview = bool(a.q.get("live_preview"))
    if preview or a.range:                             # a look at the motion, or a span being redone: the staging checks
        a.no_check = True                              # take longer than the frames do (run `umbra lint` for them)
    # bake workers: enough to keep the one drawing process fed. More than that only slows the start (every worker is
    # a Blender that has to come up and build the scene). Preview draws several times faster than the workers pose
    # the film, so it takes more of them - as many as a long film can use, fewer for a short one.
    cores = os.cpu_count() or 4
    if a.jobs_given:
        workers = a.jobs
    elif preview:
        secs = (a.range[1] - a.range[0]) if a.range else _guess_duration(scene)
        workers = max(2, min(16, cores * 2 // 3, int(secs / 7.0) + 1))
    else:
        workers = max(2, min(6, cores // 2))
    nv = _has_nvenc(ff)
    encoder = ("x264slow" if a.x264 == "slow" else "x264" if (a.x264 or not nv) else "nvenc_fast" if preview else "nvenc")
    base = {"scene": scene, "cls": a.cls, "quality": a.quality, "range": a.range, "jobs": workers, "dir": fdir, "chunk": a.chunk, "ss": a.ss}
    meta, errors, t0 = {}, [], time.time()
    last = [t0]

    def on_line(line):
        if line.startswith("UMBRA_INFO ") and not meta:
            meta.update(json.loads(line[len("UMBRA_INFO "):]))
            print(f"rendering {meta['name']}  {meta['duration']:g}s @ {meta['fps']}fps  quality={a.quality}  engine=live  "
                  f"bake workers={workers}  encoder={encoder}", flush=True)
        elif line.startswith("UMBRA_FRAME"):
            now = time.time()
            if now - last[0] > a.progress:
                last[0] = now
                k, tot = line.split()[2].split("/")
                print(f"  {k}/{tot} frames  {now - t0:.0f}s elapsed", flush=True)
        elif line.startswith("UMBRA live:") and a.verbose:
            print(line, flush=True)

    def draw():
        rc, lines, err = run_blender(dict(base, mode="live", out=out, ffmpeg=ff, encoder=encoder, crf=a.crf, grain=a.grain), on_line)
        if rc != 0:
            errors.append(err)

    def bake(i):
        rc, lines, err = run_blender(dict(base, mode="live_bake", job=i))
        if rc != 0:
            errors.append(err)
            open(os.path.join(fdir, "stop"), "w").close()

    def check():                                      # the staging checks (clipping, ground), next to the bake workers
        run_blender({"mode": "check", "scene": scene, "cls": a.cls})

    threads = [threading.Thread(target=draw)] + [threading.Thread(target=bake, args=(i,)) for i in range(workers)]
    if not a.no_check:
        threads.append(threading.Thread(target=check))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    t_join = time.time() - t0
    shutil.rmtree(fdir, ignore_errors=True)
    if errors:
        _fail(errors[0])
    if not a.range and not a.no_check:
        _print_flicker(out, meta.get("fps", 30))
    print(out)
    print(f"done in {time.time() - t0:.1f}s" + (f"  (jobs joined at {t_join:.1f}s)" if a.verbose else ""))


def _guess_duration(scene, default=60.0):
    """The film's length read off the scene file (`duration = 20`), without starting Blender; a guess is enough."""
    import re
    try:
        m = re.search(r"^\s*duration\s*=\s*([0-9.]+)", open(scene, encoding="utf-8").read(), flags=re.M)
        return float(m.group(1)) if m else default
    except (OSError, ValueError):
        return default


def _has_nvenc(ff):
    """Can this ffmpeg encode with NVENC on this machine? Asked once (a tiny test encode), then remembered for a day."""
    import tempfile
    note = os.path.join(tempfile.gettempdir(), "umbra_cache", "nvenc_" + str(abs(hash(ff)) % 10 ** 8))
    try:
        if time.time() - os.path.getmtime(note) < 86400:
            return open(note).read().strip() == "1"
    except OSError:
        pass
    ok = _probe_nvenc(ff)
    try:
        os.makedirs(os.path.dirname(note), exist_ok=True)
        with open(note, "w") as fh:
            fh.write("1" if ok else "0")
    except OSError:
        pass
    return ok


def _probe_nvenc(ff):
    try:
        r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=256x144:d=0.1", "-c:v", "h264_nvenc",
                            "-f", "null", "-"], capture_output=True, timeout=20)
        return r.returncode == 0
    except Exception:
        return False


def _vec(text, what):
    """'x,y,z' (or 'x y z') -> [x, y, z]."""
    try:
        v = [float(c) for c in text.replace(",", " ").split()]
    except ValueError:
        v = []
    if len(v) != 3:
        sys.exit(f"umbra: {what} takes three numbers: {what} \"x,y,z\" (metres), got {text!r}")
    return v


def _inspect_cam(a):
    """--cam / --look / --lens / --ortho -> the inspection camera for the Blender job (None = the film's own)."""
    ov = {}
    if getattr(a, "cam", None):
        ov["pos"] = _vec(a.cam, "--cam")
    if getattr(a, "cam_look", None):
        ov["look"] = _vec(a.cam_look, "--look")
    if getattr(a, "lens", None):
        ov["lens"] = float(a.lens)
    if getattr(a, "ortho", None):
        ov["ortho"] = float(a.ortho)
    return ov or None


def _cam_args(p):
    p.add_argument("--cam", metavar="X,Y,Z", help="draw the film from an inspection camera at this point instead of the scene's "
                                                  "camera (the scene file is not changed; lighting stays as in the film)")
    p.add_argument("--look", dest="cam_look", metavar="X,Y,Z", help="point the inspection camera looks at (default: what the film's camera looks at)")
    p.add_argument("--lens", type=float, help="inspection camera lens in mm (default: the film's)")
    p.add_argument("--ortho", type=float, metavar="W", help="orthographic inspection camera, W metres wide")


def cmd_still(a):
    scene = os.path.abspath(a.scene)
    times = a.t or [0.0]
    d = _outdir(a)
    cam = _inspect_cam(a)
    tag = "_cam" if cam else ""                        # (inspection frames never overwrite the film's)
    outs = [a.out if (a.out and len(times) == 1) else os.path.join(d, f"{_stem(scene)}_{t:06.2f}s{tag}.png") for t in times]
    outs = [os.path.abspath(o) for o in outs]
    t0 = time.time()
    job = {"mode": "still", "scene": scene, "cls": a.cls, "quality": a.quality, "times": times, "outs": outs, "engine": a.engine}
    if cam:
        job["cam"] = cam
    rc, lines, err = run_blender(job)
    if rc != 0:
        _fail(err)
    for o in outs:
        print(o)
    if a.verbose:
        for ln in lines:
            print(ln)
    print(f"done in {time.time() - t0:.0f}s")


def cmd_sheet(a):
    scene = os.path.abspath(a.scene)
    d = _outdir(a)
    cam = _inspect_cam(a)
    out = os.path.abspath(a.out or os.path.join(d, f"{_stem(scene)}_sheet{'_cam' if cam else ''}.jpg"))
    t0 = time.time()
    job = {"mode": "sheet", "scene": scene, "cls": a.cls, "times": a.t, "n": a.n, "range": a.range,
           "out": out, "cols": a.cols, "scale": a.scale, "engine": a.engine, "quality": a.quality,
           "tmp": os.path.join(d, ".frames", _stem(scene) + "_sheet")}
    if cam:
        job["cam"] = cam
    rc, lines, err = run_blender(job)
    if rc != 0:
        _fail(err)
    times = a.t or []
    for ln in lines:
        if ln.startswith("UMBRA_TIMES "):
            times = json.loads(ln[len("UMBRA_TIMES "):])
    print(out)
    print(f"{len(times)} frames at t = {', '.join(str(t) for t in times)}  ({time.time() - t0:.0f}s)")


def cmd_lint(a):
    """Build the scene and run every preflight check without rendering anything (no GPU, a few seconds)."""
    scene = os.path.abspath(a.scene)
    t0 = time.time()
    rc, lines, err = run_blender({"mode": "lint", "scene": scene, "cls": a.cls})
    if rc != 0:
        _fail(err)
    n = len(_seen_warn)
    print(f"lint: {n} flag{'s' if n != 1 else ''}" + ("" if n else " - clean") + f"  ({time.time() - t0:.0f}s)")


def cmd_physics(a):
    """Measure contact and collision on the posed meshes for the whole film; table + JSON; exit code 2 if over a limit."""
    from umbra import physics                                      # (text formatting only: no Blender needed here)
    scene = os.path.abspath(a.scene)
    d = _outdir(a)
    t0 = time.time()
    rc, lines, err = run_blender({"mode": "physics", "scene": scene, "cls": a.cls, "fps": a.fps, "range": a.range})
    if rc != 0:
        _fail(err)
    rep = next((json.loads(ln[len("UMBRA_PHYS "):]) for ln in lines if ln.startswith("UMBRA_PHYS ")), None)
    if rep is None:
        sys.exit("umbra: the physics pass returned nothing")
    txt = physics.text(rep["rows"], rep["info"], _stem(scene))
    base = os.path.join(d, _stem(scene) + "_physics")
    with open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1)
    with open(base + ".txt", "w", encoding="utf-8") as fh:
        fh.write(txt + "\n")
    print(txt)
    flagged = [r for r in rep["rows"] if r["status"] != "ok"]
    times = []
    for r in flagged:
        if all(abs(r["t"] - t) > 0.15 for t in times):
            times.append(round(r["t"], 2))
    times = sorted(times[:10])
    print(f"\nreport: {base}.txt / .json  ({time.time() - t0:.0f}s)")
    if times and a.stills:
        outs = [os.path.join(d, f"{_stem(scene)}_physics_{t:06.2f}s.png") for t in times]
        rc, lines, err = run_blender({"mode": "still", "scene": scene, "cls": a.cls, "quality": "final", "times": times, "outs": outs,
                                      "engine": a.engine})
        if rc != 0:
            _fail(err)
        print("full-size frames of the worst moments:")
        for o in outs:
            print("  " + o)
    elif times:
        print("look at them: python -m umbra sheet " + a.scene + " " + " ".join(f"-t {t:g}" for t in times) + " --scale 0.5 --cols 3"
              "   (or add --stills for full-size frames)")
    if any(r["status"] == "FAIL" for r in rep["rows"]):
        sys.exit(2)


def cmd_blend(a):
    scene = os.path.abspath(a.scene)
    out = os.path.abspath(a.out or os.path.join(_outdir(a), _stem(scene) + ".blend"))
    rc, lines, err = run_blender({"mode": "blend", "scene": scene, "cls": a.cls, "quality": a.quality, "out": out})
    if rc != 0:
        _fail(err)
    print(out)


def cmd_inspect(a):
    """What is inside a model file (size, parts, materials, clips) and a ready-to-paste s.model(...) line. No GPU."""
    if not os.path.isfile(a.model):
        sys.exit(f"umbra: no such file {a.model}")
    rc, lines, err = run_blender({"mode": "inspect", "path": os.path.abspath(a.model), "given": a.model})
    if rc != 0:
        print("umbra: could not inspect the model\n" + err.strip(), file=sys.stderr)
        sys.exit(1)
    for ln in lines:
        if ln.startswith("UMBRA_INSPECT"):
            print(ln[len("UMBRA_INSPECT "):])


def cmd_render(a):
    if a.engine == "live":
        return cmd_render_live(a)
    scene = os.path.abspath(a.scene)
    d = _outdir(a)
    fdir = os.path.join(d, ".frames", f"{_stem(scene)}_{a.quality}")
    if os.path.isdir(fdir) and not a.resume:
        shutil.rmtree(fdir, ignore_errors=True)
    os.makedirs(fdir, exist_ok=True)
    jobs = max(1, a.jobs if a.jobs_given else int(a.q.get("jobs", 2)))
    if not os.environ.get("UMBRA_NOFIT"):              # (set to try a job count the video-memory estimate would cut)
        jobs = _fit_jobs(jobs)
    done, counts = [0] * jobs, [0] * jobs
    errors, meta = [], {}
    ready = set(int(os.path.basename(f)[2:7]) for f in glob.glob(os.path.join(fdir, "f_*.tif")))   # --resume
    out = os.path.abspath(a.out or os.path.join(d, f"{_stem(scene)}{_suffix(a)}.mp4"))
    enc = None if a.safe else _LiveEncode(fdir, out, a, meta, ready)
    t0 = time.time()
    last = [t0]
    lock = threading.Lock()

    def work(i):
        def on_line(line):
            if line.startswith("UMBRA_INFO "):
                with lock:
                    if not meta:                      # every job reports the film it found; announce it once
                        meta.update(json.loads(line[len("UMBRA_INFO "):]))
                        print(f"rendering {meta['name']}  {meta['duration']:g}s @ {meta['fps']}fps  quality={a.quality}  "
                              f"jobs={meta['jobs']}", flush=True)
            elif line.startswith("UMBRA_FRAME"):
                k, tot = line.split()[2].split("/")
                with lock:
                    ready.add(int(line.split()[1]))
                    done[i], counts[i] = int(k), int(tot)
                    now = time.time()
                    if now - last[0] > a.progress:
                        last[0] = now
                        dn, tt = sum(done), sum(x or max(counts) for x in counts[:meta.get("jobs", jobs)])
                        el = now - t0
                        print(f"  {dn}/{tt} frames  {el:.0f}s elapsed, ~{el / max(dn, 1) * (tt - dn):.0f}s left", flush=True)
        rc, lines, err = run_blender({"mode": "frames", "scene": scene, "cls": a.cls, "quality": a.quality, "range": a.range,
                                      "job": i, "jobs": jobs, "dir": fdir, "resume": a.resume, "safe": a.safe}, on_line)
        if rc != 0:
            errors.append(err)

    def check():                                      # the staging checks, next to the frame jobs instead of inside each
        run_blender({"mode": "check", "scene": scene, "cls": a.cls})

    threads = [threading.Thread(target=work, args=(i,)) for i in range(jobs)]
    if not a.safe and not a.no_check:
        threads.append(threading.Thread(target=check))
    for t in threads:
        t.start()
    if enc:
        enc.start()
    for t in threads:
        t.join()
    if errors:
        if enc:
            enc.finish(abort=True)
        _fail(errors[0])
    encoded = bool(enc) and enc.finish()             # every frame was already fed to ffmpeg while the jobs rendered
    for attempt in range(0 if encoded else 2):                          # a frame whose file is cut short is rendered again, not encoded
        bad = _bad_frames(fdir)
        if not bad:
            break
        print(f"warning: {len(bad)} frame file(s) incomplete on disk ({bad[:8]}{'...' if len(bad) > 8 else ''}) - rendering them again",
              flush=True)
        for f in bad:
            for p in glob.glob(os.path.join(fdir, f"f_{f:05d}.*")):
                os.remove(p)
        rc, lines, err = run_blender({"mode": "frames", "scene": scene, "cls": a.cls, "quality": a.quality, "only": bad,
                                      "dir": fdir, "safe": a.safe})
        if rc != 0:
            _fail(err)
    fps = meta["fps"]
    if not encoded:
        encode(fdir, out, fps, meta, a)
    if not a.keep_frames:
        shutil.rmtree(fdir, ignore_errors=True)
    if not a.range and not a.no_check:
        _print_flicker(out, fps)
    print(out)
    print(f"done in {time.time() - t0:.0f}s")


def _fit_jobs(jobs):
    """Parallel jobs share one GPU's memory. Past what fits, the driver starts paging video memory and a render gets
    several times SLOWER (measured: 4 jobs on a card with 4.8 GB free took 5x as long as 2). So the job count is cut
    to what the free video memory holds; without nvidia-smi the number asked for is used as is."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.total,memory.used", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10)
        total, used = (float(x) for x in r.stdout.strip().splitlines()[0].split(","))
    except Exception:
        return jobs
    per = _job_vram()
    fit = max(1, int((total - used - 250.0) // per))
    if fit < jobs:
        print(f"note: {total - used:.0f} MB of video memory free, about {per} MB per job: running {fit} job"
              f"{'s' if fit != 1 else ''} instead of {jobs} (more would page video memory and be slower)", flush=True)
    return min(jobs, fit)


def _job_vram():
    """Peak video memory of one 1080p render job, MB. Measured: 1.06 GB that does not depend on the scene, plus the
    shadow page pool (1.57 GB with the 512 MB pool, 1.18 GB with 128 MB), about 0.15 GB more on Vulkan; plus a margin."""
    try:
        pool = int(Q.quality_settings(_QUALITY).get("shadow_pool", 512))
    except Exception:
        pool = 512
    return 1060 + pool + (150 if GPU_BACKEND == "vulkan" else 0) + 60


_QUALITY = Q.DEFAULT          # the quality of the command being run (set by main)


def _bad_frames(fdir):
    """Frame numbers whose file on disk is not whole. Uncompressed TIFF frames of one render all have the same size,
    so anything else was cut short while it was being written."""
    files = sorted(glob.glob(os.path.join(fdir, "f_*.tif")))
    if len(files) < 3:
        return []
    sizes = [os.path.getsize(f) for f in files]
    usual = max(set(sizes), key=sizes.count)
    return [int(os.path.basename(f)[2:7]) for f, sz in zip(files, sizes) if sz != usual]


def _tiff_rgb(path):
    """(width, height, rgb24 bytes) of a frame as the jobs write it (uncompressed 8-bit RGB TIFF, rows top to bottom),
    or None if the file is anything else - including a file that is not all there."""
    try:
        with open(path, "rb") as fh:
            b = fh.read()
        bo = {b"II": "<", b"MM": ">"}[b[:2]]
        if struct.unpack(bo + "H", b[2:4])[0] != 42:
            return None
        off = struct.unpack(bo + "I", b[4:8])[0]
        tags = {}
        for i in range(struct.unpack(bo + "H", b[off:off + 2])[0]):
            e = b[off + 2 + 12 * i:off + 14 + 12 * i]
            tag, typ, cnt = struct.unpack(bo + "HHI", e[:8])
            size = {1: 1, 3: 2, 4: 4}.get(typ)
            if size is None:
                continue
            raw = e[8:8 + size * cnt] if size * cnt <= 4 else b[struct.unpack(bo + "I", e[8:12])[0]:][:size * cnt]
            tags[tag] = struct.unpack(bo + {1: "B", 3: "H", 4: "I"}[typ] * cnt, raw)
        w, h = tags[256][0], tags[257][0]
        if (tags.get(259, (1,))[0] != 1 or tags.get(277, (0,))[0] != 3 or tuple(tags.get(258, ())) != (8, 8, 8)
                or tags.get(284, (1,))[0] != 1 or tags.get(274, (1,))[0] != 1 or tags.get(262, (2,))[0] != 2):
            return None
        px = b"".join(b[o:o + n] for o, n in zip(tags[273], tags[279]))
        return (w, h, px) if len(px) == w * h * 3 else None
    except Exception:
        return None


class _LiveEncode:
    """Feeds finished frames to ffmpeg, in film order, while the jobs are still rendering, so the encode does not
    start from zero when the last frame lands. ffmpeg gets the frames' own rgb24 pixels and the same filters and
    codec settings as encode(); the video stream it writes is the same, frame for frame. If a frame on disk is not
    whole, or ffmpeg stops, this gives up quietly and render falls back to checking the frames and encode()."""

    def __init__(self, fdir, out, a, meta, ready):
        self.fdir, self.out, self.a, self.meta, self.ready = fdir, out, a, meta, ready
        self.ok, self.closing, self.fed, self.started = True, False, 0, False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.proc = self.log = self.size = None

    def start(self):
        if _ffmpeg():
            self.started = True
            self.thread.start()
        else:
            self.ok = False

    def _run(self):
        try:
            while "frames" not in self.meta:                       # the jobs have not said what film this is yet
                if self.closing:
                    self.ok = False
                    return
                time.sleep(0.1)
            (f0, f1), step = self.meta["frames"], self.meta.get("step", 1)
            rate = self.meta["fps"] / step
            for f in (f for f in range(f0, f1 + 1) if (f - 1) % step == 0):
                while f not in self.ready and not self.closing:    # once the jobs are done it is there now or never
                    time.sleep(0.05)
                fr = _tiff_rgb(os.path.join(self.fdir, f"f_{f:05d}.tif"))
                if fr is None or (self.size is not None and fr[:2] != self.size):
                    self.ok = False
                    return
                if self.proc is None:
                    self.size = fr[:2]
                    self.log = tempfile.TemporaryFile()
                    self.proc = subprocess.Popen(
                        [_ffmpeg(), "-y", "-loglevel", "error", "-r", f"{rate:g}", "-f", "rawvideo", "-pix_fmt", "rgb24",
                         "-s", f"{fr[0]}x{fr[1]}", "-i", "-", *_encode_args(rate, self.meta, self.a), self.out],
                        stdin=subprocess.PIPE, stdout=self.log, stderr=self.log)
                self.proc.stdin.write(fr[2])
                self.fed += 1
            if self.proc is None:
                self.ok = False
                return
            self.proc.stdin.close()
            self.ok = self.proc.wait() == 0
        except Exception:
            self.ok = False

    def finish(self, abort=False):
        """Wait for the encode to end. True = the mp4 is written."""
        self.closing = True
        if abort:
            self.ok = False
            if self.proc is not None and self.proc.poll() is None:
                self.proc.kill()
        if self.started:
            self.thread.join()
        if not self.ok and self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
        if self.log:
            self.log.close()
        return self.ok and self.fed > 0


def _encode_args(rate, meta, a):
    """Filters and codec settings of the final mp4 (shared by the two ways of feeding ffmpeg)."""
    grain = meta.get("grain", 0) if a.grain is None else a.grain
    vf = []
    try:
        over = json.loads(os.environ.get("UMBRA_Q") or "{}")
    except ValueError:
        over = {}
    if over.get("upscale") and meta.get("size"):          # frames rendered below full size (--set scale=0.8 --set upscale=1)
        vf.append(f"scale={int(meta['size'][0])}:{int(meta['size'][1])}:flags=lanczos")
    if grain > 0:
        vf.append(f"noise=alls={grain}:allf=t+u")
    vf.append("scale=out_color_matrix=bt709:flags=lanczos,format=yuv420p")
    if a.nvenc:
        codec = ["-c:v", "h264_nvenc", "-preset", "p7", "-rc", "vbr", "-cq", "17", "-b:v", "0"]
    else:
        codec = ["-c:v", "libx264", "-preset", "slow", "-crf", str(a.crf), "-tune", "film"]
    return ["-vf", ",".join(vf), *codec, "-r", f"{rate:g}", "-colorspace", "bt709", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-movflags", "+faststart"]


def _ffmpeg():
    ff = shutil.which("ffmpeg")
    if not ff:
        try:
            import imageio_ffmpeg
            ff = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None
    return ff


def flicker_report(path, fps=30.0):
    """Measure brightness flicker in a finished video: the curvature of average luma over time (whole frame and
    each quadrant). Smooth motion, fades and one-off flashes barely register; sustained shimmer does.
    Returns (percent_of_brightness, worst_second) - under ~0.5 % is calm, above ~0.8 % is visibly flickery."""
    ff = _ffmpeg()
    if not ff:
        return None
    W, H = 16, 10
    raw = subprocess.run([ff, "-loglevel", "error", "-i", path, "-vf", f"scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    n = len(raw) // (W * H)
    if n < 20:
        return None
    regions = [[(x, y) for y in range(H) for x in range(W)]]
    for qx in (0, 1):
        for qy in (0, 1):
            regions.append([(x, y) for y in range(qy * H // 2, (qy + 1) * H // 2) for x in range(qx * W // 2, (qx + 1) * W // 2)])
    step = max(int(round(fps)), 1)
    worst, worst_t = 0.0, 0
    for cells in regions:
        idx = [y * W + x for x, y in cells]
        lum = []
        for i in range(n):
            f = raw[i * W * H:(i + 1) * W * H]
            lum.append(sum(f[j] for j in idx) / len(idx))
        d2 = [lum[i] - (lum[i - 1] + lum[i + 1]) / 2 for i in range(1, n - 1)]
        per_sec = []
        for s0 in range(0, len(d2) - step + 1, step):
            seg = sorted(abs(v) for v in d2[s0:s0 + step])
            body = seg[:max(1, int(len(seg) * 0.8))]                 # ignore the few biggest frames (cuts, flashes)
            mean = sum(lum[s0:s0 + step]) / step
            per_sec.append(((sum(v * v for v in body) / len(body)) ** 0.5 / (mean + 6.0) * 100.0, s0 // step))
        if not per_sec:
            continue
        ranked = sorted(per_sec)
        sustained = ranked[int(len(ranked) * 0.75)]                  # must hold for a quarter of the film
        if sustained[0] > worst:
            worst, worst_t = sustained[0], max(per_sec)[1]
    return worst, worst_t


def _print_flicker(path, fps=30.0):
    r = flicker_report(path, fps)
    if r is None:
        return
    pct, t = r
    if pct > 0.8:
        print(f"warning: flicker {pct:.2f}% of brightness, sustained (worst around t={t}s). Usual causes: light .flicker()/.pulse() "
              f"with a wide lo-hi range, fast .blink(), many tiny glowing things, or shimmer on thin geometry. Calm is < 0.5%.", flush=True)
    else:
        print(f"flicker check: {pct:.2f}% (calm)", flush=True)


def cmd_check(a):
    path = os.path.abspath(a.video)
    if not os.path.isfile(path):
        sys.exit(f"umbra: no such file: {path}")
    if flicker_report(path) is None:
        sys.exit(f"umbra: could not measure {path}: not a video ffmpeg can read, or shorter than 20 frames"
                 + ("" if _ffmpeg() else " (ffmpeg was not found)"))
    _print_flicker(path)


def encode(fdir, out, fps, meta, a):
    ff = _ffmpeg()
    if not ff:
        sys.exit(f"umbra: frames are in {fdir} but ffmpeg was not found. Install ffmpeg (or `pip install imageio-ffmpeg`).")
    frames = sorted(glob.glob(os.path.join(fdir, "f_*.tif")) + glob.glob(os.path.join(fdir, "f_*.png")),
                    key=os.path.basename)
    if not frames:
        sys.exit("umbra: no frames rendered")
    nums = [int(os.path.basename(f)[2:7]) for f in frames]
    step = nums[1] - nums[0] if len(nums) > 1 else 1
    lst = os.path.join(fdir, "frames.txt")
    with open(lst, "w", encoding="utf-8") as fh:
        for f in frames:
            fh.write("file '" + f.replace(os.sep, "/") + "'\n")
    rate = fps / step
    cmd = [ff, "-y", "-loglevel", "error", "-r", f"{rate:g}", "-f", "concat", "-safe", "0", "-i", lst,
           *_encode_args(rate, meta, a), out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("umbra: ffmpeg failed\n" + r.stderr[-1500:])


from .apidoc import API_SOURCES                     # noqa: E402,F401  (kept importable from here)


def api_text(query=None, scene=None):
    """Signatures and docstrings of every public method, and every name a scene can pass (colours, eases, looks,
    poses, kinds, anchors...), read straight from the source with ast. See umbra/apidoc.py."""
    from . import apidoc
    return apidoc.text(query, scene)


def cmd_api(a):
    txt = api_text(a.query, getattr(a, "scene", None))
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(txt)


def cmd_doctor(a):
    b = find_blender()
    v = subprocess.run([b, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    print("blender:", v, "->", b)
    ff = shutil.which("ffmpeg")
    print("ffmpeg :", ff or "NOT FOUND (needed for mp4; `pip install imageio-ffmpeg` also works)")
    print("python :", sys.version.split()[0])
    print("render : on the GPU - umbra's real-time renderer (-q preview, normal) and Blender's EEVEE (-q premium, ultra). "
          "No CUDA/OptiX setup needed.")


MODEL_EXTS = (".glb", ".gltf", ".obj", ".fbx", ".stl")
_VIEW_SCENE = '''"""Written by `python -m umbra view` to show one thing on its own. Safe to delete."""
import importlib.util
import os
import sys
sys.path.insert(0, {root!r})
from umbra import *
from umbra import view as _view

EXTRA = {extra!r}


def _load(path, name):
    sys.path.insert(0, os.path.dirname(path))
    spec = importlib.util.spec_from_file_location("umbra_view_" + os.path.splitext(os.path.basename(path))[0], path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    if not hasattr(mod, name):
        raise NameError(f"view: {{path}} has no function {{name!r}}; it has: "
                        + ", ".join(k for k, v in vars(mod).items() if callable(v) and not k.startswith("_") and getattr(v, "__module__", "") == spec.name))
    return getattr(mod, name)


def make(s):
{body}


class View(Scene):
    duration = 6
    check_clipping = False
    check_zfight = False

    def __init__(self, *a, **kw):
        type(self).look = _view.fitted_look({look!r}, make)
        super().__init__(*a, **kw)

    def build(s):
        _view.stage(s, make, title={title!r}, figure={figure!r})
'''


def _view_target(a):
    """TARGET -> (kind, code for make(s), title, file stem). kind: model | function | prop."""
    tg = a.target
    if os.path.isfile(tg) and tg.lower().endswith(MODEL_EXTS):
        path = os.path.abspath(tg)
        fit = f", fit={a.fit!r}" if a.fit else ""
        return "model", f"    return s.model({path!r}{fit}, **EXTRA)", os.path.basename(tg), _stem(tg)
    if ":" in tg and tg.rsplit(":", 1)[0].lower().endswith(".py"):
        path, name = tg.rsplit(":", 1)
        if not os.path.isfile(path):
            sys.exit(f"umbra: view: no such file {path}")
        path = os.path.abspath(path)
        code = (f"    fn = _load({path!r}, {name!r})\n"
                f"    try:\n"
                f"        return fn(s, **EXTRA)\n"
                f"    except TypeError:\n"
                f"        if hasattr(s, {name!r}):                      # a prop registered on the scene (@prop)\n"
                f"            return getattr(s, {name!r})(**EXTRA)\n"
                f"        raise")
        return "function", code, f"{os.path.basename(path)}:{name}", name
    if os.path.isfile(tg):
        sys.exit(f"umbra: view: {tg} is not a model ({' '.join(MODEL_EXTS)}); for a prop function in a .py file use FILE.py:FUNCTION")
    from . import apidoc
    names = sorted({f.name for cls in (("kit.py", "KitMixin"), ("scene.py", "Scene"), ("fx.py", "FxMixin"))
                    for f in apidoc._class(*cls).body if isinstance(f, apidoc.ast.FunctionDef) and not f.name.startswith("_")}
                   - {"build", "add", "group", "log", "on_frame", "cut", "frames_for", "warn", "rebake", "project", "light", "path"})
    if tg not in names:
        import difflib
        near = difflib.get_close_matches(tg, names, n=4, cutoff=0.5)
        sys.exit(f"umbra: view: {tg!r} is not a model file, FILE.py:FUNCTION or a prop name"
                 + (f" (did you mean {' or '.join(near)}?)" if near else "") + f". Props: {' '.join(names)}")
    if a.fit:
        print(f"note: --fit is for model files; {tg} takes its own size options (e.g. h=3 for a lamp or tree)")
    return "prop", f"    return s.{tg}(**EXTRA)", f"s.{tg}()", tg


def _literal(v):
    import ast as _ast
    try:
        return _ast.literal_eval(v)
    except (ValueError, SyntaxError):
        return v


def cmd_view(a):
    """One thing on its own: six labelled views on one sheet, its size, anchors and parts."""
    extra = {}
    for kv in a.extra:
        if "=" not in kv:
            sys.exit(f"umbra: view: extra arguments are key=value (kind=van, h=3, color='#ff4136'), got {kv!r}")
        k, _, v = kv.partition("=")
        extra[k.strip()] = _literal(v.strip())
    kind, body, title, stem = _view_target(a)
    if extra:
        title += " " + " ".join(f"{k}={v!r}" for k, v in extra.items())
    d = _outdir(a)
    tmp = os.path.join(d, ".frames")
    os.makedirs(tmp, exist_ok=True)
    scene = os.path.join(tmp, f"view_{stem}.py")
    with open(scene, "w", encoding="utf-8") as fh:
        fh.write(_VIEW_SCENE.format(root=ROOT, extra=extra, body=body, look=a.look_name, title=title, figure=not a.no_figure))
    out = os.path.abspath(a.out or os.path.join(d, f"view_{stem}.jpg"))
    t0 = time.time()
    rc, lines, err = run_blender({"mode": "sheet", "scene": scene, "cls": "View", "times": [k + 0.5 for k in range(6)], "n": 6,
                                  "range": None, "out": out, "cols": 3, "scale": a.scale, "engine": a.engine, "quality": a.quality,
                                  "stamp": False, "tmp": os.path.join(tmp, f"view_{stem}_sheet")})
    if rc != 0:
        _fail(err)
    info = next((json.loads(ln[len("UMBRA_VIEW "):]) for ln in lines if ln.startswith("UMBRA_VIEW ")), None)
    print(out)
    if info:
        _print_view(info, kind)
    print(f"({time.time() - t0:.0f}s)")


def _print_view(v, kind):
    lo, hi, sz = v["lo"], v["hi"], v["size"]
    f = lambda p: "(" + ", ".join(f"{x:.2f}" for x in p) + ")"
    print(f"size    {sz[0]:.2f} m wide (x)  {sz[1]:.2f} m deep (y)  {sz[2]:.2f} m high (z)   "
          f"box x {lo[0]:.2f}..{hi[0]:.2f}  y {lo[1]:.2f}..{hi[1]:.2f}  z {lo[2]:.2f}..{hi[2]:.2f}  (grid {v['grid']:g} m"
          + (", grey figure 1.75 m)" if v.get("figure") else ")"))
    print(f"origin  {f(v['origin'])} - where at= puts it; the red arrow on the ground starts there and points +Y")
    print("front   +Y. The FRONT tile is the side that faces +Y; RIGHT SIDE and TOP have +Y to the right.")
    if v["anchors"]:
        print("anchors " + "  ".join(f"{k} {f(p)}" for k, p in v["anchors"].items()) + "   (node.anchor('name'), local metres)")
    if v["parts"]:
        print("parts   " + " ".join(f"[{p!r}]" for p in v["parts"]))
    if v["handles"]:
        print("handles " + "  ".join(f".{k}" + ("()" if x == "()" else f" = {x}") for k, x in v["handles"].items()))
    if v["objects"]:
        print(f"meshes  {len(v['objects'])}{'+' if len(v['objects']) >= 40 else ''} imported: " + ", ".join(v["objects"][:12])
              + (" ..." if len(v["objects"]) > 12 else ""))
    if v.get("count", 1) > 1:
        print(f"note    the function returned no Node: these are the {v['count']} things it added. Return one Node (a s.group()) to move it as one.")
    hints = []
    if sz[0] > 1.25 * sz[1] and sz[0] > 0.2:
        if kind == "model":
            hints.append("it is longer across X than along Y as shown here: if it has a nose it probably points along X. Say where "
                         "the nose points IN THE FILE with forward='+x' or '-x' (in s.model, and here: view FILE forward=+x) - it is "
                         "right when the nose follows the red arrow (+Y)")
        else:
            hints.append("it is longer across X than along Y: if it has a nose it probably faces +X or -X - build it turned 90 "
                         "degrees (look at the FRONT and RIGHT SIDE tiles) so that it faces +Y like everything in umbra")
    if lo[2] < -0.01:
        hints.append(f"it reaches {-lo[2]:.2f} m below its origin: placed with at=(x, y) that part is under the floor")
    elif lo[2] > 0.05 and kind != "prop":
        hints.append(f"its lowest point is {lo[2]:.2f} m above its origin: placed with at=(x, y) it floats")
    if kind == "model" and (sz[2] > 50 or max(sz) < 0.05):
        hints.append("its size looks like the file's own units, not metres: pass fit=<height in m> to s.model (--fit here)")
    for h in hints:
        print("hint    " + h)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="umbra", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("scene", help="path to a scene .py file")
        p.add_argument("--cls", help="Scene class name (default: last one in the file)")
        p.add_argument("-q", "--quality", default=Q.DEFAULT, metavar="{" + ",".join(Q.QUALITY) + "}", type=Q.name,
                       help="preview = seconds, no lighting, half size (check staging and motion) | normal = umbra's real-time "
                            "renderer (default) | premium = Blender's EEVEE with few samples | ultra = EEVEE with every sample, "
                            "the most detailed and the slowest")
        p.add_argument("--gpu-backend", choices=["opengl", "vulkan"], help="Blender GPU backend (default: the quality's own)")
        p.add_argument("-e", "--engine", choices=["eevee", "live"], default=None,
                       help="draw with this engine whatever the quality says (eevee = Blender, live = umbra's real-time renderer)")
        p.add_argument("--fast", dest="engine", action="store_const", const="live", help="same as --engine live")
        p.add_argument("-o", "--out", help="output file")
        p.add_argument("--out-dir", help="output directory (default ./out)")
        p.add_argument("-v", "--verbose", action="store_true")

    p = sub.add_parser("render", help="render the mp4")
    common(p)
    p.add_argument("-j", "--jobs", type=int, default=None,
                   help="parallel processes: bake workers for the live engine (default: half the CPU threads, at most 12), "
                        "render jobs for eevee (default 2)")
    p.add_argument("--chunk", type=int, default=40, help="live engine: frames per bake chunk")
    p.add_argument("--ss", type=int, default=None, choices=[2, 3, 4],
                   help="live engine: geometry samples per pixel side (normal uses 3 = 9 per pixel; 4 is finer, 2 quicker)")
    p.add_argument("--x264", nargs="?", const="fast", default=None, choices=["fast", "slow"],
                   help="live engine: encode with x264 on the CPU instead of NVENC (slow = the eevee path's settings)")
    p.add_argument("--range", type=float, nargs=2, metavar=("T0", "T1"), help="only this time span (seconds)")
    p.add_argument("--resume", action="store_true", help="keep already rendered frames")
    p.add_argument("--keep-frames", action="store_true")
    p.add_argument("--crf", type=int, default=16)
    p.add_argument("--grain", type=int, default=None, help="override look grain (0-12)")
    p.add_argument("--nvenc", action="store_true", help="encode with NVIDIA NVENC instead of x264")
    p.add_argument("--progress", type=float, default=20.0, help="seconds between progress lines")
    p.add_argument("--safe", action="store_true", help="rebuild everything for every frame (the slow plain path; for comparing)")
    p.add_argument("--no-check", action="store_true",
                   help="skip the staging checks that run next to the render (run `umbra lint` yourself before)")
    p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                   help="override a quality setting (repeatable): samples, scale, shadow_rays, shadow_steps, shadow_pool, "
                        "gi_res, gi_rays, gi_steps, rt_res, motion_blur, rt")
    p.set_defaults(fn=cmd_render)

    p = sub.add_parser("still", help="render single frames")
    common(p)
    p.add_argument("-t", type=float, action="append", help="time in seconds (repeatable)")
    _cam_args(p)
    p.set_defaults(fn=cmd_still)

    p = sub.add_parser("sheet", help="contact sheet across the timeline (cheap visual check)")
    common(p)
    p.add_argument("-n", type=int, default=12, help="number of frames (default 12)")
    p.add_argument("-t", type=float, action="append", help="explicit times instead of an even spread")
    p.add_argument("--cols", type=int, default=4)
    p.add_argument("--scale", type=float, default=0.25, help="tile scale vs full res (default 0.25 = 480x270)")
    p.add_argument("--range", type=float, nargs=2, metavar=("T0", "T1"))
    _cam_args(p)
    p.set_defaults(fn=cmd_sheet)

    p = sub.add_parser("lint", help="build + preflight checks only (clipping, ground, lights) - no rendering, no GPU")
    common(p)
    p.set_defaults(fn=cmd_lint)

    p = sub.add_parser("physics", help="measure contact and collision on every moving mesh, frame by frame (report + exit code)")
    common(p)
    p.add_argument("--fps", type=float, default=10.0, help="samples per second for the first pass (default 10)")
    p.add_argument("--range", type=float, nargs=2, metavar=("T0", "T1"), help="only this time span (seconds)")
    p.add_argument("--stills", action="store_true", help="also render a full-size frame of each flagged moment")
    p.set_defaults(fn=cmd_physics)

    p = sub.add_parser("blend", help="export an editable .blend")
    common(p)
    p.set_defaults(fn=cmd_blend)

    p = sub.add_parser("inspect", help="what is inside a model file (.glb .gltf .obj .fbx .stl): size, parts, clips - no GPU")
    p.add_argument("model", help="path to the model file")
    p.set_defaults(fn=cmd_inspect)

    p = sub.add_parser("check", help="measure flicker in a rendered video")
    p.add_argument("video")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("api", help="signatures and every name you can pass (colours, eases, looks, poses, kinds, anchors...): "
                                   "python -m umbra api trail")
    p.add_argument("query", nargs="?", help="a word: exact names first, then names containing it, then where it is mentioned")
    p.add_argument("--scene", help="also list the @prop functions in the .py files next to this scene")
    p.set_defaults(fn=cmd_api)

    p = sub.add_parser("doctor", help="check the toolchain")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("view", help="one thing on its own: front, side, back, top and two 3/4 views on one sheet, with its size, "
                                    "anchors and parts (python -m umbra view car | model.glb | props.py:lantern)")
    p.add_argument("target", help="a model file (.glb .gltf .obj .fbx .stl), a prop name (car, lamp, tree...), or FILE.py:FUNCTION "
                                  "(a function that takes s and returns the Node it built)")
    p.add_argument("extra", nargs="*", metavar="KEY=VALUE", help="arguments for the prop / function / s.model (kind=van h=3 ...)")
    p.add_argument("--fit", type=float, metavar="M", help="model files: scale it to this height in metres (s.model(fit=M))")
    p.add_argument("--look", dest="look_name", default="noir", choices=["noir", "clay", "blueprint", "dusk", "paper"],
                   help="the look to show it in (default noir)")
    p.add_argument("--no-figure", action="store_true", help="leave out the grey 1.75 m figure that stands beside it for scale")
    p.add_argument("--scale", type=float, default=0.5, help="tile size vs 1920x1080 (default 0.5)")
    p.add_argument("-q", "--quality", default=Q.DEFAULT, type=Q.name, metavar="{" + ",".join(Q.QUALITY) + "}")
    p.add_argument("-e", "--engine", choices=["eevee", "live"], default=None)
    p.add_argument("--gpu-backend", choices=["opengl", "vulkan"])
    p.add_argument("-o", "--out", help="output image (default out/view_<name>.jpg)")
    p.add_argument("--out-dir", help="output directory (default ./out)")
    p.set_defaults(fn=cmd_view)

    argv = list(sys.argv[1:] if argv is None else argv)
    for i in range(len(argv) - 1):                         # --cam -3,-8,2: a value that starts with a minus sign
        if argv[i] in ("--cam", "--look") and argv[i + 1][:1] == "-" and argv[i + 1][1:2].isdigit() | (argv[i + 1][1:2] == "."):
            argv[i], argv[i + 1] = argv[i] + "=" + argv[i + 1], None
    a = ap.parse_args([x for x in argv if x is not None])
    global GPU_BACKEND, _QUALITY
    if hasattr(a, "jobs"):
        a.jobs_given = a.jobs is not None
        a.jobs = a.jobs if a.jobs is not None else 2
    if getattr(a, "ss", None):                             # --ss N is `--set live_ss=N`
        a.set = list(getattr(a, "set", None) or []) + [f"live_ss={a.ss}"]
    if getattr(a, "set", None):
        over = json.loads(os.environ.get("UMBRA_Q") or "{}")
        for kv in a.set:
            k, _, v = kv.partition("=")
            try:
                over[k.strip()] = json.loads(v)
            except ValueError:
                over[k.strip()] = v
        unknown = sorted(k for k in over if k not in Q.KEYS)
        if unknown:
            sys.exit(f"umbra: --set does not know {', '.join(unknown)}. Settings: {', '.join(sorted(Q.KEYS))}")
        os.environ["UMBRA_Q"] = json.dumps(over)          # the Blender jobs inherit it (quality.quality_settings)
    if hasattr(a, "quality"):
        _QUALITY = a.quality
        a.q = Q.quality_settings(a.quality)                # the quality's settings with any --set laid over them
        a.engine = a.engine or a.q.get("engine", "eevee")
        if a.gpu_backend:
            GPU_BACKEND = a.gpu_backend
        elif a.engine == "eevee" and a.q.get("backend") and not GPU_BACKEND:
            GPU_BACKEND = a.q["backend"]
    a.fn(a)
