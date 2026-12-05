# umbra — agent guide

You write one Python file with a `Scene` subclass; `umbra` builds it in Blender (headless, on the GPU) and renders
an mp4. No Blender knowledge needed.

## Loop (do exactly this)

```bash
python -m umbra lint   scenes/my_scene.py          # 0. build + all checks, no rendering, no GPU (10-20 s). Fix the flags.
python -m umbra physics scenes/my_scene.py         # 0b. contact + collision MEASURED on the posed meshes (10-90 s, no GPU). Must
                                                   #     say "0 over the limit" before a final render - see Physical integrity.
python -m umbra render scenes/my_scene.py -q preview   # 0c. the WHOLE film in seconds (no lighting, 960x540) ->
                                                   #     out/my_scene_preview.mp4. Is the staging and the motion right?
python -m umbra sheet  scenes/my_scene.py          # 1. ONE image: 12 timestamped frames across the film. Look at it.
python -m umbra sheet  scenes/my_scene.py -t 4.2 -t 4.4 -t 4.6 -t 4.8 --cols 4   # zoom in on a moment / fast event
python -m umbra still  scenes/my_scene.py -t 6.5    # 2. one full-size frame (text legibility, detail)
python -m umbra still  scenes/my_scene.py -t 6.5 --cam 2,-3,1.6 --look 0,0,1   # the same moment from an inspection camera
                                                    #    (sheet too; --lens, --ortho W; the scene file is not touched)
python -m umbra render scenes/my_scene.py           # 3. the 1080p mp4 -> out/my_scene.mp4  (quality normal: about half a
                                                    #    minute per minute of film)
python -m umbra render scenes/my_scene.py --range 8 11   # render a span only
python -m umbra render scenes/my_scene.py -q premium     # only when asked for: Blender's EEVEE lighting, ~6 min per minute
python -m umbra render scenes/my_scene.py -q ultra       # only when asked for: the most detailed picture, ~20-25 min per minute
python -m umbra api trail                           # exact signature + docstring of anything (no Blender needed)
python -m umbra api red | noir | kind | anchor | pose | wave   # every name you can pass: colours, eases, looks + fields,
                                                    #    materials, poses, acts, walk styles, kinds, anchors, helpers
python -m umbra view car                            # ONE thing on its own: side/front/back/top + two 3/4 views, dimension
python -m umbra view model.glb --fit 1.2            #    lines, triangles, anchors, parts, which way +Y is. Also FILE.py:FUNCTION k=v
python -m umbra view props.py:plane --expect length=7.25 span=10.67 height=2.2   # real sizes -> OK / MISMATCH (2 %)
python -m umbra view props.py:plane --against refs/plane.png --side side --box X0,Y0,X1,Y1   # silhouette vs picture:
                                                    #    overlap % + WHERE it differs (--side top|front too; --facing left)
python -m umbra view props.py:plane --zoom nose,1.5  # close-up (part, anchor[,half size] or box); --tile side = one view big
python -m umbra trace refs/plane.png --length 7.25 --flip [--profile 20]   # picture -> outline or stations in metres
python -m umbra inspect models/truck.glb            # what is inside a model file: size, parts, clips, a paste line (no GPU)
python -m umbra check out/my_scene.mp4              # flicker meter for a finished video (render runs it for you)
```

Run from the repo root (`No module named umbra` elsewhere: `pip install -e .` once in the repo, then any folder works).

Four qualities, one flag (`-q`, on `render`, `sheet` and `still`): `preview` to see that the film moves as written,
`normal` (the default) to deliver, `premium` and `ultra` only when the user asks for them. `sheet` takes 5-15 s:
iterate there and on `-q preview`, never on full renders. Short events (a flash, a hit) fall between the 12
default samples — pass their times with `-t`. Text is too small to judge on a sheet: use `still`, or
`sheet --scale 0.5 --cols 3`. Errors print a normal traceback pointing at your scene file; `warning:` lines are
preflight notes (see Safeguards); a wrong name or point says which call and lists the options. `s.log(x)` prints
values while building. Full signature and name list: `docs/API.md`.
Every pose is pictured in `docs/media/poses.jpg`.

## Skeleton

```python
from umbra import *

class Heist(Scene):
    look = "noir"          # noir | clay | blueprint | dusk | paper   (or NOIR.but(bg="#10141c", key=1.5))
    duration = 20          # seconds, 30 fps, 1920x1080

    def build(s):
        s.box((4, .2, 2.6), at=(0, 2, 0))                       # props: metres, Z up, +Y is "forward"
        thief = s.person(at=(3, -2), color=RED)                 # silhouette figure
        thief.walk((0.5, 0.8), t=1, dur=3).pose("crouch", t=4.2)
        s.cam.set(pos=(6, -7, 5), look=(0, 0, 1), lens=45)      # camera
        s.cam.orbit(20, t=0, dur=20)
        s.label(thief.anchor("above"), "Suspect", t=2, out=7)   # words
```

Everything is declared up front with absolute times: `t` = start (s), `dur` = length, `out` = when it starts to
leave. Calls can be in any order. Every method returns the node, so chain them.

## Conventions (read once)

- Metres, seconds, degrees. Z up. Things face **+Y**. Screen-left/right flip if you shoot toward −Y.
- `rot=(pitch_x, roll_y, yaw_z)`; a single number is yaw. Yaw and `orbit` are **counter-clockwise seen from above**
  (heading 0 faces +Y, 90 faces −X, −90 faces +X, 180 faces −Y). Positive pitch tips +Z toward −Y… if unsure, use
  `face=(x, y)` / `turn_to` / `aim=` instead of angles.
- `at` is where a prop/person stands **on the ground** (base centre); a 3-tuple lifts it. Exceptions: `s.sphere`
  and `Mesh.box`/`Mesh.sphere` are **centred** on `at`.
- With `parent=node`, `at`/`rot`/`aim` are in the parent's local space (a `s.group(at=...)` is a pivot/hinge).
- `.anchor("name")` / `.anchor((x, y, z))` → a function `t → world point` (the tuple is a local offset). Pass it
  anywhere a target is accepted: labels, `look=`, `reach`, `look_at`, fx `at=`, `trail`, `cable`, `attach`, `aim`.
  A target may also be a Node, a fixed point, or **any function `t → (x, y, z)` you write** (e.g. the midpoint of
  two moving things). `node.world(t)` works at build time too.
- Widths of `path`/`trail`/`ring` are world metres (wide shots need bigger numbers); `dash=N` is the **number**
  of dashes; outline (`ink`) width is constant pixels. Text sizes are px on a 1080-tall canvas.
