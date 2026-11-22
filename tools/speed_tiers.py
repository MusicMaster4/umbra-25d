"""Render one film at several speed tiers, time each, and put a black card with the numbers in front of each video.

    python tools/speed_tiers.py scenes/11_one_minute.py                 # every tier
    python tools/speed_tiers.py scenes/11_one_minute.py -t base x3      # only these
    python tools/speed_tiers.py scenes/11_one_minute.py --cards-only    # rebuild the cards from the saved times

Each tier is a plain `python -m umbra render ...` command line; the time is the wall clock of that command, from
start to finished mp4 (Blender start-up, scene build, frames, encode). Results go to out/speed/<tier>.mp4 with
times.json next to them. Needs Pillow and ffmpeg (umbra itself needs neither Pillow nor this file).
"""
import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "umbra", "fonts")

# name -> (title on the card, one line saying what it is, extra `umbra render` arguments)
TIERS = {
    "base": ("Referência", "EEVEE · 32 amostras · OpenGL · 2 processos (o padrão antigo)",
             ["-q", "ultra", "--gpu-backend", "opengl", "-j", "2", "--set", "shadow_pool=512"]),
    "preview": ("Preview", "tempo real · sem iluminação · 960×540", ["-q", "preview"]),
    "normal": ("Normal (padrão)", "tempo real · 9 amostras/pixel · NVENC", ["-q", "normal"]),
    "premium": ("Premium", "EEVEE · 4 amostras · Vulkan · 3 processos", ["-q", "premium"]),
    "ultra": ("Ultra", "EEVEE · 32 amostras · Vulkan · 2 processos", ["-q", "ultra"]),
}


def load_tiers(path):
    if path:
        with open(path, encoding="utf-8") as fh:
            for k, v in json.load(fh).items():
                TIERS[k] = tuple(v)


def hms(sec, long=False):
    sec = float(sec)
    if sec < 60:
        return f"{sec:.1f} s".replace(".", ",")
    m, s = divmod(int(round(sec)), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h} h {m:02d} min"
    return f"{m} min {s:02d} s"


