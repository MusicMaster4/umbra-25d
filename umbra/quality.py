"""Render qualities (plain Python: the command line reads this without Blender).

    preview   the film in seconds: half size, no lighting, no blur. For checking staging and motion, nothing else.
    normal    the default. umbra's own real-time renderer: lights, soft shadows, depth of field, motion blur, glow.
    premium   Blender's EEVEE with few samples: its lighting (bounced light, reflections) at a quarter of ultra's time.
    ultra     EEVEE with every sample: the most detailed picture, and the slowest.

`engine` says who draws: "live" = umbra/live.py, "eevee" = Blender. The other keys are that engine's settings; any
of them can be overridden for one render with `--set key=value`.
"""
import json
import os

QUALITY = {
    "preview": dict(engine="live", scale=0.5, samples=8, motion_blur=False, rt=False, fps_div=1, live_ss=2, live_preview=1),
    "normal":  dict(engine="live", scale=1.0, samples=16, motion_blur=True, rt=True, fps_div=1, live_ss=3),
    "premium": dict(engine="eevee", scale=1.0, samples=4, motion_blur=True, rt=True, fps_div=1, shadow_rays=1, shadow_pool=256,
                    backend="vulkan", jobs=3),
    "ultra":   dict(engine="eevee", scale=1.0, samples=32, motion_blur=True, rt=True, fps_div=1, shadow_rays=2, shadow_pool=256,
                    backend="vulkan", jobs=2),
}
DEFAULT = "normal"
# every setting a quality (or `--set`) may carry
KEYS = {"engine", "scale", "samples", "motion_blur", "rt", "fps_div", "backend", "jobs", "upscale",
        "shadow_rays", "shadow_steps", "shadow_pool", "gi_res", "gi_rays", "gi_steps", "rt_res",
        "live_ss", "live_ts", "live_mask", "live_taps", "live_shstep", "live_glow_post", "live_preview"}
# names from before the qualities were renamed, and other spellings
ALIASES = {"final": "ultra", "ultra-premium": "ultra", "ultra_premium": "ultra", "ultrapremium": "ultra", "draft": "preview",
           "fast": "normal", "live": "normal", "default": "normal"}
NAMES = list(QUALITY) + list(ALIASES)


def name(q):
    """Canonical quality name."""
    q = str(q).lower()
    q = ALIASES.get(q, q)
    if q not in QUALITY:
        raise ValueError(f"unknown quality {q!r}: choose from {', '.join(QUALITY)}")
    return q


def overrides():
    """The `--set key=value` overrides of this render (the command line puts them in UMBRA_Q for the Blender jobs)."""
    try:
        return dict(json.loads(os.environ.get("UMBRA_Q") or "{}"))
    except ValueError:
        return {}


def quality_settings(q):
    """The settings dict of a quality name (or a dict as is) with this render's overrides laid over it."""
    d = dict(QUALITY[name(q)]) if isinstance(q, str) else dict(q)
    if not d.get("fixed"):                             # (lint and other fixed settings are never overridden)
        d.update(overrides())
    return d