- `glow` multiplies brightness of unlit things (1 = exact colour, 0 = black, >1 blooms).
- Light `power` is watts at people scale: lamp 200–600, headlight 900–1800, floodlight 30 m away 10–25 kW,
  pad lights 70 m away ~90 kW, impact flash 2–5 kW. Each silhouette pools 60 W of its own colour on the floor
  (`light=` to change, 0 to switch off; dim it for white figures next to a wall).

## Art direction rules (these make it look expensive)

- Default canvas is `#151515`. Scenery stays grey; **colour is reserved for the subjects** (people, the one
  object that matters, trails, fire). Two accent colours max per shot (set `accent=` in the look).
- People are flat glowing silhouettes (`WHITE RED BLUE GREY AMBER GREEN TEAL ...`). Extras are dim (`"#5a5a5a"`).
- Move the camera slowly and continuously (`orbit`, `push`, `to`); change angle with hard `cut`s; `shake` on
  impacts. One idea per shot.
- Text: small, sparse, functional — `label`, `stamp`, `caption`, `counter`. **No headline + eyebrow stacks,
  no title cards unless asked, no emoji, nothing centred for decoration.** If a shot reads without text, use none.
- Fill the frame with the subject; check the sheet for empty or cluttered frames and fix the camera
  (`s.cam.frame([...])` fits a set of things in view).

## Looks

| look | what it is | defaults worth knowing |
|---|---|---|
| `noir` | dark stage, low key, glowing silhouettes that pool their colour on the floor | bg `#151515`, ground `#232323`, key 1.3, ambient 0.04, fade (14, 34), dof f/2.8 |
| `clay` | pale clay diorama, tilt-shift blur, red silhouettes with a red pool | bg `#d2d2d0`, key 2.5, ambient 0.4, fade (30, 70), dof f/1.2, miniature 1 |
| `blueprint` | unlit dark fills + thin constant-width outlines, no ground | prop `#272727`, ink 1.15 px, no lights |
| `dusk` | low orange sun, blue ambient, long shadows | bg `#1a1d2b`, key 2.4 from (−110°, 14°), fade (40, 120) |
| `paper` | flat off-white infographic with dark outlines | bg `#efece4`, person `#1c1c1c`, no lights |

Tweak with `LOOK.but(...)`: `bg ground fade=(r0, r1) fog=(start, end, max) ambient ambient_power key key_color
key_dir=(azimuth, elevation) key_rel key_soft fill prop mat person person_light ink ink_color ink_width glow
glow_size dof miniature vignette grain aberration motion_blur exposure text text_dim accent`.

- `fade`: radius (from the origin) where the world dissolves into `bg`. **Big exteriors: raise it** (e.g. (900, 1500))
  and add `fog` for distance haze. Night exterior: `key=0.8, key_color="#8fa6ff"`.
- `key_dir` azimuth is relative to the first camera angle (0 = from the camera, −90 = camera-left, 180 = backlight)
  unless `key_rel=False` (then world: 0 = from +Y, 90 = from +X). Glossy ground mirrors the key: move it if you
  see a hot blob.
- `miniature` (0–1) widens the aperture with distance so far shots still blur (tilt-shift). `fstop` in the camera
  is a real f-number: lower = blurrier.
- Class attr `ground = False` removes the floor (space, sea, sky). `s.sky(horizon, top=, glow=)` adds a gradient sky (`glow` = a colour, or a number: the horizon colour that many times brighter).
  Over a floor, keep `horizon` equal to the look's `bg` and lighten `top` instead: a horizon lighter than `bg`
  outlines the square edge of the floor against the sky.

## Geometry

Anything with a curved or characteristic shape (vehicles, aircraft, boats, bottles, instruments, animals) is built
with the **shaped operators** of `Mesh`, not from boxes. `python -m umbra api body` (wing, slab, Surface...) gives every
option; `tests/shapes.py` has one of each (`view tests/shapes.py:jet`, `:hatchback`, `:tower`). A real thing: see
**Modelling a real object**.

```python
m = Mesh()
m.body([(-3.3, .14, .34, 1.3), dict(at=0, w=1.15, h=1.2, z=1.2, shape="round"), (3.1, .6, .4, 1.2)], nose=.3)
    # skin through sections (at, w, h, z[, shape]) along +Y (nose = largest at): fuselages, car bodies, boilers, fish.
    # shape "ellipse" | "round" | "box" | "diamond" | power; top= / bottom= per half; sharp=True; floor= / ceil= clip
    # flat; nose= / tail= domes; axis="z" stands it up (bottles)
m.wing((.25, 1.55, .6), span=5, chord=1.6, tip_chord=1.07, dihedral=7, mirror=True)    # NACA airfoil; root = LEADING
    # edge, chord runs back along -Y, span out +X; sweep= twist= thickness=; vertical=True: fins, rudders, keels,
    # prop blades; sections=[(span_pos, chord, le_y, z), ...] for a cranked planform
m.hull(6, 2.1, .9, .35, stern="round")      # length beam depth draught; z=0 of `at` is the WATERLINE; bow= fullness=
m.slab(side_outline, 1.7, bulge=.12)        # a side view (y, z) given its width across x, centred; axis="y" front view,
                                            # "z" plan; bevel= round= bulge= soften the edges; holes=
m.lathe([(0, 0), (.33, 0, "corner"), (.35, .55), (.12, 1.25, "corner"), (0, 1.25)], curve=True)   # smooth spline
                                            # through the points, up +Z; rot=(-90, 0, 0) points it along +Y (a spinner)
m.extrude(plan_outline, .05, round=.02)     # plan pushed up +Z with rounded (round=) / chamfered (bevel=) rims
m.panel([(0, .8, .3), (0, -1, .3), (0, .8, 2.4)], billow=.14)   # sail, awning, flag, tarp: 3-4 corners, bellied
m.sweep(profile2d, path3d, closed=False)    # a section along a path, mitred: trim, rails, bumpers, cornices; scale=fn
m.lattice([leg0, leg1, leg2, leg3], bays=14, pattern="x")   # bracing between curved / tapering chords: towers, jibs
m.wheel(.31, .19, kind="car")               # CENTRED on at, axle along x, outer face +x (left wheels: rot=180);
                                            # "car" (sidewall, dished rim) "rail" (flange, spokes=, crank=) "wire"
```

2D helpers (plain lists of tuples, feed any operator): `curve(pts, closed=True)` smooth curve through the points
(`(x, y, "corner")` stays sharp) · `fillet(pts, r)` round corners · `arc_pts(c, r, a0, a1, n)` · `mirror_pts(half, "x")`
whole outline from one half · `notch(outline, centre, r)` wheel arch · `rounded_rect(cx, cy, w, h, r)`.

**Join parts on the surface, paint on the skin.** `sk = m.skin()` right after a body / lathe / hull / wing
(`m.skin(-2)` the one before) measures and paints in the shape's own stations (`at`) and heights:

