<p align="center">
  <img src="docs/media/hero.jpg" alt="Frames rendered with umbra" width="100%">
</p>

# umbra

**2.5D silhouette-and-diorama animation, written in Python, built for AI agents.**
Describe a scene in ~60 lines; umbra stages it in Blender, lights it, animates it and renders a
1080p film on your GPU. No Blender skills, no keyframing, no node graphs.

```python
from umbra import *

class Hello(Scene):
    duration = 8

    def build(s):
        s.table(at=(0, 0)); s.chair(at=(0, -0.75)); s.lamp(at=(0, 0), kind="pendant")
        a = s.person(at=(0, -0.75), color=WHITE).sit(pose="sit_table")
        b = s.person(at=(3.5, 2.5), color=RED, build="woman", hair="long")
        b.walk((0.9, 0.5), t=1, dur=3).pose("wave", t=4.2)
        a.look_at(b.anchor("head"), t=2.5)
        s.cam.set(pos=(4.5, -5.5, 3.2), look=(0.3, 0, 1), lens=45)
        s.cam.orbit(25, t=0, dur=8)
        s.label(b.anchor("above"), "Hello", t=4.4, out=7.4)
```

```bash
python -m umbra render scenes/00_hello.py      # -> out/00_hello.mp4
```

<p align="center"><img src="docs/media/00_hello.gif" alt="The scene above, rendered" width="640"></p>

## Gallery

Ten 20-second films, each one a single Python file in [`scenes/`](scenes). The first drafts of scenes 04–10
were written by fresh AI agents from [`AGENTS.md`](AGENTS.md), in at most six contact-sheet iterations each;
their friction reports shaped the API you see here.

<table>
<tr>
<td width="50%"><a href="scenes/01_cabin_fight.py"><img src="docs/media/01_cabin_fight.gif" width="100%"></a><br><sub><b>01 · Cabin fight</b> — <code>blueprint</code> look, crowd, fight choreography, a dive through cloud</sub></td>
<td width="50%"><a href="scenes/02_corcovado.py"><img src="docs/media/02_corcovado.gif" width="100%"></a><br><sub><b>02 · Corcovado</b> — <code>dusk</code> look, terrain, chase cam, explosions, falling wreck</sub></td>
</tr>
<tr>
<td><a href="scenes/03_dinner_date.py"><img src="docs/media/03_dinner_date.gif" width="100%"></a><br><sub><b>03 · Dinner date</b> — candle light, hand IK, shallow focus</sub></td>
<td><a href="scenes/04_crime_scene.py"><img src="docs/media/04_crime_scene.gif" width="100%"></a><br><sub><b>04 · Crime scene</b> — <code>noir</code> look, lantern beam, callout labels</sub></td>
</tr>
<tr>
<td><a href="scenes/05_rocket_launch.py"><img src="docs/media/05_rocket_launch.gif" width="100%"></a><br><sub><b>05 · Rocket launch</b> — countdown, fire and smoke riding a moving anchor</sub></td>
<td><a href="scenes/06_night_chase.py"><img src="docs/media/06_night_chase.gif" width="100%"></a><br><sub><b>06 · Night chase</b> — procedural city, headlights, route trails</sub></td>
</tr>
<tr>
<td><a href="scenes/07_warehouse.py"><img src="docs/media/07_warehouse.gif" width="100%"></a><br><sub><b>07 · Warehouse</b> — <code>clay</code> look, tilt-shift miniature</sub></td>
<td><a href="scenes/08_storm.py"><img src="docs/media/08_storm.gif" width="100%"></a><br><sub><b>08 · Storm</b> — water, rain, lightning, a sweeping beam</sub></td>
</tr>
<tr>
<td><a href="scenes/09_penalty.py"><img src="docs/media/09_penalty.gif" width="100%"></a><br><sub><b>09 · Penalty</b> — crowd, ball trajectory, broadcast-style graphics</sub></td>
<td><a href="scenes/10_orbit.py"><img src="docs/media/10_orbit.gif" width="100%"></a><br><sub><b>10 · Orbit</b> — no people: pure motion graphics in space</sub></td>
</tr>
</table>

## Install

