"""How close is each video to a reference one, frame for frame (ffmpeg's PSNR and SSIM, averaged over the film).

    python tools/compare_videos.py out/speed/_base_raw.mp4 out/speed/_x3_raw.mp4 out/speed/_x10_raw.mp4

Film grain is random in every render, so two renders of the same settings do not reach more than about 40 dB / 0.97:
read the numbers against that, not against "identical".
"""
import re
import subprocess
import sys


def compare(ref, other):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", other, "-i", ref, "-lavfi", "[0:v][1:v]psnr;[0:v][1:v]ssim", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    p = re.search(r"PSNR.*?average:([\d.]+|inf)", r.stderr)
    s = re.search(r"SSIM.*?All:([\d.]+)", r.stderr)
    return (float(p.group(1)) if p and p.group(1) != "inf" else 99.0), (float(s.group(1)) if s else 0.0)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    for o in sys.argv[2:]:
        psnr, ssim = compare(sys.argv[1], o)
        print(f"{o}: PSNR {psnr:.2f} dB  SSIM {ssim:.4f}")