```python
sk = m.skin()
x, y, z = sk.point(1.55, height=.67, side=1)    # ON the skin; or angle=deg (90 = top) / across=x; out=-.01 sinks a root
sk.top(2.0); sk.side(2.0, height=1.1); sk.width(2.0); sk.height(2.0); sk.normal(2.0, angle=90); sk.range()
sk.row(3, -.1, 1.2, height=1.6, size=(.5, .3), side=0, paint=GLASS)   # n rounded windows, centres from at=a to b
sk.band(1.2, 2.1, 1.53, None, side=0, paint=GLASS)                      # stations a..b, heights lo..hi (None = edge)
sk.patch(fillet(door_pts, .05), side=-1, paint=RED); sk.line(door_pts, .015, closed=True, paint="#222")
m.decal(rounded_rect(.6, .64, .32, .14), view="+y", paint="#fff", emit=1)   # projected decal, any faces (slabs)
k = m.mark(); m.cyl(...); m.paint_where(lambda x, y, z: z < .3, DARK, since=k)   # recolour whole faces by position
```

- `body`, `wing`, `slab`, `hull`... exist only as **Mesh methods** (`Mesh().body(...)`): a bare `body(...)` is a
  NameError, and `umbra.body` / `from umbra import body` is the module of the human figures, not the operator.
- Decals paint only faces that exist when called (add them before parts that must stay clean, or `since=m.mark()`) and
  hover 3.5 mm (+2.5 mm per overlapping decal) off the faces, so they never flicker (a part laid on the skin over
  one hides it). `paint_where` colours whole faces: its edge follows the mesh - crisp shapes are skin decals.
- Angles (`by="angle"`) run round the section centre; on a body with `floor=` / `ceil=` round the middle of what is
  drawn, so angle bands stay clean there too. `band(a, b, by="angle")` with no bounds wraps all the way round.

Primitives, for things that ARE boxes, cylinders and rods. One-liners (return a Node): `s.box(size, at)` `s.cyl(r, h,
at)` `s.sphere(r, at)` `s.plane(size, at)` `s.extrude(pts2d, h, at)` `s.lathe([(radius, z), ...], at)` `s.rock(r, at,
seed)`. On a Mesh (then `s.add(mesh, ...)` → **one** object):

```python
m.box((2, 1, .1), at=(0, 0, .75))            # centred on `at` (bottom=True to sit on it); full widths; bevel=0.03
m.cyl(.05, .75, at=(.9, .4, 0))              # cyl/cone/extrude/lathe: base at `at`, along +Z (centered=True, r2= top);
                                             # capsule(r0, r1, len) hangs DOWN from `at`
m.sphere(.3, at=(0, 0, 1), scale=(1, 1, .5), seg=24); m.tube([(0,0,0), (1,0,1), (2,0,1)], r=.03, r_end=.01)
m.loft([ring0, ring1, ...]); m.terrain(size, res, height=lambda x, y: ...); m.array(part, 5, step=(.4, 0, 0))
m.truss((0,0,0), (0,0,15), width=1.6)        # straight lattice beam a -> b (curved / tapering: lattice above)
m.torus(.5, .05, arc=90)                     # centred, round +Z;  arc / wedge / frame: base on `at`
m.arc(r, angle, width, h); m.wedge((w, d, h)); m.prism(pts2d, length, axis="x"); m.frame((w, h), bar=.06)
m.pipe(points, r, bend=.2); m.poly(verts, faces); m.mirror("x")
m.radial(part, 6, r=.1); m.size(); m.bounds()  # n copies round z; (x, y, z) extent; (lo, hi) corners
gate = s.add(m, at=(0, 3, 0), rot=30, color="#777", mat="clay")
```

Primitive kwargs: `rot=`, `paint="#hex"` (per-part colour), `emit=1` (that part glows; `normal`/`preview` treat
emit as on/off at 0.5, EEVEE as a strength - set brightness with the node's `glow=`).
`s.add(mesh, at, rot, scale, color, mat, parent, alpha, glow, shadow=True|False, ink=True|False)`.
Materials: `clay` (lit, default) `satin` `gloss` `metal` `glass` `water` · `flat` (unlit, glows — subjects) ·
`fill` (unlit, no glow). Model files (`.glb` …): see **Imported models**.

## Modelling a real object

1. **Facts.** Real dimensions (maker, spec sheet, Wikipedia) and a side elevation plus a top or front view - best a
   3-view drawing or silhouette on a plain background (Wikimedia Commons "<name> 3-view"; public domain / CC0). Fetch it next to the scene:
   `curl -L -A "umbra" -o scenes/refs/x.png "https://commons.wikimedia.org/wiki/Special:FilePath/<File_name.png>"`
   (an SVG: add `?width=1600`). Write the dimensions and the source into the prop: `node.expect(length=, span=,
   height=, src="...")` - `lint` then warns `size?` whenever the model drifts.
2. **Trace, don't eyeball.** `python -m umbra trace x.png --box X0,Y0,X1,Y1 --length L` (or `--scale x0,y0,x1,y1=M`
   between the ends of a printed dimension arrow) prints the outline in metres; `--profile 20` prints (station, bottom,
   top) per station for `body()` - from a side view heights, from a top view (`--vertical` if it stands up) widths.
   `--flip` when the front points left. Pixel coordinates: Read the picture, then refine with the printed `subject px`
   box. Heights start at the bottom of what was traced (after `--ground ROW`, add that row's height above the ground).
   LOOK at `out/trace_<name>.jpg`, and compare the printed aspect with the real one: a different aspect means a bad
   crop, a stretched scan or a dimension measured from elsewhere (a tilted ground line) - find out which.
3. **Big masses first**, one operator per real part, numbers from the trace: fuselage / car body / hull = `body` or
   `slab`/`hull`; wings, fins, blades = `wing`; turned parts = `lathe(curve=True)`; a traced flat part (a fin, a
   bracket) = `slab(outline)`. Attach each part ON the other's surface with `sk.point(...)` (a wing root at the belly,
   a mast on the deck), never at a guessed z.
4. **Compare.** `view ... --expect ...` until every line is OK, then `--against` for the side AND the top (or front):
   aim for 90 %+ overlap; fix the first `where` line (the largest difference), rerun, repeat. The top / front check is
   NOT optional (a side trace alone gives bloated plans): no such drawing -> `view --tile top` / `front` against a photo by eye, widths against the published width / track.
5. **Then details**: skin decals (glass, doors, stripes), `sweep` trim, `wheel(kind=)`; check with `view --zoom`.
6. **Budget**: `view`'s `triangles` line (heaviest parts listed); a prop rarely needs over 20-50 k: lower `seg=` /
   `rings=` (body), `steps=` / `n=` (wing), `seg=` (lathe, wheel), `bays=` (lattice).