def card_png(path, title, what, t_render, film_s, base_s, size=(1920, 1080)):
    """Black frame, small functional type, left-aligned: what this is, how long it took, what 2 hours would take."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = size
    k = H / 1080.0
    im = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(im)
    f = lambda name, px: ImageFont.truetype(os.path.join(FONTS, name), int(round(px * k)))
    label, value, small = f("BarlowCondensed-Medium.ttf", 30), f("Barlow-Medium.ttf", 58), f("IBMPlexMono-Regular.ttf", 24)
    dim, text, accent = (118, 118, 116), (241, 241, 239), (230, 72, 60)
    x, y = int(150 * k), int(330 * k)
    d.text((x, y), title.upper(), font=label, fill=accent)
    d.text((x, y + int(44 * k)), what, font=small, fill=dim)
    rows = [("TEMPO DE RENDER DESTE VÍDEO (" + hms(film_s) + " de filme)", hms(t_render)),
            ("UM VÍDEO DE 2 HORAS NESSA VELOCIDADE", hms(t_render / film_s * 7200.0))]
    yy = y + int(150 * k)
    for lab, val in rows:
        d.text((x, yy), lab, font=label, fill=dim)
        d.text((x, yy + int(38 * k)), val, font=value, fill=text)
        yy += int(150 * k)
    if base_s and abs(base_s - t_render) > 1e-6:
        r = base_s / t_render
        d.text((x, yy), "EM RELAÇÃO À REFERÊNCIA", font=label, fill=dim)
        d.text((x, yy + int(38 * k)), (f"{r:.1f}".replace(".", ",") if r < 20 else f"{r:.0f}") + "× mais rápido", font=value, fill=text)
    im.save(path)


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_data_hash", "md5", "-show_entries",
                        "stream=codec_name,width,height,r_frame_rate,extradata_hash:stream_tags=encoder:format=duration", "-of", "json", path],
                       capture_output=True, text=True)
    j = json.loads(r.stdout)
    st = j["streams"][0]
    num, den = st["r_frame_rate"].split("/")
    return dict(w=int(st["width"]), h=int(st["height"]), fps=float(num) / float(den), dur=float(j["format"]["duration"]),
                extra=st.get("extradata_hash"), encoder=(st.get("tags") or {}).get("encoder", ""))


TV = ["-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
PC = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
# the codec settings umbra uses for each engine (umbra/cli.py _encode_args, umbra/render.py _live_encoder)
CODECS = [["-c:v", "libx264", "-preset", "slow", "-crf", "16", "-tune", "film", *PC],
          ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "17", "-b:v", "0", *TV],
          ["-c:v", "h264_nvenc", "-preset", "p7", "-rc", "vbr", "-cq", "17", "-b:v", "0", *PC],
          ["-c:v", "libx264", "-preset", "slow", "-crf", "16", "-tune", "film", *TV],
          ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-tune", "film", *TV]]


def with_card(film, out, png, seconds=5.0):
    """card + film -> out. When the card can be encoded into a stream with the same parameter sets as the film, the
    film's video is copied bit for bit behind it; otherwise the pair is encoded once more, near-lossless. Returns True
    for the copy."""
    info = probe(film)
    card, lst = out + ".card.mp4", out + ".txt"
    vf = "scale=out_color_matrix=bt709:flags=lanczos,format=yuv420p"
    src = ["-loop", "1", "-framerate", f"{info['fps']:g}", "-t", f"{seconds:g}", "-i", png]
    copied = False
    cands = [c for c in CODECS if ("nvenc" in c[1]) == ("nvenc" in info["encoder"])] or CODECS
    for codec, sar in [(c, x) for c in cands for x in ("", ",setsar=1")]:
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *src, "-vf", vf + sar, *codec, "-r", f"{info['fps']:g}", card],
                           capture_output=True, text=True)
        if r.returncode != 0 or probe(card)["extra"] != info["extra"]:
            continue
        with open(lst, "w", encoding="utf-8") as fh:
            for p in (card, film):
                fh.write("file '" + os.path.abspath(p).replace("\\", "/") + "'\n")
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", out],
                           capture_output=True, text=True)
        copied = r.returncode == 0 and abs(probe(out)["dur"] - (info["dur"] + seconds)) < 0.2
        if copied:
            break
    if not copied:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *src, "-i", film, "-filter_complex", f"[0:v]{vf}[c];[c][1:v]concat=n=2:v=1[v]",
                        "-map", "[v]", "-c:v", "libx264", "-preset", "slow", "-crf", "12", *TV, "-r", f"{info['fps']:g}", "-movflags", "+faststart", out], check=True)
    for p in (card, lst):
        try:
            os.remove(p)
        except OSError:
            pass
    return copied


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene")
    ap.add_argument("-t", "--tiers", nargs="*", help="tier names (default: all)")
    ap.add_argument("--tiers-file", help="JSON {name: [title, what, [umbra render args]]} added to the built-in tiers")
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "out", "speed"))
    ap.add_argument("--cards-only", action="store_true")
    ap.add_argument("--range", type=float, nargs=2)
    a = ap.parse_args()
    load_tiers(a.tiers_file)
    os.makedirs(a.out_dir, exist_ok=True)
    tj = os.path.join(a.out_dir, "times.json")
    times = json.load(open(tj)) if os.path.exists(tj) else {}
    names = a.tiers or [k for k in TIERS if k != "base" or not a.tiers_file]
    scene = os.path.abspath(a.scene)
    for nm in names:
        title, what, extra = TIERS[nm]
        raw = os.path.join(a.out_dir, f"_{nm}_raw.mp4")
        if not a.cards_only:
            cmd = [sys.executable, "-m", "umbra", "render", scene, "-o", raw, "--out-dir", os.path.join(a.out_dir, "_work_" + nm), "--no-check",
                   *(["--range", str(a.range[0]), str(a.range[1])] if a.range else []), *extra]
            print(f"== {nm}: {' '.join(cmd[3:])}", flush=True)
            t0 = time.time()
            r = subprocess.run(cmd, cwd=ROOT, env=dict(os.environ, PYTHONIOENCODING="utf-8"), capture_output=True, text=True, encoding="utf-8", errors="replace")
            dt = time.time() - t0
            tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-6:])
            print(tail, flush=True)
            if r.returncode != 0 or not os.path.exists(raw):
                print(f"!! {nm} failed", flush=True)
                continue
            times[nm] = dict(seconds=dt, film=probe(raw)["dur"], args=extra, log=tail)
            json.dump(times, open(tj, "w"), indent=1)
            print(f"== {nm}: {dt:.1f} s", flush=True)
    ref = next((k for k in times if k == "base" or "referencia" in k or "reference" in k), None)
    base = times[ref]["seconds"] if ref else None
    for nm in names:
        if nm not in times:
            continue
        title, what, extra = TIERS[nm]
        raw = os.path.join(a.out_dir, f"_{nm}_raw.mp4")
        png = os.path.join(a.out_dir, f"_{nm}_card.png")
        info = probe(raw)
        card_png(png, title, what, times[nm]["seconds"], times[nm]["film"], base, size=(info["w"], info["h"]))
        out = os.path.join(a.out_dir, f"{nm}.mp4")
        copied = with_card(raw, out, png)
        print(f"{out}  ({hms(times[nm]['seconds'])}{'' if copied else ', re-encoded to join the card'})", flush=True)


if __name__ == "__main__":
    main()