| need | version | notes |
|---|---|---|
| [Blender](https://www.blender.org/download/) | 4.5 LTS or newer (developed on 5.2) | found automatically, or set `UMBRA_BLENDER=/path/to/blender` |
| ffmpeg | any recent | on `PATH` (or `pip install imageio-ffmpeg`) |
| Python | 3.9+ | only runs the CLI; no packages to install |
| GPU | anything Blender's EEVEE runs on | NVIDIA / AMD / Intel / Apple; no CUDA or OptiX setup |

```bash
git clone https://github.com/MusicMaster4/umbra-25d && cd umbra-25d
python -m umbra doctor                      # checks Blender + ffmpeg
python -m umbra sheet scenes/00_hello.py    # a contact sheet in ~10 s
```

`python -m umbra` works from the repo root; to run it from any other folder, install it once in place: `pip install -e .` (in the repo; then `umbra ...` works too).

## For AI agents

Point your agent at the repo and say what film you want. [`AGENTS.md`](AGENTS.md) (also loaded through
`CLAUDE.md`) is a single page with the whole API, the working loop and the art-direction rules; an agent
does not need to read the source.

> Read AGENTS.md, then write `scenes/lighthouse.py`: a 20-second film of a fishing boat in a storm
> near a lighthouse. Iterate with `python -m umbra sheet` until it looks right, then render it.

The loop is built to be cheap in tokens:

| step | command | cost |
|---|---|---|
| see the whole film | `python -m umbra sheet scene.py` | one image (12 timestamped frames), 5–15 s |
| check a moment | `python -m umbra sheet scene.py -t 4.2 -t 4.6 -t 5.0` | one image |
| check detail | `python -m umbra still scene.py -t 6.5` | one 1080p frame |
| check without rendering | `python -m umbra lint scene.py` | text only, no GPU, 10–20 s |
| look something up | `python -m umbra api wave` | text only, no Blender: every method, pose, colour, ease, look field, kind and anchor |
| see one prop or model alone | `python -m umbra view car` / `view model.glb` | one image: four orthographic and two 3/4 views, size, anchors, parts |
| check the motion | `python -m umbra render scene.py -q preview` | the whole film, unlit, 960×540; about 13 s per minute of film |
| deliver | `python -m umbra render scene.py` | 1080p mp4; about half a minute per minute of film on an RTX 3070 (see [Qualities](#qualities)) |

<p align="center"><img src="docs/media/sheet.jpg" alt="A contact sheet" width="100%"><br>
<sub>What an agent looks at: one contact sheet of the whole timeline.</sub></p>

## What you get

**Looks** — one word sets the background, light rig, materials, lens and grade. Override any field with
`NOIR.but(...)`. The default stage is `#151515`.

<p align="center"><img src="docs/media/looks.jpg" alt="noir, clay, blueprint, dusk, paper" width="100%"></p>

**People** — real human silhouettes. The figures are skinned bodies (a male and a female base mesh from Blender
Studio's CC0 *Human Base Meshes*, dressed in thin shirt / trouser / shoe shells) on a 15-bone rig fitted to the
mesh's own joints, with anatomical limits: elbows and knees are hinges that only fold one way. 59 library poses,
two-bone hand and foot IK, head tracking, gestures, hats, hair, outfits, five builds.

<p align="center"><img src="docs/media/poses.jpg" alt="Pose library" width="100%"></p>

**Motion templates** — nothing is hand-keyed. `p.walk(to, style=...)` drives each foot along a path (pinned to the
ground through stance, heel peeling off, arcing forward in swing) and solves the legs by IK, so feet never slide
or sink and the stride always matches the speed. Eleven styles: `stroll walk march carry sneak limp trudge drunk
jog run sprint`; walks route around furniture on their own. `p.act(...)` plays whole moves as one smooth curve
through key poses, eased in and out: `jump pick_up throw punch kick wave clap cheer bow look_around check_watch
stumble dance climb sit_down stand_up` and more.

<p align="center"><img src="docs/media/gaits.jpg" alt="walk, run, sneak and trudge cycles" width="100%"></p>

`python -m umbra lint tests/motion.py` audits every gait and action at 60 Hz for pops, ease-in / ease-out, joint
limits and floor contact (currently 38 / 38 clean).

**A kit** — furniture, rooms with cut-away walls, buildings and whole cities, cars, an airliner and its
cabin, helicopter, boats, rocket, train, trees, terrain, water, clouds.

**Your own props** — a mesh builder for everything the kit lacks (`box`, `cyl`, `lathe`, `extrude`, `loft`, `tube`,
`truss`, `wheel`, `torus`, `arc`, `wedge`, `prism`, `frame`, `pipe`, `mirror`, `radial`…) and mechanisms that need no
maths: `s.cable(a, b)` stays stretched between two moving things, `wheel.roll(r)` turns by the distance actually
driven, `attach` and `aim` follow a target. `@prop` on a function adds it to every scene as `s.name(...)`, and
`python -m umbra view my_props.py:name` shows it alone from six sides with its size.

**Imported models** — `python -m umbra inspect file.glb` says what is inside (size, units, parts, clips);
`s.model(file, fit=, ground=True, forward="-y")` brings it in as an umbra thing: umbra's materials, shadows and
outlines (no textures), `paint="tones"` to keep the file's light and dark as shades of one colour, parts by name
(`truck.part("Wheel*").roll(0.43)`), and the file's animation clips with `fox.play("Walk", t=8, dur=6)` - drawn the
same by both renderers and measured by `lint` and `physics`.

**Real objects, modelled from references** — `Mesh` has operators that think in the terms a real object is
described in: `body` (a smooth skin through cross-sections: fuselages, car bodies, boilers, bottles), `wing` (a real
airfoil: wings, fins, rotor and propeller blades, keels), `hull`, `slab` (a side profile given its width, with crowned
edges), `lathe(curve=True)`, `sweep`, `panel` (sails), `lattice` (curved, tapering trusses) and `wheel(kind="car" |
"rail" | "wire")`. `m.skin()` returns the surface of a body / wing / hull / lathe: points exactly on it (a wing root on
the belly, a mast on the deck) and crisp decals that hug it (windows, doors, stripes). Three commands keep the model
honest:

```
python -m umbra trace refs/side.png --length 7.25 --flip --profile 20     # a drawing or photo -> outline / stations in metres
python -m umbra view props.py:plane --expect length=7.25 span=10.67       # dimension lines, triangles, OK / MISMATCH at 2 %
python -m umbra view props.py:plane --against refs/side.png --side side   # silhouette overlap and where it differs
```

Before these, models of real things were placed by eye from boxes and cylinders and read as toys; now an agent traces
the reference, builds one operator per real part from the traced numbers and iterates until the silhouettes overlap.
[`scenes/12_model_from_reference.py`](scenes/12_model_from_reference.py) models a Piper PA-28 Warrior from a public-domain
factory 3-view (90 % overlap from the side, 87 % from above). The tools measure the outline, not the detail: what
they cannot see (a door hinge, the thickness of a strut) is still the agent's judgement.

<p align="center"><img src="docs/media/against.jpg" alt="view --against: the model's outline over the reference drawing" width="100%"></p>

**Camera** — `set`, `to`, `cut`, `orbit`, `push`, `track`, `follow`, `shake`, `handheld`; depth of field,
motion blur, bloom, vignette and film grain are on by default.

**Words** — type that behaves: callout labels that follow a 3D point, corner stamps, captions,
counters and clocks, with entrance presets (`rise`, `type`, `letters`, `wipe`…). Four bundled open-source
typefaces. The defaults are deliberately small and sparse.

**FX** — fire, smoke, explosions, debris, sparks, dust, rain, snow, lightning, splashes; trails, arrows,
rings, zones and light beams. Particles are analytic, so any frame can be rendered on its own.

**Safeguards** — the usual 3D mistakes are handled before you can make them:

| problem | what umbra does |
|---|---|
| inverted normals, degenerate faces | every mesh is cleaned and re-wound outward on build |
| z-fighting | floor sits 4 mm below z=0; coplanar flat things are stacked in creation order; kit decals and door frames stand proud; `lint` flags any two different-looking surfaces left in one plane (walls, slopes, equal tops, parts of one mesh, things that come to rest level with another), with the spot circled on sheets |
| depth shimmer on far detail | camera clip planes are fitted to the scene every frame (smoothed) |
| smears across teleports and cuts | instant jumps and forgotten cuts are keyed as hard steps |
| flicker | light and glow shimmer is band-limited below 4 Hz, low-passed again at bake time, and every render ends with a measured flicker check |
| clipping | props are solid unless created with `solid=False`; walks route around furniture; hands rest *on* table tops; `lint` flags who passes through what, when, where and from which line of the scene, and circles the spot in magenta on the contact sheet — the agent then fixes it or declares it intended |
| sliding or sinking feet | gaits pin the stance foot by IK; in any pose a sole that would pass through the floor is held on it; a walk asked to go too fast becomes a run |
| joints bending the wrong way | elbows and knees are clamped to 0–150°, spine and neck to human ranges |
| hands turned the wrong way | wrists are clamped to a wrist's range (±90° forearm twist, 75° bend); a palm on a surface faces down on both sides, measured on each body; the audit checks it |
| stiff, splayed hands | fingers have their own joints: relaxed by default, fists for punches and runs, closed around held props, flat on a table |
| hair that floats or bulges | hair is a shell grown from the head's own scalp, so it follows the skull whatever the build |
| motion pops | actions are C1 curves through their key poses; the motion audit measures it |
| labels off-screen, camera under the floor | labels are clamped; the preflight warns |

[`tests/safeguards.py`](tests/safeguards.py) stages all of these on purpose.

`python -m umbra physics scene.py` goes further than the flags: it poses every moving mesh (people, rigged animals,
imported models, vehicles, props) 10 times a second and measures, per pair, the deepest penetration, how far anything
is under the ground, what floats above its support and how far hands are from what they hold - a table with the worst
value and its moment for each pair, limits of 1.5 / 1.5 / 2 / 3 cm, and a non-zero exit code while anything is over.
`allow()` and `solid=False` do not silence it.

## How it works

```
scene.py ──► umbra (Python, inside Blender) ──► EEVEE on the GPU ──► frames ──► ffmpeg ──► mp4
   │              │
   │              ├─ every value is a Track: set / to / fn + additive layers (shake, flicker, gait…)
   │              ├─ tracks are sampled per frame and baked to f-curves; particles and IK are closed-form
   │              └─ a second transparent "overlay" scene carries all 2D text and is composited on top
   └─ declarative: absolute times, any order, everything chainable
```

- Rendering is real-time rasterisation (EEVEE), not path tracing: 32 samples per 1080p frame with soft shadows,
  screen-space GI, depth of field and motion blur. `render -j N` runs N Blender processes side by side.
- `python -m umbra blend scene.py` exports an ordinary `.blend` if you want to keep working by hand.
- Outlines in the `blueprint` look are real geometry pushed out in the vertex shader, so they stay a
  constant width in pixels at any distance or zoom.

## Qualities

One flag, `-q`, on `render`, `sheet` and `still`. Measured on an RTX 3070 with a 24-thread CPU, on
`scenes/11_one_minute.py` (60 s, 1800 frames, 8 people, 3 shadow-casting lights), start of the command to finished mp4:

| `-q` | what draws it | one minute of film | two hours of film |
|---|---|---|---|
| `preview` | umbra's real-time renderer, no lighting, 960×540 | 13–15 s | about 10 min (estimated, see below) |
| `normal` (default) | umbra's real-time renderer, 9 geometry samples per pixel, NVENC | 25–28 s | about 50 min (projected) |
| `premium` | Blender EEVEE, 4 samples, Vulkan, 3 jobs | 5 min 54 s | about 12 h (projected) |
| `ultra` | Blender EEVEE, 32 samples, Vulkan, 2 jobs | not timed on this film; 25 min 04 s with the older OpenGL settings | about 40–50 h (projected) |

- `preview` is for one question: does the film move as written? Every surface is drawn in its own colour under a
  headlight, silhouettes and text as they are; no lights, shadows, reflections, blur or glow, and none of the
  staging checks. A frame takes about 2 ms to draw; what limits it is posing the film on the CPU (about 35 frames a
  second per worker process) and the 5–6 s it takes to start Blender and build the scene, so a one-minute film
  comes out about 100 times faster than `ultra`; a long one should approach 300 times (estimated from the per-frame rates, not timed).
- `normal` is the picture described under [Real-time renderer](#real-time-renderer).
- `premium` and `ultra` are EEVEE: bounced light, its own reflections and shadows. EEVEE has a cost per frame that
  no setting removes (about 0.15 s per job on this machine: evaluating the scene three times for motion blur,
  reading the frame back, compositing, writing it), so 4 samples is about four times quicker than 32 and no fewer
  samples would be quicker still. Its edges are rougher than `ultra`'s; `--set samples=12` gives a cleaner picture
  for about 40 % more time.
- `tools/speed_tiers.py` renders a film at any list of settings, times each and puts a card with the numbers in front
  of each video; `tools/compare_videos.py` gives PSNR / SSIM between two of them.
- `--set key=value` overrides one setting for one render: `samples scale shadow_rays shadow_steps shadow_pool gi_res
  gi_rays gi_steps rt_res motion_blur rt` for EEVEE, `live_ss live_mask live_taps live_shstep live_glow_post` for
  the real-time renderer.

## EEVEE render speed

Measured on an RTX 3070, `03_dinner_date` at 1080p and 32 samples (11 people, 14 lights), quiet GPU:

| | before | now |
|---|---|---|
| one frame, one process | 1.05 s | 0.60 s |
| 90 frames with `-j 2`, start to finished mp4 | 98 s | 60 s |
| time before the first frame | 25 s | 10 s |
| contact sheet (12 tiles), GPU shared with another render | 25 s | 14 s |
| `lint` | 24 s | 11 s |

Where it went, in order of size:

- **Shadows drawn once per frame.** Blender marks every material as a possible see-through shadow caster, and EEVEE
  then redraws the shadow maps for every sample of every frame. When no shadow caster in the film is ever less than
  opaque, umbra asks for solid shadows instead. Films with fading casters, debris or glass that casts shadows keep
  the old behaviour, and `solid_shadows = False` on the Scene class forces it. Scenes with no shadow-casting light
  (blueprint, paper) switch the shadow system off.
- **The overlay is rendered when it changes.** The 2D layer is a second scene; for most of a film it holds nothing
  but the vignette, so its picture is kept and reused until something in it moves.
- **Nothing is rebuilt between frames.** Blender keeps the evaluated scene and its GPU geometry from frame to frame.
- **Scene build.** Body normals are computed in one vectorised pass (23 s → 4.6 s for the dinner scene), the
  clipping check runs once next to the frame jobs instead of inside each, and the jobs no longer wait for a
  separate Blender run that only reads the film's length.
- **Frames and encode.** Frames are written as uncompressed TIFF (the same pixels as PNG, cheaper to write) and
  fed to ffmpeg while the jobs are still rendering.

What it costs in picture: against the previous code rendering the same frames in film order (6 to 12 frames per
film), four of the eleven gallery films come out bit-identical, five differ by one level of 255 on under 0.003 % of
pixels (EEVEE's own run-to-run noise), and the two with the most shadowed geometry (`03_dinner_date`,
`04_crime_scene`) differ by up to 3 levels on 0.3 % of pixels, along shadow edges. `tools/frame_diff.py` measures this for any two renders;
`render --safe` is the old path.

Two things came out of measuring that:

- What Blender draws for a frame depends slightly on the frame the same process rendered just before it (the
  motion-blurred edges of fast things), and the flicker limiter and near-plane smoothing used to run per job. So
  the first frames of each job, and of every `--range`, did not match a one-job render. Each job now renders and
  discards the frame before its chunk and filters over the whole film: a frame comes out the same for any `-j`,
  any `--range` and any re-render.
- More jobs is not more speed on one GPU. A job holds about 1.6 GB of video memory; 4 jobs on a card with 4.8 GB
  free took five times as long as 2. `render` cuts `-j` to what fits, and a frame file that was cut short on disk
  is rendered again before the encode.

The rest is the samples: about 11 ms each. Measured later on the one-minute film: the Vulkan backend with two jobs
is 1.25 times quicker than OpenGL with two at the same 32 samples (up to 7 levels of difference on 0.3 % of pixels),
so `premium` and `ultra` use it (`--gpu-backend opengl` to go back); a third job only pays at 12 samples or fewer,
and a fourth pages video memory on an 8 GB card. One shadow ray per sample instead of two changes no pixel by more
than 2 levels of 255, and the shadow page pool is 256 MB instead of 512 MB (a warning says so if a scene needs more).

## Real-time renderer

`-q normal` and `-q preview` draw the film with umbra's own real-time renderer instead of EEVEE. The first
measurements, on the gallery films at 16 samples per pixel (RTX 3070, quiet), 1080p, 30 fps:

| film | start to finished mp4 |
|---|---|
| the eleven gallery films, one after another | 171 s in total |
| a typical 20 s film (`03_dinner_date`, 600 frames) | 16.6 s, of which 14 ms per frame is drawing |
| quickest / slowest 20 s film | 12.3 s (`10_orbit`) / 24.4 s (`09_penalty`, 11 s of it building the crowd) |

The EEVEE render of `03_dinner_date` runs at 0.55–0.60 s per frame, about 5.5 minutes for the film, so this is
roughly 20 times quicker end to end. Per frame it is about 40 times quicker; the rest is fixed cost (starting Blender,
building the scene) that a 20 s film cannot amortise.

How it works:

- The bake is kept as arrays instead of f-curves. A few CPU-only processes (6 for `normal`, up to 16 for `preview`)
  bake the film in 40-frame chunks while one process draws them in order and pipes the frames to a single encoder.
- The whole scene is one vertex buffer and one table of per-object values per frame (transform, colour, glow,
  bones for the people), so a frame is a few dozen draw calls whatever the scene holds.
- Geometry is rasterised at 3x3 samples per pixel (`--ss 4` for 4x4, `--ss 2` for 2x2) into a small G-buffer; one pass groups each pixel's samples into
  surfaces and lights each surface once. Soft shadows and ambient occlusion are computed at half resolution and
  filtered back up across each surface. Then see-through things, reflections on glossy surfaces, depth of field,
  motion blur, bloom, lens fringe, the 2D overlay, grain.
- Frames leave the GPU as NV12 and are encoded by NVENC when it is there (x264 otherwise, `--x264`).

What it is not: the EEVEE picture. It follows the same materials, lights, units and post chain, and
`out/compare/` side-by-sides of the gallery are close, but it has no bounced light, its soft shadows, occlusion,
blur and reflections are its own approximations, and at most 40 lights are lit per frame (4 spot and 2 point
lights of them with shadows). It draws what umbra built: `on_frame` hooks that edit Blender data and anything
animated by a Blender modifier are ignored. Tested on Blender 5.2 with an NVIDIA card only.

## CLI

```
python -m umbra sheet  scene.py [-n 12] [-t T ...] [--range T0 T1] [--cols 4] [--scale 0.25]
python -m umbra still  scene.py -t T [-t T ...] [-q preview|normal|premium|ultra] [--cam X,Y,Z --look X,Y,Z [--lens N]]
python -m umbra render scene.py [-q preview|normal|premium|ultra] [--range T0 T1] [-j N] [--set key=value] [--no-check]
                                [--ss 2|3|4] [--x264 [fast|slow]]            # real-time renderer (preview, normal)
                                [--resume] [--nvenc] [--safe] [--gpu-backend opengl|vulkan]   # EEVEE (premium, ultra)
python -m umbra lint   scene.py        # build + every check, no rendering, no GPU
python -m umbra physics scene.py [--fps 10] [--stills]   # contact + collision measured on the posed meshes; exit 2 if over a limit
python -m umbra blend  scene.py
python -m umbra api    [word] [--scene scene.py]   # signatures, docstrings and every name you can pass (also in docs/API.md)
python -m umbra view   TARGET [key=value ...] [--fit M] [--look noir]   # one kit prop, model file or FILE.py:FUNCTION alone
                       [--tile side] [--zoom PART] [--expect length=M ...] [--against PICTURE --side side|top|front]
python -m umbra trace  picture.png --length M [--flip] [--box ...] [--profile N]   # outline / stations in metres
python -m umbra inspect model.glb      # what is inside a model file: size, units, parts, clips (no GPU)
python -m umbra check  video.mp4       # flicker meter
python -m umbra doctor
```

## Layout

```
umbra/        the framework (scene, camera, people, kit, fx, overlay, looks, materials, CLI)
scenes/       example films — start from 00_hello.py; refs/ holds reference pictures (public domain)
tests/        scenes that exercise the safeguards, the motion audit, models, props and mechanisms; errors.py checks the messages
AGENTS.md     the one-page guide for agents (and humans)
docs/API.md   every public method with its signature (generated by `python -m umbra api`)
tools/        asset builder; frame_diff.py compares two renders pixel by pixel
```

## Licence

MIT. Bundled fonts (Barlow, Barlow Condensed, IBM Plex Mono, DM Serif Display) are under the SIL Open Font
License; see `umbra/fonts`.
The bodies in `umbra/assets` are derived from Blender Studio's
[Human Base Meshes](https://www.blender.org/download/demo-files/#assets) bundle (CC0); `tools/build_body_assets.py`
rebuilds them from the original file.