7. **In the film**: `still` it in the scene's look. **Big things (> ~10 m) need `look = NOIR.but(fade=(60, 120))`
   or more** - the default fade (14, 34) dissolves everything beyond 14 m from the origin into the background.
   **Small things (< ~2 m) need `NOIR.but(dof=None)`** (or a high f-number): the default f/2.8 blurs a 1 m object.

```python
# Piper PA-28 Warrior (scenes/12_model_from_reference.py, reference scenes/refs/pa28_warrior.png, public domain):
#   trace scenes/refs/pa28_warrior.png --box 270,1812,1405,2275 --ground 2180 --scale 269,1794,1400,1794=7.254 \
#         --flip --profile 20          (the 23' 9.6" arrow's ends = the scale)
FUSELAGE = [(-3.30, .14, .64, .98), (-2.0, .68, .39, 1.19), (0.0, 1.15, .14, 1.33), (.95, 1.18, .10, 1.44),
            (2.10, 1.10, .13, 1.01), (3.15, .62, .45, .88)]          # (at, width from the top view, bottom, top)
m = Mesh()
m.body([dict(at=a, w=w, h=t - b, z=.5 + (b + t) / 2, shape="round") for a, w, b, t in FUSELAGE], rings=40)
sk = m.skin()
sk.band(1.2, 2.08, 1.53, None, side=0, paint=GLASS)                          # windscreen
root = sk.point(1.55, height=.67, side=1)                                    # wing root ON the belly
m.wing((.25, 1.55, root[2]), sections=[(0, 1.6, 0, 0), (2.4, 1.6, 0, .29), (4.99, 1.07, -.22, .61)], mirror=True)
m.slab([(y, .5 + z) for y, z in FIN_TRACED], .1, round=.03)                 # the fin: the traced outline itself
plane = s.add(m, color="#e8e6e0").expect(length=7.25, span=10.67, src="Piper POH 1976")
# view ...:warrior --against scenes/refs/pa28_warrior.png --side side --box 270,1812,1405,2275   -> 90 %
# view ...:warrior --against ... --side top --rotate 90 --box 60,195,1240,1850                   -> 87 %
```

Pitfalls the tools' authors hit:
- A sheet with several views or dimension lines: always `--box` (trace and `--against`). With `--rotate`, `--box` is in
  the TURNED picture's pixels (turning 90: original (x, y) -> (y, W - x)). A box edge or `--ground` cut across a line
  drawing's outline can leave it open and unfilled (the check image shows only lines tinted): move the cut.
- Light grey dimension / extension lines touching the subject get traced as spikes: tighten `--box`, `--ground ROW`
  (also for ground shadows under photos), or read past those stations. Read past stations where another part (a fin,
  the wing, the gear) is inside the outline: the trace sees one silhouette.
- `--against` mirrors the model when that fits better (it says so); pass `--facing left|right` if it guesses wrong.
  A `where` line may be a part the drawing leaves out (a propeller). `view` hints that a thing faces X only when it is
  mirror-symmetric front-to-back and not left-to-right; a thing reaching below its origin stands on its lowest point there.
- A photo has perspective (the near end looks bigger): prefer drawings, else a far photo with a long lens.

## Imported models

```python
# 1. python -m umbra inspect models/truck.glb  -> size in the file's units, object tree, materials, clips, a paste line
truck = s.model("models/truck.glb", at=(0, 2), rot=90, fit=4.9, fit_axis="y", ground=True, forward="-y",
                paint="tones", color="#6b6b6b")                   # 2. one umbra thing, facing +Y, on the floor
truck.part("Wheel*").roll()                  # 3. parts are Nodes, by the file's object names (a glob takes several;
                                             #    truck["Wheels"] one): spin, drive, color, hide ... A round part's
                                             #    roll() measures its own radius and axle, and turns with the distance driven
fox.play("Walk", t=8, dur=6, speed=1.4).play("Survey", t=14)      # the file's own clips
```

- `s.model(path, at, rot, scale, color, mat, name, fit, fit_axis="z", ground=False, forward="+y", paint=None, parent,
  solid, glow, alpha, shadow, ink)` returns a group Node: everything a Node does (`move follow color opacity fade_in
  hide pop_in glow rests_on allow`, `parent=`) works on the whole model, and `cam.frame`, labels, `walk()` routing,
  lint and `physics` see its real meshes. Materials, shadows and outlines are umbra's (no textures). Every call logs
  one line (`model 'truck': 2.79 x 4.87 x 2.58 m | parts: … | clips: …`) with hints when the base is off the floor
  or the size looks wrong. A relative path is tried from the current folder, then from the scene file's folder.
- `fit` = size in metres along `fit_axis` (`"z"` height, `"x"`, `"y"`, `"max"`); `scale` is a plain factor (not
  both). `forward` = where the nose points in the file (`"+y" "-y" "+x" "-x"`); glTF files are usually `"-y"` - check
  with `python -m umbra view file.glb forward=-y` (the red arrow is +Y). `ground=True` puts the lowest point and the footprint centre on `at` (default: the file's origin
  goes on `at`). `m.size` (x, y, z m) and anchors `base center top front rear left right` come after fit and forward.
- `paint`: `None` one colour · `"tones"` the file's light and dark (material × texture per face) as shades of
  `color` - scenery keeps its detail and stays grey · `"keep"` the file's own colours (the one object that matters;
  `color()` then has no effect on those faces).
- `m.clips` = {name: seconds}. `m.play(name, t, dur=None, loop=True, speed=1.0, fade=0.2)`: from `t` for `dur`, or until
  the next `play` / the end (loop), or once (`loop=False`); consecutive clips and the rest pose cross-fade over `fade`.
  Nothing moves until you play it; both renderers, lint and physics see the same pose. A clip's motion replaces the
  part's rest transform; your own `move/spin` on that part still adds on top.
- Cameras, lights and helper meshes inside the file are dropped. Importing a file again reuses its meshes.
- Limits: `ground=True` measures the rest pose - a clip may put feet a few cm lower (lint says so: lift `at`'s z).
  Clips play on the spot: move the model yourself (`move`/`follow`) at a speed that matches the stride (`speed=`).
  Rigged meshes get no outline in `blueprint`/`paper`. Shape keys and material animation are ignored.
  `x.rests_on(model)` and `person.allow(model)` cover all of the model's meshes.

## Animation (every Node: props, people, lights, groups, text)

`.move(to, t, dur, ease)` `.move_by(delta)` `.rotate(to)` `.rotate_by(delta)` `.turn_to(point, t, dur)` `.scale(to)`
`.follow(points, t, dur, ease, bank=0, orient=True, forward="y"|"z")` — smooth path, nose along it (`forward="z"` for
upright things like rockets); `ease` may be a function `u→u`; `rotate_by` afterwards takes over the heading.
`.drive(pos=fn(t), rot=fn(t), scale=fn(t))` — any motion you can compute (orbits, mechanisms, physics); pos in the
parent's space, rot in degrees; the functions run after build(), so they may read any `node.world(t)`.
Mechanisms: `.roll(r)` `.attach(target, offset)` `.aim(target, axis="+y")` `.distance(t)` `.speed(t)`, `s.cable(a, b)`
— see *Your own props and mechanisms*.
`.spin(rate_deg_s, axis)` `.shake(amp, t, dur)` `.wobble(deg, freq, axis)` `.bob(amp, freq)`
`.fall(t, floor=0 | s.ground_z, v0=(vx, vy, vz), spin=, settle=True)` → `.t_land`, `.p_land` (floor = height of the
node's origin when it rests).
`.color(c, t, dur)` `.opacity(a, t, dur)` `.fade_in(t)` `.fade_out(t)` `.show(t)` `.hide(t)` (chain:
`.hide(0).show(4).hide(9)`) `.pop_in(t)` `.pop_out(t)` `.glow(v, t, dur)` `.flicker(t, dur, lo, hi, freq)` (gentle, band-limited shimmer;
`freq` in Hz, 0.3–1.6) `.pulse(...)` `.blink(t, on, off)` (hard on/off, each phase ≥ 0.15 s)
Eases: `linear in out inout soft expo back elastic bounce spring in2 out2` or a function.

## People

```python
p = s.person(at=(x, y), color=RED, pose="stand", heading=0, face=(x, y),
             build="man|woman|slim|heavy|child", hair="short|long|bob|bun|pony|curly|afro|spiky|mohawk|bald",
             hat="tophat|fedora|cap|helmet|bobby|beanie|hood|crown|chef", outfit="dress|skirt|gown|robe|coat|backpack",
             height=1.75, light=None)      # defaults: man, short hair, 1.75 m (a child: 1.15 m). light = spill watts
                                           # (0 = off); mat="clay" = lit mannequin
```

- `p.pose(name, t, dur, mirror=False, **joints)` — a named pose replaces the whole body; joints-only
  `p.pose(t=3, head=(20, 0, 40))` adjusts the current one. Poses: `stand attention relaxed tpose arms_open sit
  sit_back sit_lean sit_table sit_floor desk drive eat crouch kneel lean_over examine lie lie_front sprawl
  arms_crossed hands_hips hands_up cheer wave point point_up reach_up phone think drink talk shrug carry push
  guard punch punch_l kick (martial) windup strike (football) dive recoil choke grab cower aim salute pray hang
  float fall run_pose dance hug toast`. Lying poses (`lie`, `sprawl`): feet toward the heading, head away from it.
- The figures are real skinned human bodies; elbows and knees are hinges clamped to 0–150°, and a sole that would
  go through the person's own floor is held on it (so `lift`, seats and crouches can't sink the feet). Wrists are
  clamped to what a wrist can do, palms on a surface always face down, and hair is grown from the head's own scalp
  (it follows the skull — no caps or bumps).
- joints (degrees, + = forward / outward / up / flexed): `hips spine head (fwd, side, twist)`, `arm_l arm_r leg_l
  leg_r (fwd, out, twist)`, `elbow_l elbow_r knee_l knee_r`, `foot_l foot_r`, `lift` (m), `grip_l grip_r` (fingers:
  0 = open flat hand, 0.28 = relaxed default, 1 = fist; fists, held props and runners close by themselves), and
  `hand_l hand_r=(x, y, z)` — hand IK target in chest space (x right, y forward, z up from the waist); add a 4th
  value `(x, y, z, surface_height)` to rest the palm flat on a surface that high above the person's floor.
- `p.sit(t, seat=0.46, pose="sit", step=0, table=None)` — seated from the start: put the person **at** the seat,
  same heading as the chair. `at`'s z is the floor their feet are on and `seat` the seat's height above THAT floor:
  in a vehicle give `at=(x, y, cab_floor_z)` (with `parent=vehicle`: in its local space) and
  `p.allow(vehicle)`; `pose="drive"` or two `reach()`es to the wheel put the hands on it. `table=0.75` lays both hands flat on a top that high (wrists above it, forearms level). Sitting down on camera: stand them 0.35 m in front of the seat and pass `step=0.35` (they hinge
  forward and back onto it). `p.stand(t, step=0.3)` leans, rises and ends clear of the seat. Both feet stay planted on the floor
  through sitting down and standing up; `pose="sit_back"` leans on whatever is behind the seat (on a stool: a slight
  balanced lean).
- **Locomotion templates** — `p.walk(to | [points], t, dur=None, style="walk")`, `p.run(...)`. Styles: `stroll walk
  march carry sneak limp trudge drunk jog run sprint`. Each foot follows a real path (pinned to the ground in stance,
  heel peel-off, swing arc) and the legs are solved by IK, so feet never slide or sink - the first step starts from
  where the figure stands and the last one brings the feet together where it stops; a walk asked to cover ground
  too fast becomes a jog/run by itself. It eases in/out, turns to face travel, **routes around furniture** (`avoid=False`
  to go straight) and sets `.t_end`. The cycle is layered on the current pose: walk from `stand`; from `carry` the
  arms stay on the load. `p.pace(style, t, dur)` = same cycle on the spot (treadmill, or riding something that moves).
- **Action templates** — `p.act(name, t, dur=None, ...)` plays a full move and returns to the previous pose
  (`.t_end` = when it finishes): `jump(height, dist) hop pick_up(target) throw punch kick wave clap cheer celebrate
  bow shrug look_around check_watch facepalm point(target) stumble flinch dance climb(height) sit_down(seat, step=0.35) stand_up(step=0.3)
  knock drink type wait`. Prefer these over hand-keyed pose sequences.
- `p.turn(point | node | degrees, t)` · `p.look_at(target, t, hold)` · `p.reach("l"|"r", target, t, hold)` · `p.release("r", t)`
- `p.gesture(kind, t, dur)`: `talk nod shake laugh tremble struggle breathe_hard wave sway type chew`
- `p.hit(t, strength)` recoil · `p.collapse(t)` · `p.hold(prop, "r", upright=True, drop=0.1)` carry a prop in a
  hand (`upright` keeps glasses, cups, trays and lanterns level whatever the arm does)
- `p.wear(mesh, part="head", at=..., color=RED)` accessory; the head part's origin is the neck base and the skull
  centre is `p.sk.head_c` above it (about 0.12 m) — or position things with `p.anchor("head")`
- anchors: `p.anchor("head|above|face|chest|hips|hand_l|hand_r|foot_l|foot_r|feet")`
- extras: `s.figure(at, pose, ...)` (frozen one-mesh statue) · `s.crowd(n, area=((x0,y0),(x1,y1)) | [points],
  face=, poses=, z=, color=, mat=)` — one frozen mesh (crowds over 12 use a light body, so hundreds are cheap); to
  make it react, build a second crowd and swap with show/hide.

## Camera (`s.cam`)

`set(pos, look, lens, fstop, focus, roll, ortho)` · `to(..., t, dur, ease)` · `cut(t, pos, look, lens)` hard cut
`frame([targets], az=-35, el=28, lens=40, t=None, over=None)` — put the camera where everything listed fits (whole
bodies in the pose they have then, props by their bounding box); `over=(t0, t1)` fits them over that span instead,
through whatever the camera does in it (an `orbit`/`push` after it) — moving things stay in frame until the next cut
`orbit(deg, t, dur, rise, zoom)` around the look point · `push(amount, t, dur)` moves the camera toward the look
point (0.3 = 30 % closer; negative pulls back)
`track(node, t)` keep aiming at it (a person: at the chest) · `follow(node, offset=(dx, dy, dz), t, dur, blend, local=False)` chase cam:
moves the camera only (pair with `look=node`); `local=True` = offset in the node's own axes
`shake(amp, t, dur)` · `handheld(amount)`. Later calls take over from earlier ones on the same property.
`look` may be a point, a Node or an anchor (then it tracks). Lens: 24–35 wide, 50 normal, 85+ compressed.
`ortho=20` = orthographic, 20 m wide (per shot: a `cut` may go from a lens to ortho and back).

## Lights

`s.light(at, color, power=200, kind="point|spot|area|sun", aim=point, angle=45, blend=0.4, shadow=True, parent=node)`
(`angle` = spot cone in degrees, `blend` 0–1 = how soft its edge is; `aim=` is a world point - on a light with a
parent use `.aim(point, axis="-z")`, and `.aim(node, axis="-z")` makes a searchlight follow something) →
`.dim(power, t, dur)` `.flicker(lo=0.86, hi=1.0, freq=0.8)` `.pulse()` `.blink()`. Things that leave the lit set go
dark — parent a light to them. Every shadow-casting light costs render time: past ~8, pass `shadow=False` on the
minor ones (kit candles already do).

## Words & 2D overlay (canvas 1920×1080 px, origin top-left)

- `s.label(target, "Text", sub=None, t, out, offset=(-150, -150), style="box|tag|line|plain", color)` — callout that
  follows a 3D target and stays inside the frame. `line` is the quietest; `tag` is a filled block. Negative offset y = above.
- `s.caption("One line.", t, out, who="NAME")` subtitle · `s.stamp("PLACE  03:45", at="bottom_left", t, out)` corner slug
- `s.text(body, at, style, t, out, enter, exit, color, size, width)` — `at`: `(x, y)` or `top_left top top_right left
  center right bottom_left bottom bottom_right`. style: `label tag caption small mono data title quote display heading`.
  enter: `fade rise drop slide wipe type letters words pop flicker cut`; exit: `fade sink wipe cut`.
- `s.counter((a, b) | fn(scene_t), "{:,.0f} m", at, t, dur, out)` · `s.clock("23:58:07", at, t, rate=1)` · `s.title(body, sub, t, out)`
- `s.line2d(a, b, t)` `s.rect(at, size)` `s.frame(at, size)` `s.dot(target)` `s.focus(target, r, t, out)` (ring that locks on)
- `s.fade_from("black", 0, 1)` `s.fade_to("black", t, dur)` `s.flash(t, strength=0.5)` `s.letterbox(0.105)`
  (captions, stamps, counters, clocks and labels move inside the bars; text is always drawn over them)

## Kit (props; all take `at`, `rot`, `color`, `mat`; `python -m umbra api <name>` for options, `view <name>` to see one)

furniture: `chair stool table(at, size=, round=, cloth=) desk(monitor=) sofa bed shelf(size, levels, boxes) crate crates
barrel plant bottle glass plate candle` · `lamp(kind="pendant|floor|desk|street|gas", power=)` (→ `.light`, `.bulb`) ·
`door` (→ `.open(t)`)
architecture: `room(size, h, walls="nw", doors=[("n", offset_from_centre, width)], windows=[...], floor=)` (leave out
walls facing the camera) · `wall(a, b, h, openings=[(centre_dist, width, bottom, top)])` `stairs` `fence(pts)`
`building(size, h, lit=0.3)` `city(blocks, block, street, heights, lit)` `road(pts, w)`
vehicles (face +Y, real proportions - each kind names its real class in `api <name>`):
`car(kind="sedan|hatch|suv|pickup|van|truck|police|taxi", lights=False)` (anchors `front rear roof center`) ·
`airliner(kind="narrow|wide|jumbo|regional", length=, span=, engines=)` in flight, origin on the fuselage axis (`nose
tail engine_l engine_r wing_l wing_r`) · `cabin(rows)` (→ `.seat(row, col)`, `.seat_h`) · `helicopter` (→ `.rotor`;
`nose cabin tail`) · `boat(kind="fishing|ship|sail", length=)` (`bow stern deck foredeck aft_deck helm masthead`;
`.deck_z`) · `train(cars)` · `rocket(h)` stands along **+Z** (`nozzle tip`; use `follow(forward="z")`)
nature: `tree(kind="round|pine|palm|bare")` `forest(n, area)` `rocks` `terrain(size, res, height=fn)`
`mountain(r, h, plateau)` (both set `s.ground_z(x, y)`) `cloud` `clouds(n, area, z)` `water(size, waves=0.5)`
`sky(horizon, glow=)` `sky_disc(at, r, color)` `stars()`

## Your own props and mechanisms

When the kit lacks something, write a function that takes `s` and returns ONE Node, like a kit prop: origin at the
base centre on the ground, front toward +Y, `at` / `rot` / `color` parameters. It can live in the scene file or in a
module next to it (`from yard_props import floodlight` works: the scene's folder is on the import path).

```python
@prop                     # optional: adds s.floodlight(...) to every Scene and lists it in `umbra api` (floodlight(s, ...) works too)
def floodlight(s, at=(0, 0), h=6, aim=(0, 0, 0), color="#ffe9c8", power=6000):
    """Lighting mast on a ballast block, head toward `aim`. Returns a tint group (.light)."""   # = its `api` entry
    g = s.group("floodlight", at=at, tint=True).face(aim)     # a group because parts are aimed / move
    s.add(Mesh().box((1.2, 1.2, .5), bottom=True).cyl(.07, h - .5, at=(0, 0, .5)), parent=g, color="#6a6a6a")
    s.add(Mesh().box((.45, .16, .34)).box((.38, .02, .27), at=(0, .085, 0), paint=color, emit=1),
          at=(0, .18, h), parent=g, color="#3a3a3a", glow=2.5).aim(aim)          # fixed point: aimed once
    g.light = s.light(at=(0, 0, h + .1), color=color, power=power, kind="spot", angle=110, parent=g).aim(aim, axis="-z")
    g.parts.update(light=g.light); g.anchors.update(top=(0, 0, h))
    return g
```

- Nothing moves relative to the rest → one `Mesh`, one `s.add` (cheapest). Something moves (a door leaf, a jib, a
  wheel) → `s.group(..., tint=True)` with the parts parented to it; name them in `g.parts` (`g["leaf"]`), put handles
  on attributes (`g.light`, a method like `g.open = lambda t: ...`) and points in `g.anchors` (→ `g.anchor("top")`).
- `tint=True`: `g.color(c)` / `g.glow(v)` reach every mesh under the group (not lights or people; a part with
  `part.inherit_color = False` keeps its own colour, faces with `paint=` always do). Move / rotate / scale / fade /
  hide / show of any group always reach its children. `@prop` refuses a name Scene already has (`box`, `lamp`...).
  Lint flags inside a `@prop` name the line that called it.
- **Mechanisms** (for anything that must stay connected while things move; no maths needed):
  - `s.cable(a, b, r=0.01, sag=0)` — rope / rod stretched between two targets (points, Nodes, anchors, functions)
    for the whole film: a crane's hoist between `trolley.anchor(...)` and `hook.anchor(...)` (then just
    `hook.move(...)` to lower it), a tow bar, a ram. `sag=0.4` hangs it. `.length(t)`. Ropes under 6 cm thick are
    not obstacles for the checks, but anything may hang from or touch one: a load whose top face the cable's end
    meets is supported. `load.hangs_from(cable)` (or `trolley.hangs_from(jib)` for a thing hung on a node) makes
    it a declared fact: lint and physics then flag the load when it is more than 2 cm from the cable's end (from the
    node's surface), and when the cable's other end touches nothing.
  - `wheel.roll(r)` — a wheel node (built with `Mesh.wheel`, its own `s.add` at the axle, parented to the vehicle)
    turns by exactly the distance it covers on the floor: eased `follow`s, turns and reversing included. `by=node`
    follows another node's travel, `by=lambda t: metres` anything else (a winch drum: `by=cable.length`).
  - `x.attach(target, offset=(0, 0, 2), t, out)` — stays at a world offset from a moving thing without being
    parented (keeps its own rotation). `x.aim(target, axis="+y"|"-z"|..., t, out, blend)` — keeps pointing at a
    moving target every frame (a fixed point aims once).
  - `node.distance(t)` (odometer, m; `signed=True` counts reversing as negative) and `node.speed(t)` (m/s), for
    your own `drive()` functions.
- Check a new prop alone first: `python -m umbra view my_props.py:floodlight h=8 --look blueprint` (six views, its
  size, anchors and parts; outlines show bad geometry), then in the film.

## FX & in-world graphics

`s.fire(at, size, t, out, dir=(0,0,1), smoke=True)` `s.smoke(at, size, t, out)` `s.explosion(at, size, t, flash=0.2)`
`s.debris(at, n, t)` `s.sparks(at, n, t, gravity=9.8)` `s.dust(at, size, t)` `s.splash(at, size, t)`
`s.rain(area, top, n, slant=(2, 0))` `s.snow(area)` `s.lightning(t, at)` (has its own flash) `s.muzzle(at, t, aim)`
— `at` may be a point, Node or anchor (emitters ride on moving things; `inherit=` 0–1 = how much of the emitter's
velocity particles keep). `s.particles(n, at, t, dur, life, vel, spread, gravity, drag, size, grow, color, color_end,
shape, loop, ...)` is the generic emitter.
graphics: `s.path(points, width, color, t, dur, dash, flat=False, closed=False, smooth=False)` (line that draws on;
`t=None` = already drawn; `flat=True` lies on the ground) · `s.trail(node, t0, t1, width, color, tail=)` (route behind
a mover) · `s.arrow(points, t)` · `s.ring(at, r, t, repeat=3)` · `s.zone(pts | ((x, y), r), alpha)` ·
`s.beam(at, aim, length, angle, parent=)` · `s.marker(at, t)` · `s.grid(size, step)`

## Safeguards (automatic — you don't have to think about these)

- **Normals**: every mesh is cleaned on build — degenerate faces dropped, closed shells re-wound outward.
- **Z-fighting**: the stage floor sits 4 mm below z=0; flat things sharing a plane (decals, rugs, markings, slabs)
  are stacked a few mm apart in creation order; kit decals (windows, lights) and door frames are proud of their walls.
  What that cannot fix is flagged by `lint` / `sheet` / `render`, like clipping, and circled in magenta on sheets:
  `z-fighting? 'poster' (line 12) and 'wall' (line 10) lie in the same plane, overlapping by 0.96 m2 near (-1.5, 2.9, 1.6)`.
  It means two surfaces that look different sit in one plane (within 1.5 mm) and overlap: a sheet pressed flat on a
  wall, a panel flush with it, two tops of equal height, two parts of one `Mesh` painted differently, or a thing that
  moves level with another and rests there. They would flicker against each other. Fix: move one of them at least
  5 mm along the surface's normal (or hide the one that is replaced); `a.allow(b)` if it is intended; class attr
  `check_zfight = False` switches the check off. Faces that look the same, undersides on the floor, and faces
  touching back to back are never flagged.
- **Depth precision**: the camera's near/far planes are fitted to the scene every frame (smoothed, so no popping).
- **Teleports**: instant jumps (`show/hide`, `move(dur=0)`, `cam.cut`, and camera jumps you forgot to `cut`) are
  keyed as hard steps, so motion blur never smears across them.
- **Translucency**: fading non-glowing things switch to smooth alpha blending; silhouettes stay one flat shape.
- **Labels** are clamped inside the frame; mutual `look_at`/`reach` cycles are broken instead of recursing.
- **Flicker**: `flicker()` is band-limited below ~4 Hz, a limiter low-passes anything riding on a light's power or a
  glow at bake time, and `render` ends with a measured flicker check (`flicker check: 0.3% (calm)` or a warning).
- **Clipping flags**: every prop is **solid** unless you say otherwise. `lint` / `sheet` / `render` flag anything
  that passes through a solid, with who, what, when, where and the line of your file that made each object:
  `clipping? person #3 (line 41) (arm) goes through 'table' (line 12) at t=1.8-2.2s near (-3.9, -2.6, 0.7)`.
  On contact sheets the spot is circled in **magenta** so you can look at it. A flag is a question, not an error —
  you decide:
  - it is a mistake → move the thing, re-route the walk, change the pose;
  - this thing is meant to be passable (flame, curtain, hologram, bush, water spray) → create it with
    `solid=False` (`s.add(..., solid=False)`, any kit call, or `node.solid = False`);
  - only this pair is meant to overlap (a rocket in its launch ring, a box being carried, someone sitting in a boat)
    → `a.allow(b)` / `person.allow(node)` (`b` may be a group: it covers every mesh under it - `driver.allow(forklift)`).
    For a person, `allow` covers being in, on or holding the thing; a leg,
    foot or forearm that goes **through** it and out the other side (a foot through the hull) is still flagged, and
    the fix is the staging: move the person or the seat, give them a floor at the right height, or bend the knees /
    lift the feet. `person.allow(node, through=True)` exists for the rare thing that is really meant to pass through.
  What is tested: body cores, spine, legs, forearms and hands of every person against solids (thin table tops
  and rails count; hands may touch small graspable props), shins, feet and forearms coming out the far side of
  anything solid (seated people included), moving props against static ones, two people on one spot, the camera
  inside geometry. `render` (both engines) runs the same checks and prints the same flags.
  Rigged meshes (anything on a Blender armature) and imported models that move are tested with their real, posed
  vertices: under the ground (the floor, `s.ground_z`, any terrain mesh - even one created with `solid=False`),
  inside solids, and - when you declare it with `node.rests_on(surface=None | node, t, out, tol=0.02)` - floating
  above or sunk into what they lie on (an imported model counts as one body: a truck rests on its wheels), or with
  `node.hangs_from(cable | node, t, out, tol=0.02)` - not touching what they hang from. Contact is measured surface
  against surface, both ways (each mesh's vertices and points every centimetre along its edges against the other's
  faces), so a crate on two fork tines, a trolley under the tubes of a jib or a ring across the rungs of a mast
  touches where it really does, whichever way it is turned. Declare `rests_on` for anything that lies in a truck
  bed, on forks, on a jetty, on sand. `walk()` already routes around furniture, and hands in table poses rest **on**
  the top (`p.sit(table=0.75)`), so most of this never fires. On contact sheets the magenta circle rides with the
  flagged thing on every tile inside the flag's time span; the text names the place at the worst moment (lint,
  sheet and render sample the same moments, so they agree).
- **Preflight** also flags a camera under the ground and people below it. Treat every `warning:` as a bug to fix
  before rendering (move the thing, re-route the walk, or mark the overlap as intended).

## Physical integrity (`python -m umbra physics scene.py`)

`lint` asks quick questions; `physics` measures. Every mesh that moves or is declared to rest on something - people,
rigged animals, imported models, vehicles, boats, props, held things - is posed 10 times a second (then on every frame
around the worst moments) and its real vertices are tested. One row per pair, with the worst value and when:

| row | meaning | limit |
|---|---|---|
| `penetration` | how far one mesh goes into another (a limb through a hull counts with how far it sticks out) | 1.5 cm |
| `under ground` | how far it goes under the floor, a terrain mesh or `s.ground_z` (open water is exempt) | 1.5 cm |
| `floating` | touching nothing - no ground, mesh or cable within the limit: declared with `node.rests_on(surface)`; or not touching what it is declared to `hangs_from()` (a cable: its end, and the cable's other end must touch something); or hovering a constant few cm for 1 s+ (the row names the nearest thing) | 2 cm |
| `hand` | a hand's distance from what it holds, and from its `reach()` target | 3 cm |

Status: `FAIL` (over the limit - fix the staging), `declared` (over the limit on a pair you covered with `allow()` or
`solid=False`: these do NOT switch the measurement off, the row stays so that someone looks), `ok`. The command exits with code 2 while any row is `FAIL`, writes
`out/<scene>_physics.txt` / `.json`, and prints the `sheet -t ...` line for the flagged moments (`--stills` renders
them full size). Declare `node.rests_on(surface)` for everything that lies or stands on something other than the
plain floor (an animal in a truck bed, a crate on a jetty) and `node.hangs_from(support)` for what hangs (a load on
its cable, a lamp under a beam): then a gap is a `floating` row instead of nothing, and a thing sunk into what it
rests on is a `penetration` row. A thing tied to an `s.cable` touches it without any declaration. Penetration
rows that involve a person name the body part (`person #2 (line 30) (left foot)`).

A zero here is necessary, not sufficient: it cannot tell whether teeth close on the right thing or whether the action
reads as what the narration says. Look at the frames. If an action cannot be staged so that it passes, simplify it
(fewer people, an angle that shows the real contact, a cut) - do not hide it with `allow` or `solid=False`.

## Gotchas

- Time is absolute. To sequence, do the arithmetic: `p.walk(a, t=2, dur=3)` then `p.pose("sit", t=5)`.
- Parent things that must move together (`s.group()`), then move the group. People can be parented too.
- `flat` things fade with a little grain (they glow); for a soft translucent thing use `mat="fill"`.
- Hide what a later shot must not see (`node.hide(t)`), or build the second set far away.
- Escape hatch: every Node has `.obj` (the Blender object); `s.on_frame(fn)` runs `fn(t)` before each frame.
- Two renderers stand behind the four qualities. `preview` and `normal` are umbra's own real-time renderer:
  `normal` has the lights, soft shadows, depth of field, motion blur, glow and text of the scene, drawn by umbra's
  own shaders (no bounced light; near-black areas come out a little lighter than in EEVEE); `preview` is the same
  geometry, silhouettes and text with no lighting at all, at half size. `premium` and `ultra` are Blender's EEVEE
  (4 and 32 samples). `sheet` and `still` use the renderer of their `-q` (normal unless you say otherwise), so what
  you check is what `render` draws. The real-time renderer only draws what umbra built (imported models and their
  clips included): `s.on_frame` hooks that edit Blender data (other than umbra's own text counters), keyframes set
  with raw bpy and things animated by Blender modifiers are not applied - render those films with `-q premium`.
- Render speed needs nothing from you. `render` picks the worker and job counts (EEVEE jobs are cut to what video
  memory holds) and runs the staging checks and the flicker meter next to a full render; `-q preview` and `--range`
  skip those checks, so run `lint` yourself. `--set key=value` overrides one setting of a quality for one render
  (e.g. `-q premium --set samples=12`). For EEVEE only: `render --safe` renders every frame from scratch the slow
  way, and class attr `solid_shadows = False` redraws shadows for every sample.
- Don't read `umbra/` source; ask `python -m umbra api <word>` instead.
