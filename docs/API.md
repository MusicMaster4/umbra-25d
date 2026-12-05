## Scene - objects, people, lights, strokes

- `build()`
- `add(mesh, at=None, rot=None, scale=None, color=None, mat=None, name=None, parent=None, shadow=None, glow=None, ink=None, alpha=None, solid=None)`  
  Add a Mesh builder (or bpy mesh) as one object. Returns a Node. mat: clay (default, lit) | satin | gloss | metal | glass | flat (unlit, glows) | fill (unlit) | water.
- `group(*args, at=None, rot=None, parent=None, name='group', tint=False)`  
  Empty parent to move/rotate/fade several nodes together: s.group(at=(x, y, z)) or s.group("name", at=...). Children given `parent=group` use coordinates relative to it - handy as a pivot / hinge. Moving, turning, scaling, opacity / fade / hide / show of the group always reach everything under it. tint=True makes the group colourable as one thing too: g.color(c) and g.glow(v) then reach every mesh under it that exists at that moment (not lights, not people, not parts created with inherit_color = False; per-face paint= stays). Use it for your own props, so prop(...).color(RED) works like it does on a kit prop.
- `cable(a, b, r=0.01, sag=0.0, color=None, mat=None, segments=None, seg=8, name='cable', solid=None, glow=None, ink=None)`  
  A rope, rod or cable that stays stretched from `a` to `b` for the whole film. a / b: a point, a Node, an anchor (node.anchor("name") / node.anchor((x, y, z))) or a function t -> (x, y, z), so each end rides on whatever it is tied to (a crane trolley and its hook, a winch and a cart, a tow bar, a piston between two arms). r = radius in metres. sag > 0 hangs it as a curve that dips that many metres at mid-span (`segments` straight pieces, default 10); 0 = taut and straight. Returns a Node (with sag: a tint group with the pieces in .parts) with .length(t) = the straight distance between the ends - handy to drive a winch drum with drum.roll(r, by=cable.length). Do not parent it. solid=None: a rope / cable thinner than 6 cm (r < 0.03) is not an obstacle for the clipping check, a thicker rod is (solid=True / False to decide); either way it may touch what it is tied to (allow()).
- `box(size=(1, 1, 1), at=None, bottom=True, **kw)`  
  Box sitting on `at` (bottom=True) or centred on it.
- `cyl(r=0.5, h=1.0, at=None, seg=24, r2=None, **kw)`  
  Cylinder standing on `at`, along +Z. r2 = top radius (0 = a cone). **kw: add()'s options (rot, color, mat, parent...).
- `sphere(r=0.5, at=None, seg=40, **kw)`  
  Sphere CENTRED on `at` (lift it by r to rest on the ground). seg = smoothness of the outline.
- `plane(size=(1, 1), at=None, **kw)`  
  Flat rectangle (x, y) lying on the ground, centred on `at`.
- `extrude(pts, h=1.0, at=None, **kw)`  
  A 2D outline [(x, y), ...] pushed up `h` metres from `at` (floor plans, signs, brackets).
- `lathe(profile, at=None, seg=24, **kw)`  
  A profile [(radius, z), ...] spun about +Z, base on `at` (vases, columns, domes, bottles).
- `rock(r=0.5, at=None, seed=0, jitter=0.25, **kw)`  
  Irregular boulder of radius r CENTRED on `at` (seed changes the shape).
- `model(path, at=None, rot=None, scale=None, color=None, mat=None, name=None, fit=None, fit_axis='z', ground=False, forward='+y', paint=None, parent=None, solid=None, glow=None, alpha=None, shadow=None, ink=None)`  
  Import a .glb/.gltf/.obj/.fbx/.stl, restyled as an umbra thing. Returns a Model Node (a group: everything a Node does works on the whole model) whose `parts` are the file's objects (m.part("Wheels"), m["Wheel*"]). Run `python -m umbra inspect file.glb` first to see sizes, parts and clips. fit = size in metres along fit_axis ("z" height, "x", "y", "max"); scale = a plain factor (not both). forward = where the model's nose points in the file ("+y" | "-y" | "+x" | "-x"): it is turned to face +Y. ground=True: its lowest point and footprint centre go on `at` (False: the file's origin goes on `at`). paint: None = one colour | "tones" = the file's light and dark as shades of `color` | "keep" = the file's colours. m.play(clip, t, dur, loop, speed, fade) plays the file's animation; m.clips, m.size, anchors base center top front rear left right. A relative path is tried from the current folder, then from the scene file's folder.
- `person(at=(0, 0), face=None, color=None, pose='stand', height=None, build='man', hair='short', hat=None, outfit=None, mat='flat', light=None, idle=1.0, heading=0.0, name='person', parent=None)`  
  Posable silhouette figure (AGENTS.md, People). Names: `python -m umbra api pose` (or walk, act, hat). build: man woman slim heavy child | hair: short long bob bun pony curly afro spiky mohawk bald hat: tophat fedora cap helmet beanie hood crown chef | outfit: dress skirt gown robe coat backpack light: colour-spill power in watts (None = look default, 0 = off).
- `figure(at=(0, 0), pose='stand', color=None, height=1.75, heading=0.0, mat='flat', name='figure', **style)`  
  Frozen one-mesh figure (statue, background extra). style: build, hair, hat, outfit + joint overrides.
- `crowd(n=30, area=((-5, -5), (5, 5)), color='#6e6e6e', face=None, poses=('stand', 'relaxed', 'arms_crossed', 'hands_hips', 'talk'), height=(1.6, 1.85), mat='fill', avoid=0.55, name='crowd', seed=None, z=0.0, parent=None)`  
  n frozen figures merged into ONE object, scattered in a rectangle (or pass a list of (x, y) points). Dim and non-glowing by default so extras never outshine the subjects (mat="flat" + a colour to change that).
- `light(at=(0, 0, 3), color='white', power=200.0, kind='point', radius=0.15, shadow=True, aim=None, angle=45.0, blend=0.4, size=1.0, parent=None, name='light')`  
  kind: point | spot | area | sun. power in watts (sun: strength). aim = point to face (spot/area/sun).
- `path(points, width=0.04, color='white', smooth=False, dash=0, t=None, dur=1.0, ease='inout', glow=None, name='path', closed=False, flat=False, parent=None)`  
  Glowing line through 3D points. t=None: fully visible; else draws itself on from t over dur. dash = number of dashes along the line. flat=True lays a ribbon on the XY plane (maps, floors).
- `project(target, t)`  
  World point / Node / anchor -> overlay px (x, y, depth) at time t.
- `log(*a)`  
  Print values while building (shown by every CLI command) - e.g. computed landing times.
- `on_frame(fn)`  
  Escape hatch: fn(t) runs right before each frame renders (raw bpy edits, text bodies, ...).
- `cut(t)`  
  Declare a hard cut at t (cam.cut does this for you).
- `frames_for(times)`
- `warn(msg)`  
  Preflight note shown by every CLI command.
- `rebake(frames)`  
  Bake another set of frames on a scene that is already built and finalised (Capture bakes only).

## Scene - kit  (**kw = add()'s options: color mat parent name solid glow alpha shadow ink)

- `chair(at=(0, 0), rot=0, seat=0.46, **kw)`  
  Four-legged chair facing +Y (its back is on the -Y side); `seat` = seat height. Sit someone: put the person at the same `at` and heading and call p.sit(seat=chair.seat).
- `stool(at=(0, 0), h=0.72, **kw)`  
  Round bar stool, seat `h` metres up (.seat).
- `table(at=(0, 0), size=(1.2, 0.8), h=0.75, rot=0, round=False, cloth=False, **kw)`  
  Rectangular (size=(w, d)) or round (size=diameter) table. cloth=True drapes a skirt to the floor.
- `desk(at=(0, 0), size=(1.5, 0.7), h=0.74, rot=0, monitor=True, **kw)`  
  Office desk, size = (width, depth), top at `h`; the sitter's side is -Y. monitor=True adds a glowing screen.
- `sofa(at=(0, 0), w=1.9, rot=0, **kw)`  
  Sofa `w` metres wide facing +Y (.seat = seat height).
- `bed(at=(0, 0), size=(1.5, 2.0), rot=0, **kw)`  
  Bed, size = (width, length); headboard and pillows at the +Y end.
- `shelf(at=(0, 0), size=(2.4, 0.5, 2.2), levels=4, rot=0, boxes=0.75, seed=0, **kw)`  
  Storage rack; boxes = fill ratio (0 = empty).
- `crate(at=(0, 0), size=0.6, rot=0, **kw)`  
  Plain box standing on `at`: size = one number (a cube) or (x, y, z). Takes add()'s options (parent=, color=...).
- `crates(at=(0, 0), n=8, spread=1.2, size=(0.35, 0.7), seed=0, **kw)`  
  Loose pile of boxes, merged into one object.
- `barrel(at=(0, 0), **kw)`  
  Barrel, 0.9 m tall, 0.6 m across.
- `plant(at=(0, 0), h=1.1, seed=0, **kw)`  
  Potted plant about `h` metres tall (seed varies the foliage).
- `bottle(at=(0, 0, 0), **kw)`  
  Wine bottle, 0.31 m tall; `at` is its base (give z = the table top).
- `glass(at=(0, 0, 0), wine=True, drink='#7a1626', **kw)`  
  Stemmed wine glass (wine=True) or a tumbler. Drawn as a small solid, glossy object so it reads at any size; `drink` colours the liquid surface (None = empty).
- `plate(at=(0, 0, 0), r=0.13, **kw)`  
  Dinner plate of radius r; `at` is its base (give z = the table top).
- `candle(at=(0, 0, 0), h=0.16, power=14.0, color='#ffb45e', t=0.0, shadow=False, **kw)`  
  Candle with a gently breathing flame and warm light. Returns the group; .flame, .light. shadow=True makes its light cast shadows (costs render time; use it on the hero candle only).
- `lamp(at=(0, 0), kind='pendant', h=2.4, color='#ffd9a0', power=None, on=True, rot=0, shadow=True, **kw)`  
  pendant (hangs from h) | floor | desk | street (modern, arm toward +Y) | gas (Victorian post lamp). power in watts (default per kind: 260 / 260 / 60 / 1500 / 420). Returns a group with .light and .bulb; rot turns the whole lamp. shadow=False for background lamps (saves render time).
- `door(at=(0, 0), w=0.9, h=2.05, rot=0, frame=True, depth=0.19, **kw)`  
  Hinged door (hinge on its -X edge). .open(t, dur, angle) swings it. depth = how deep the frame is: 2.5 cm proud of a default 14 cm wall on each side (a frame exactly as deep as its wall would lie in the wall's own planes and flicker against it); give a thicker wall a deeper frame.
- `room(size=(6, 5), h=2.7, at=(0, 0), walls='nw', th=0.14, doors=(), windows=(), floor=None, rot=0, **kw)`  
  Cut-away room centred on `at`. walls: any of n e s w (north = +Y) -- leave out the sides facing the camera. doors / windows: [(side, offset_from_wall_centre, width)], e.g. doors=[("n", -1.2, 0.9)]. floor: colour for a floor slab (None = use the scene ground). Returns Node (.w, .d, .h).
- `wall(a, b, h=2.7, th=0.14, openings=(), **kw)`  
  Free-standing wall from a to b. openings = [(distance_along, width, bottom, top)].
- `stairs(at=(0, 0), steps=10, w=1.2, rise=0.18, run=0.28, rot=0, **kw)`  
  Solid flight of steps climbing toward +Y from `at`: steps x rise metres high, steps x run metres long, w wide.
- `fence(pts, h=1.0, gap=0.16, **kw)`  
  Picket fence along a polyline of (x, y) points, `h` metres high, one picket every `gap` metres, with two rails.
- `building(at=(0, 0), size=(12, 10), h=24.0, rot=0, lit=0.0, style='grid', seed=0, **kw)`  
  Office/apartment block with a window grid. lit = fraction of windows glowing (night scenes).
- `city(blocks=(5, 5), block=26.0, street=10.0, heights=(8, 46), at=(0, 0), lit=0.0, clear=None, seed=1, density=0.92, tall_center=True, **kw)`  
  Grid of city blocks merged into one object. clear = (x0, y0, x1, y1) keeps an area empty. Streets run along both axes between blocks; block centres are at multiples of (block + street).
- `road(pts, w=7.0, color='#1b1b1b', dashes=True, mat='clay', **kw)`  
  Flat asphalt strip through points with a dashed centre line. Lit by default (takes headlight / lamp pools); mat="gloss" for a wet look.
- `car(at=(0, 0), rot=0, kind='sedan', lights=False, light_power=900.0, **kw)`  
  sedan | van | truck | police | taxi | hatch | suv | pickup. lights=True adds real headlight beams. Front is +Y, wheels on z = 0. Real proportions (each kind's builder names its class): sedan / police / taxi = compact saloon (Corolla / Civic class, 4.4 m; police 4.5 m), hatch = Golf class, suv = RAV4 class, pickup = Hilux double cab, van = Transit Custom class panel van (1.97 m tall), truck = 7.5 t cab-over box truck (Isuzu N class). Glass, lamps and shut lines are decals; identical cars in a scene share one mesh.
- `airliner(at=(0, 0, 0), rot=0, scale=1.0, kind='narrow', length=None, span=None, engines=None, **kw)`  
  Passenger jet in flight (gear up), nose toward +Y, origin at the centre of the fuselage axis. kind = "narrow" (default: A320 class, 38 m long, 34.4 m span, 2 engines) | "wide" (A330-300 class: 63.7 m, 60.3 m) | "jumbo" (747-400 class: 70.7 m, 64.4 m, upper deck, 4 engines) | "regional" (E175 class: 31.7 m, 26.0 m). length= / span= (m) override the class's fuselage length / wingspan, engines=2|4. Anchors: nose tail engine_l engine_r (the inner pair; 4 engines: also engine_l2 engine_r2) wing_l wing_r.
- `cabin(rows=6, at=(0, 0), layout=(3, 3), pitch=0.86, walls='left', rot=0, aisle=0.62, **kw)`  
  Airliner cabin interior: seat rows facing +Y, aisle down the middle, floor, optional side wall(s) with windows and overhead bins. walls: 'left', 'right', 'both', ''. Returns a Node with .seat(row, col) -> world (x, y) for s.person(...).sit(seat=cabin.seat_h); col 0 is the far-left seat.
- `helicopter(at=(0, 0, 0), rot=0, rotor_rate=1500.0, **kw)`  
  Light helicopter (AS350 / Bell 206 class: 10.4 m three-blade rotor, 1.84 m wide cabin, 3.1 m tall), nose +Y, origin at the skids. Rotors already spin. Returns group (.body, .rotor, .tail_rotor).
- `boat(at=(0, 0), rot=0, length=9.0, kind='fishing', **kw)`  
  fishing (inshore trawler: wheelhouse, working aft deck, stern gantry) | ship (general-cargo coaster, beam 0.17 L - give length ~60-90) | sail (cruising sloop: mast 1.0 L above the deck, fin keel). Built on hull(): nose +Y, z = 0 is the waterline, the deck is flat at .deck_z (0.055 L) between the bulwarks.
- `rocket(at=(0, 0), h=40.0, **kw)`  
  Two-stage launcher standing on its engines (Saturn-class proportions: ~11 diameters long, four swept fins, five-engine cluster, ogive fairing, roll-pattern markings). .anchors['nozzle'] is where the flame goes.
- `train(at=(0, 0), cars=3, rot=0, **kw)`  
  Passenger train: a locomotive (cab nose toward +Y) and `cars` - 1 coaches, 15.8 m bodies every 16.4 m, the first one's centre on `at`, the rest trailing toward -Y; wheels on the rail top at z = 0, roof 4.15 m (UIC gauge 2.9 m wide, 0.92 m wheels on two-axle bogies, standard gauge). Lit windows, glass doors.
- `tree(at=(0, 0), h=5.0, kind='round', seed=0, **kw)`  
  round | pine | palm | bare. Low-poly, one object.
- `forest(n=40, area=((-20, -20), (20, 20)), kind='pine', h=(4, 8), avoid=None, seed=3, **kw)`  
  Many trees merged into one object. avoid = (x, y, radius) keeps a clearing.
- `rocks(n=8, at=(0, 0), spread=3.0, size=(0.3, 1.0), seed=0, **kw)`  
  n boulders scattered within `spread` metres of `at`, radii in `size`, merged into one object.
- `terrain(size=(120, 120), res=(72, 72), height=None, at=(0, 0, 0), **kw)`  
  Faceted height field. height(x, y) -> z (local coords). Sets s.ground_z for placing things on it.
- `mountain(at=(0, 0), r=40.0, h=30.0, seed=0, res=64, sharp=1.6, plateau=0.0, **kw)`  
  Rocky peak. plateau = radius of a flat summit (for buildings / statues). Sets s.ground_z.
- `cloud(at=(0, 0, 30), size=8.0, seed=0, **kw)`  
  One puffy cloud about `size` metres across, centred on `at`.
- `clouds(n=12, area=((-80, -80), (80, 80)), z=(25, 45), size=(8, 18), drift=(1.5, 0, 0), seed=5, **kw)`  
  Scattered cloud layer drifting slowly. Returns the list of nodes.
- `water(size=400.0, z=0.0, color='#16222c', speed=0.35, at=(0, 0), waves=0.0, wave_size=14.0, **kw)`  
  Glossy rippling water. waves = swell height in metres (0 = calm mirror; 0.6 choppy; 1.5+ storm) - real moving geometry within ~120 m of `at`; wave_size = wavelength. Float things on it with node.bob(...) / .wobble(...).
- `sky(horizon='#3a2c3c', top=None, glow=None, height=0.42, radius=9000.0)`  
  Gradient sky dome: `horizon` colour at eye level blending up to `top` (default = the look's bg) by `height` (0-1 of the way to the zenith). glow = a second, brighter band hugging the horizon (sunset): a colour, or a number = the horizon colour that many times brighter (glow=2.5 -> a hot horizon line).
- `sky_disc(at=(0, 200, 60), r=14.0, color='#ffd9a0', glow=1.6, **kw)`  
  Sun / moon: a glowing disc that always faces the first camera position.
- `stars(n=260, r=600.0, seed=2, size=0.6, color='#dfe8ff', up_only=None)`  
  Star field on a big dome (one object). up_only=None -> upper hemisphere when the scene has a ground, the full sphere when ground = False. size scales the dots.

## Scene - fx & graphics

- `particles(n, at, t=0.0, dur=0.0, life=(0.8, 1.4), vel=(0, 0, 1), spread=0.4, cone=0.0, gravity=0.0, drag=0.0, wind=(0, 0, 0), size=(0.1, 0.2), grow=1.0, grow_pow=1.0, color='white', color_end=None, color_pow=1.0, alpha=1.0, fade=(0.08, 0.4), mat='flat', shape='blob', loop=False, until=None, glow=None, spin=0.0, jitter=0.0, floor=None, stay=False, stretch=(1, 1, 1), align=False, inherit=0.0, shadow=False, seed=None, name='fx')`  
  Generic emitter. dur=0 -> burst at t; dur>0 -> births spread over dur; loop=True -> each particle respawns every `life` seconds until `until`. `at` may be a point, a Node, or a callable(t) (moving emitter). vel = base velocity, spread = random speed in all directions, cone = sideways scatter, floor = z where debris stops.
- `fire(at, size=1.0, t=0.0, out=None, n=24, light=True, smoke=False, color='#ffc247', color_end='#ff2d05', inherit=0.25, dir=(0, 0, 1), speed=1.5, name='fire')`  
  Looping stylised flames + flickering warm light. size ~ flame length in metres. dir = which way the flames go (default up; (0, 0, -1) for a rocket exhaust), speed = how fast. inherit = how much of a moving emitter's velocity the flames keep (1 = they stay glued to it, 0 = they are left behind).
- `smoke(at, size=1.0, t=0.0, out=None, n=22, color='#3a3a3a', rise=1.5, wind=(0.35, 0.0, 0.0), life=(2.4, 3.8), alpha=0.7, mat='fill', grow=3.0, name='smoke')`  
  Looping rising puffs. For a trail behind a moving thing pass its anchor as `at`.
- `explosion(at, size=1.0, t=0.0, shake=True, debris=14, smoke=True, flash=0.0, color='#ffb030', ring=False, sparks=True, name='explosion')`  
  Fireball + light pulse + debris + lingering smoke (+ camera shake). size ~ fireball radius in metres. flash = strength of a full-frame flash (0 = none, 0.3 is plenty), ring=True adds a ground shockwave.
- `debris(at, n=14, t=0.0, speed=6.0, size=(0.06, 0.22), color=None, floor=0.0, up=1.0, mat=None, life=6.0, name='debris')`  
  Chunks thrown outward that arc under gravity, tumble, and stay where they land. color defaults to dark on dark looks and to the prop colour on light looks.
- `sparks(at, n=22, t=0.0, speed=5.0, size=0.5, color='#ffd978', life=(0.35, 0.8), dur=0.0, gravity=9.8, name='sparks')`  
  Bright streaks that fly out and die (impacts, grinding metal, short circuits).
- `dust(at, size=1.0, t=0.0, n=10, color=None, alpha=None, life=(1.2, 2.2), grow=2.4, name='dust')`  
  Low puff that rolls outward along the ground (landings, collapses, skids). Colour / opacity default to something that suits the look (soft light grey on bright looks).
- `splash(at, size=1.0, t=0.0, n=16, color='#cfe6f5', ring=True, name='splash')`  
  Burst of droplets (+ an expanding ripple ring, ring=False to skip). size ~ splash height in metres. `at` may be a point, Node or anchor; the splash happens where that is at time t.
- `rain(area=((-12, -12), (12, 12)), top=14.0, n=140, t=0.0, out=None, speed=20.0, slant=(2.0, 0.0), color='#9fb4c8', alpha=0.55, name='rain')`  
  Looping streaks falling through a box above `area` (keep the area close to what the camera sees).
- `snow(area=((-12, -12), (12, 12)), top=10.0, n=120, t=0.0, out=None, color='#eef4ff', name='snow')`
- `lightning(t, at=None, power=40000.0, bolt=True, flash=0.16, color='#dfe8ff')`  
  Double-strobe sky light that really relights the set (+ a jagged bolt down to `at`). flash = strength of an extra full-frame wash (0 = none); don't add s.flash() on top.
- `muzzle(at, t, aim=(0, 1, 0), color='#ffd98a')`  
  Gunshot: light pop, tiny flame, a few sparks. at = point / anchor, aim = direction.
- `trail(target, t0=0.0, t1=None, width=0.06, color=None, dash=0, tail=None, glow=None, samples=None, name='trail')`  
  Line that draws itself along the route a moving Node / anchor takes between t0 and t1. tail = seconds of trail to keep (None = whole route stays).
- `arrow(points, t=None, dur=1.0, width=0.09, color=None, head=0.36, smooth=True, flat=True, dash=0, z=0.03, name='arrow')`  
  Arrow along points (drawn flat on the ground by default). t=None -> already drawn.
- `ring(at, r=1.0, t=None, dur=0.9, color=None, width=0.05, repeat=1, every=0.5, hold=False, name='ring')`  
  Flat ring on the ground. t=None -> static marker ring. Otherwise it expands from 0 to r and fades (repeat it for a radar / sonar ping); hold=True keeps it at full radius instead of fading.
- `zone(pts, color=None, alpha=0.22, t=None, dur=0.6, z=0.02, outline=True, name='zone')`  
  Translucent area on the ground: pts = polygon [(x, y)...] or ((cx, cy), radius) for a circle.
- `beam(at, aim, length=8.0, angle=28.0, color='#fff3cf', alpha=0.07, parent=None, light=True, power=600.0, shadow=True, name='beam')`  
  Visible cone of light (torch, searchlight, projector) + a real spot light. Parent it to what holds it.
- `marker(at, color=None, size=1.0, t=None, name='marker')`  
  Map-pin style marker that drops in with a bounce.
- `grid(size=40.0, step=2.0, color='#2c2c2c', width=0.025, z=0.006, name='grid')`  
  Thin reference grid on the ground (tech / tactical feel).

## Scene - words & overlay

- `text(body, at='center', style='caption', t=0.0, out=None, enter='rise', exit='fade', color=None, size=None, font=None, tracking=None, upper=None, anchor=None, width=None, line=1.2, dur=None, stagger=None, name='text', parent=None, z=12.0, opacity=1.0)`  
  Free text. at: (x, y) baseline px or 'top_left' 'top' 'top_right' 'left' 'center' 'right' 'bottom_left' 'bottom' 'bottom_right'. style: label tag caption small mono data title quote display heading. enter: fade rise drop slide wipe type letters words pop flicker cut | exit: fade sink wipe cut. Returns a group Node (move / fade / scale it like anything else).
- `caption(body, t=0.0, out=None, at='bottom', who=None, style='caption', enter='rise', width=1150, **kw)`  
  Subtitle-style line (wraps, centred). who='DR. PHILLIPS' adds a small dim speaker tag above it.
- `title(body, sub=None, t=0.0, out=None, at='center', style='title', enter='letters', **kw)`  
  A single centred title line (optional small sub-line under it). Use once, if at all.
- `stamp(body, at='bottom_left', t=0.0, out=None, style='mono', enter='type', rule=True, **kw)`  
  Small corner slug (place / time / source) with a short accent rule. Typewriter entrance by default.
- `counter(values, fmt='{:,.0f}', at='top_right', t=0.0, dur=5.0, out=None, style='data', ease='linear', **kw)`  
  Animated number. values = (start, end) or fn(t) -> number. fmt is a str.format pattern (or a callable).
- `clock(start='23:58:07', at='top_left', t=0.0, out=None, rate=1.0, style='mono', fmt='{h:02d}:{m:02d}:{s:02d}', **kw)`  
  Running timecode starting at `start` (HH:MM:SS), `rate` = clock seconds per video second.
- `rect(at, size, color=None, t=0.0, out=None, anchor='left', alpha=1.0, enter='wipe', z=10.0, parent=None, dur=0.4, name='rect')`  
  Filled rectangle; `at` is its left-centre (anchor='left'), centre, or right-centre.
- `frame(at, size, width=2.5, color=None, t=0.0, out=None, enter='wipe', z=10.0, parent=None, dur=0.45, name='frame')`  
  Rectangle outline, `at` = top-left corner.
- `line2d(a, b, width=2.5, color=None, t=0.0, out=None, dur=0.4, z=10.0, name='line')`  
  Screen-space line. a / b: px points, or 3D targets (Node / anchor / world point with 3 coords).
- `dot(target, r=5.0, color=None, t=0.0, out=None, ring=False, z=11.0, name='dot')`  
  Small screen-space dot (or ring) pinned to a px point or 3D target.
- `focus(target, r=70.0, t=0.0, out=None, color=None)`  
  Thin ring that locks onto a 3D target (draws attention without text).
- `label(target, body, sub=None, t=0.0, out=None, offset=(-150, -150), style='box', color=None, size=36, font='label', tracking=0.14, upper=True, fixed=False, dot=True, name='label')`  
  Callout attached to a 3D point (Node, anchor, or (x, y, z)); it follows the target. style: box (outlined) | tag (filled) | line (underlined) | plain. offset = px from target to the label's near corner (negative y = above). fixed=True pins the label where it first appears; the leader still follows.
- `fade_from(color='black', t=0.0, dur=1.0)`  
  Open on a solid colour and reveal the scene.
- `fade_to(color='black', t=None, dur=1.0)`  
  Fade the picture to a solid colour (default: over the last second).
- `flash(t, color='white', dur=0.22, strength=0.5)`  
  One-frame punch of light that decays (impacts, lightning, gunshots).
- `letterbox(amount=0.105, t=0.0, dur=0.0, color='black')`  
  Cinema bars (fraction of the frame height each). dur > 0 slides them in. They cover the picture and the leader lines / dots, never text: captions, stamps, counters, clocks and labels stay inside the area they leave open (moving with them while they slide in).

## Node (everything you add)

- `parent_to(parent)`
- `add(mesh, **kw)`  
  Add a child mesh/primitive (same args as scene.add).
- `at(pos=None, rot=None, scale=None)`  
  Set the resting transform (before any animation).
- `face(target)`  
  Yaw so +Y points at a world point (x, y).
- `move(to, t=0.0, dur=1.0, ease='inout')`  
  Move to a point (x, y) or (x, y, z) - in the parent's space when it has a parent - from t over dur seconds.
- `move_by(delta, t=0.0, dur=1.0, ease='inout')`  
  Move by an offset (dx, dy, dz) from wherever it is at t.
- `rotate(to, t=0.0, dur=1.0, ease='inout')`  
  Rotate to absolute (pitch, roll, yaw) degrees; a single number means yaw.
- `rotate_by(delta, t=0.0, dur=1.0, ease='inout')`  
  Rotate by (pitch, roll, yaw) degrees from its rotation at t; a single number means yaw (counter-clockwise from above).
- `turn_to(target, t=0.0, dur=0.5, ease='inout')`  
  Yaw to face a world point (shortest way round).
- `spin(rate=360.0, axis='z', t=0.0, dur=1000000.0)`  
  Continuous rotation at `rate` degrees per second about the node's own local axis "x", "y" or "z", from t for dur seconds (rotors, fans, radar, a turntable). Positive = counter-clockwise seen from the + end of that axis. For a wheel that has to match how far its vehicle goes, use roll(radius) instead.
- `scale(to, t=0.0, dur=0.6, ease='inout')`  
  Scale to a factor (one number, or (x, y, z)) from t over dur seconds.
- `follow(points, t=0.0, dur=3.0, ease='inout', orient=True, bank=0.0, smooth=True, pitch=True, forward='y')`  
  Travel along points [(x, y[, z]), ...]; orient=True turns the node along the path (forward="y" for things that face +Y, forward="z" for things that stand upright like a rocket), bank>0 rolls into turns. `ease` may also be a function u -> u for a custom speed profile. Points are in the parent's space (world when there is no parent); with smooth=True the path is a curve through them, with False straight legs. Sets .path (.path.at(u) a point, .path.length metres); node.distance(t) / node.speed(t) give the travel at any time, and wheels parented to the node follow it with wheel.roll(r).
- `allow(*nodes, through=False)`  
  Tell the clipping check that touching / overlapping these nodes is intended: sitting in a boat, standing in a doorway, a rocket in its launch ring, a drawer in a desk. For a person this does NOT cover a leg, foot or forearm that goes right through the thing and out the other side (a foot through the hull): that is still flagged. through=True silences that as well - only for things that really are meant to pass through. For "nothing collides with this at all" set node.solid = False instead.
- `rests_on(surface=None, t=0.0, out=None, tol=0.02)`  
  Declare that this thing lies or stands on `surface` (a Node: a truck bed, a jetty, a terrain mesh; None = the ground) from t until out (None = the end). lint then flags it when its lowest point floats more than `tol` metres above the surface, or sinks more than that into it. Works on a group too (an imported model, a rig).
- `hangs_from(support, t=0.0, out=None, tol=0.02)`  
  Declare that this thing hangs from `support` from t until out (None = the end): a cable made by s.cable (a load on a hoist), or a Node it is hung on (a trolley under a jib's chords, a lamp under a beam). lint and physics then flag it when it is more than `tol` metres from the support's surface - for a cable, from the cable's end, and when the cable's other end touches nothing. A thing tied to an s.cable counts as touching it anyway; declare it to have a gap reported as a flag instead of passing unseen high above the ground.
- `expect(src=None, tol=0.02, **dims)`  
  Declare the real thing's dimensions (metres), so lint and `umbra view` measure the model against them: node.expect(length=70.66, span=64.4, height=19.4, src="https://..."). length / long / depth = its y extent, span / width / beam = x, height / tall = z, diameter = x; any other name says where to measure it: wheelbase=(2.7, "axle_f-axle_r") (distance between two anchors), rotor=(13.0, "rotor:x") (a part's x extent; "rotor" alone = its largest extent), mast=(30.0, "z") (the whole thing along z). Measured in the node's own frame (its rotation in the scene does not count), at t=0. tol = allowed error as a fraction (at least 2 cm). lint / sheet / render print a "size?" warning for each one that is off; view prints all of them.
- `drive(pos=None, rot=None, scale=None)`  
  Drive the transform with functions of time: node.drive(pos=lambda t: (x, y, z), rot=lambda t: (p, r, yaw)). pos is in the PARENT's space (world when there is no parent); rot is (pitch_x, roll_y, yaw_z) in degrees (a single number = yaw); scale is a number or (x, y, z). Each one replaces that channel for the whole film (earlier move / rotate calls on it are dropped). The functions run when the film is baked, after build() has finished, so inside them you may read anything: other_node.world(t), node.anchor("x")(t), node.distance(t), cam values... Use it for what the presets don't cover (orbits, physics you computed, linkages). Ready-made mechanisms: s.cable(a, b), node.roll(r), node.attach(target), node.aim(target).
- `shake(amp=0.05, t=0.0, dur=0.6, freq=18.0, decay=True)`  
  Positional jitter (impacts, engines, turbulence).
- `wobble(amp=2.0, freq=1.0, axis='y', t=0.0, dur=1000000.0)`  
  Gentle rotational sway in degrees (boats, hovering, hanging lamps).
- `bob(amp=0.1, freq=0.5, t=0.0, dur=1000000.0)`  
  Vertical float (hover, water).
- `fall(t=0.0, floor=0.0, v0=(0, 0, 0), g=9.8, spin=(0, 0, 0), settle=False)`  
  Ballistic motion from wherever the node is at `t` until it lands. floor = z height, or a function (x, y) -> z such as s.ground_z. v0 = launch velocity (m/s), spin = tumble in degrees/s per axis. The landing time is stored in .t_land.
- `color(c, t=0.0, dur=0.0, ease='inout')`  
  Set the colour (a name, '#hex' or (r, g, b)); with t / dur it changes over time. Faces with paint= keep theirs.
- `opacity(a, t=0.0, dur=0.0, ease='inout')`  
  Opacity 0-1 (children follow); with t / dur it fades to that value.
- `fade_in(t=0.0, dur=0.6, ease='out2')`  
  Invisible before t, then fades up.
- `fade_out(t=0.0, dur=0.6, ease='in2')`  
  Fade to invisible from t over dur seconds (children follow).
- `show(t=0.0)`  
  Invisible before t, visible from t.
- `hide(t=0.0)`  
  Switch off at t, instantly (children too). Chain with show(): n.hide(0).show(4).hide(9).
- `pop_in(t=0.0, dur=0.45, ease='back')`  
  Scale up from nothing with a small overshoot.
- `pop_out(t=0.0, dur=0.3, ease='back_in')`  
  Shrink away to nothing from t.
- `rise_in(t=0.0, dur=0.8, dist=None, ease='expo')`  
  Fade in while sliding up into place (down for overlay px coords handled automatically).
- `prop(name, value, t=0.0, dur=0.0, ease='inout')`  
  Animate a custom shader prop: glow, reveal, trim, dash, phase.
- `glow(value, t=0.0, dur=0.0, ease='inout')`  
  Emission multiplier (1 = exact colour; >1 hotter). On a s.group(..., tint=True) it reaches every part.
- `flicker(t=0.0, dur=1.0, lo=0.75, hi=1.0, freq=1.0)`  
  Living shimmer on the glow (flames, bulbs): brightness wanders between lo and hi times its value. freq = dominant rate in Hz (0.3 lazy ... 1.6 nervous). It is band-limited, so it never strobes; for a hard on/off use blink().
- `pulse(t=0.0, dur=1000000.0, lo=0.4, hi=1.0, freq=1.0, prop='glow')`  
  Smooth periodic pulse (beacons, alarms).
- `blink(t=0.0, dur=1000000.0, on=0.5, off=0.5)`  
  Hard on/off blinking via alpha (warning lights, cursors).
- `world(t, local_point=(0, 0, 0))`  
  World position of a local point at time t.
- `anchor(name_or_point=(0, 0, 0))`  
  Callable t -> world position; pass to labels, camera look/track, holds, cable ends, attach / aim.
- `distance(t, signed=False)`  
  Metres this node's origin has travelled (along its real path, world space) between 0 and t - an odometer. signed=True counts travel against its own +Y (backing up) as negative. Use it inside drive() functions.
- `speed(t, signed=False)`  
  Speed of this node's origin at time t, m/s (signed=True: negative while it backs up).
- `roll(radius, axis='x', by=None, t=0.0)`  
  Turn about the node's own axle (local `axis`, "x" = what Mesh.wheel builds) by distance / radius from t on: a wheel on a cart, a roller on a conveyor. by=None: the distance is what this node actually covers on the floor below it (its vehicle's motion, turns and reversing included - forward rolls forward, backing up rolls back); by=<Node>: that node's signed travel; by=<function t -> metres>: anything else (a winch drum paying out cable_length(t)). It adds to the node's rotation, so give the wheel node no other spin; steer it with yaw only. A negative radius turns it the other way.
- `attach(target, offset=(0, 0, 0), t=None, out=None)`  
  Stay at `offset` (world metres) from a target - a Node, an anchor, a point or a function t -> point - from t (None = the start) until out (None = the end; after out it stays where it was), without being parented: it keeps its own rotation. A label post over a moving cart, a hook that follows a trolley, a dust cloud following a truck. (To turn with the thing too, parent it instead: parent=node.)
- `aim(target, t=0.0, out=None, axis='+y', blend=0.0)`  
  Point the node's local `axis` ("+y" = its front, "-z" = the way a lamp or spot shines, "+z" = an upright thing's top) at a target. A Node, an anchor or a function t -> point is FOLLOWED from t until out (None = the end), re-aimed every frame (a searchlight on a runner, a turret, a camera head); blend = seconds to swing round to it from the current heading. A fixed point (x, y, z) aims it ONCE, from where it stands at t (a lamp head bolted on toward a spot): it then keeps that angle on its parent, and costs nothing per frame.
- `eff_alpha(t)`
- `eff_vis(t)`

## LightNode

- `dim(power, t=0.0, dur=0.5, ease='inout')`
- `flicker(t=0.0, dur=1000000.0, lo=0.86, hi=1.0, freq=0.8)`  
  Living light (candle, fire, old bulb): power wanders between lo and hi times its value. freq = dominant rate in Hz (0.3 lazy ... 1.6 nervous). Band-limited so it never strobes; keep hi - lo small (0.1-0.25) when this light dominates the frame. For a hard on/off use blink().
- `pulse(t=0.0, dur=1000000.0, lo=0.2, hi=1.0, freq=1.0, **_)`
- `blink(t=0.0, dur=1000000.0, on=0.5, off=0.5)`  
  Hard on/off (beacons, indicators). Keep each phase >= 0.15 s; faster reads as a strobe.
- `color(c, t=0.0, dur=0.0, ease='inout')`

## Person

- `pose(spec=None, t=0.0, dur=0.5, ease='inout', mirror=False, **over)`  
  Blend to a library pose (name), a dict of joints, and/or joint overrides as kwargs. Keyword-only joints tweak the pose the figure is in at that moment.
- `sit(t=0.0, dur=1.0, seat=0.46, pose='sit', step=0.0, table=None, **over)`  
  Sit on something whose top is `seat` metres high. Already seated at the start: put the figure AT the seat (same heading as the chair). Sitting down on camera: stand the figure ~0.35 m in front of the seat and pass step=0.35 - it hinges forward, backs onto the seat and settles (standing inside a chair first would clip).
- `stand(t=0.0, dur=1.0, step=0.3)`  
  Stand up (or return to a neutral standing pose). From a seat it leans forward, rises, and ends `step` metres in front of the seat so the legs are clear of it.
- `layer(fn, t0=0.0, t1=1000000000.0)`  
  Additive pose layer: fn(t, add) where add(joint, values) offsets a joint.
- `walk(to, t=0.0, dur=None, speed=None, style='walk', run=False, turn=True, ease=None, avoid=True)`  
  Travel to a point (or through a list of points) on foot. Sets .t_end (arrival time). style: stroll walk march carry sneak limp trudge drunk jog run sprint (see GAITS). dur defaults to distance / the style's speed; if you give a dur that implies a faster or slower pace, the stride adapts and a walk that would have to slide turns into a jog / run by itself. The cycle is layered on the current pose (walk from "stand"; walk from "carry" keeps the arms on the load). avoid=True routes around furniture.
- `run(to, t=0.0, dur=None, speed=None, style='run', **kw)`  
  Run to a point / through points (style: jog run sprint). Same options as walk().
- `pace(style='walk', t=0.0, dur=4.0)`  
  Walk / run on the spot (treadmill, or when something else moves the figure: escalator, parented vehicle, a .follow() path). Same styles as walk().
- `act(name, t=0.0, dur=None, **kw)`  
  Play a ready-made action, then return to the pose the figure was in. Names (and options): jump(height=0.45, dist=0) hop pick_up(target=None, side="r") throw(side="r") punch(side="r") kick wave clap cheer bow shrug look_around check_watch facepalm point(target) stumble flinch dance celebrate climb(height=2.5) sit_down(seat=0.46, step=0.35) stand_up(step=0.3) knock drink type wait Each has a natural default duration; pass dur to stretch it.
- `turn(toward, t=0.0, dur=0.5)`  
  Face a world point (x, y), a Node, or a heading in degrees.
- `reach(side, target, t=0.0, dur=0.5, hold=1000000000.0, blend_out=0.4)`  
  Move a hand ('l' / 'r') to a world point / Node / anchor and keep it there for `hold` seconds.
- `release(side, t=0.0, dur=0.4)`  
  Let go: end the current reach at time t.
- `look_at(target, t=0.0, dur=0.45, hold=1000000000.0, blend_out=0.5)`  
  Turn the head toward a world point / Node / anchor; keeps tracking it for `hold` seconds.
- `look_free(t=0.0, dur=0.5)`
- `gesture(kind, t=0.0, dur=1.5, amount=1.0)`  
  talk | nod | shake | laugh | tremble | struggle | breathe_hard | wave | sway | type | chew
- `hit(t=0.0, strength=1.0, direction=1.0, dur=0.55)`  
  Recoil from a blow: head/torso snap back and recover. direction +1 = hit from the front.
- `collapse(t=0.0, dur=1.1, pose='sprawl', mirror=False)`  
  Knees give way, then the body drops to the floor.
- `hold(node, side='r', at=(0, 0.03, -0.09), rot=(0, 0, 0), upright=False, drop=0.0)`  
  Attach a prop Node to a hand so it follows it. `at` = where on the hand (palm centre by default). upright=True keeps the prop level whatever the arm does (glasses, cups, trays, lanterns, bottles); drop = how far below the grip the prop's own origin hangs (a glass held by its bowl: ~0.1).
- `allow(*nodes, through=False)`  
  Tell the clipping check that touching / overlapping these props is intended (a seat belt, a box being carried, the car this person sits in). A leg, foot or forearm that goes right through one of them and out the other side is still flagged; through=True silences that too (only for things really meant to be passed through). `umbra physics` reports either kind as "declared intended". Returns self.
- `wear(mesh, part='head', at=(0, 0, 0), rot=(0, 0, 0), color=None, mat='flat', **kw)`  
  Attach an accessory mesh to a body part (keeps its own colour): hats, headphones, badge, bag...
- `solve(t)`
- `anchor(name='head')`  
  Callable t -> world point. Names: head, above, face, chest, hips, hand_l, hand_r, foot_l, foot_r, feet.
- `color(c, t=0.0, dur=0.0, ease='inout')`

## Camera (s.cam)

- `set(pos=None, look=None, lens=None, fstop=None, focus=None, roll=None, ortho=None)`  
  Starting state. look may be a point, a Node, or node.anchor(...) to keep tracking it.
- `to(pos=None, look=None, lens=None, fstop=None, focus=None, roll=None, ortho=None, t=0.0, dur=2.0, ease='inout')`  
  Ease any of the camera params to new values over dur.
- `cut(t, pos=None, look=None, lens=None, fstop=None, focus=None, roll=None, ortho=None)`  
  Hard cut to a new shot at time t.
- `orbit(deg=30.0, t=0.0, dur=10.0, ease='inout', rise=0.0, zoom=1.0, center=None)`  
  Arc around the look point (or `center`) by `deg` degrees (positive = counter-clockwise seen from above). rise = metres of height gained, zoom < 1 moves closer.
- `push(amount=0.3, t=0.0, dur=4.0, ease='inout')`  
  Dolly towards the look point by a fraction of the distance (negative = pull back).
- `track(target, t=0.0, dur=1000000.0, blend=0.6, offset=(0, 0, 0))`  
  Keep looking at a moving Node / anchor from t for dur seconds (eases in over `blend`).
- `follow(target, offset=(0, -6, 3), t=0.0, dur=1000000.0, blend=0.0, local=False)`  
  Chase cam: camera position = target + offset, from t for dur seconds. It only moves the camera - pair it with look=target / track(target). offset is in world axes; local=True measures it in the target Node's own axes (x right, y forward, z up) so the camera swings round with a turning vehicle. blend = seconds to glide from the current position into the chase position (0 = snap; use right after a cut).
- `frame(targets, az=-35.0, el=28.0, lens=40.0, margin=1.12, t=None, dur=0.0, ease='inout', over=None)`  
  Place the camera so every target fits in view. targets = points / Nodes / anchors (evaluated at time t or 0). az = where the camera stands around the subject (0 = south looking +Y, 90 = east, -90 = west), el = height angle. t=None sets the starting shot; with t it cuts there (dur=0) or eases over dur. A person counts with the whole body in its pose at that moment, a prop with its bounding box, a point as a point. over=(t0, t1): fit them over that whole span instead of one instant - things that move stay in, and so they do through whatever the camera does in the span (an orbit / push / to declared after or before this call): the shot is pulled back until every target is inside the frame at every moment of the span, and the aim follows the middle of the picture, so the subject stays centred all the way round. The shot is worked out when the film is evaluated, so later calls (poses, walks) are taken into account.
- `shake(amp=0.08, t=0.0, dur=0.7, freq=16.0, decay=True)`  
  Impact shake. amp in metres at the look point.
- `handheld(amount=1.0, t=0.0, dur=1000000.0)`  
  Subtle organic drift so locked-off shots still breathe.
- `inspect(pos=None, look=None, lens=None, ortho=None)`  
  Replace the film's camera with a fixed one for the whole film (`still` / `sheet --cam x,y,z --look x,y,z`). Only what is given is replaced; the rest stays as the film has it. Lighting stays aimed as in the film.
- `project(p, t, W, H)`  
  World point -> overlay px (x, y, depth). depth <= 0 means behind the camera.

## Mesh builder

- `add(other, at=(0, 0, 0), rot=(0, 0, 0), scale=1.0)`  
  Merge another Mesh builder (transformed) into this one.
- `bounds()`  
  (lo, hi): the corners of the box around everything added so far, in this Mesh's own coordinates (two numpy arrays (x, y, z)). An empty Mesh gives two zero vectors.
- `size()`  
  (x, y, z) extent of everything added so far, in metres (0, 0, 0 for an empty Mesh).
- `box(size=(1, 1, 1), at=(0, 0, 0), rot=(0, 0, 0), bottom=False, taper=1.0, bevel=0.0, **kw)`  
  Box centred on `at` (bottom=True: sits on `at`). taper<1 narrows the top (roofs, plinths). bevel = chamfer width in metres on every edge (upholstery, machined parts; gives soft double edges when outlined).
- `plane(size=(1, 1), at=(0, 0, 0), rot=(0, 0, 0), **kw)`  
  Flat quad in XY facing +Z.
- `cyl(r=0.5, h=1.0, at=(0, 0, 0), rot=(0, 0, 0), seg=24, r2=None, cap=True, centered=False, **kw)`  
  Cylinder along +Z with base at `at`. r2 = top radius (0 -> cone).
- `cone(r=0.5, h=1.0, at=(0, 0, 0), rot=(0, 0, 0), seg=24, **kw)`  
  Cone standing on `at` (base centre), point toward +Z.
- `sphere(r=0.5, at=(0, 0, 0), rot=(0, 0, 0), seg=20, rings=None, scale=1.0, **kw)`  
  UV sphere centred on `at`; scale=(x, y, z) squashes it into an ellipsoid. crease=180 shades it smooth whatever its seg (default: the classic 38 deg crease, like every primitive).
- `rock(r=0.5, at=(0, 0, 0), rot=(0, 0, 0), scale=1.0, jitter=0.25, seed=0, sub=1, **kw)`  
  Faceted low-poly blob (icosphere + jitter): rocks, debris, smoke puffs, tree crowns.
- `extrude(pts, h=1.0, at=(0, 0, 0), rot=(0, 0, 0), holes=(), taper=1.0, bevel=0.0, round=0.0, pivot=None, **kw)`  
  Extrude a 2D polygon [(x, y), ...] (any winding, concave ok) up +Z by h from `at`. holes = list of inner outlines cut through it; taper < 1 shrinks the top toward `pivot`: "centre" (the outline's own centroid - the default with bevel= / round=), "origin" (x = y = 0 - the default without them) or a point (x, y). bevel = chamfer width (m) on the top and bottom edges, round = radius (m) of rounded top and bottom edges (3 segments; smooth-shaded) - the outline is inset at the rims with mitred corners, holes too. Keep it below half the narrowest part of the outline. Bevelled / rounded edges catch a bright rim and make machined plates, table tops, signs, tiles, soap bars and cushions read as solid objects: m.extrude(fillet([(-.6, -.4), (.6, -.4), (.6, .4), (-.6, .4)], .1), .05, round=.02) # a rounded tablet m.extrude(curve(outline, closed=True), .04, bevel=.006, holes=[sound_hole]) # a guitar top (To push an outline ACROSS instead - a side profile made into a car body - use slab().)
- `lathe(profile, at=(0, 0, 0), rot=(0, 0, 0), seg=24, curve=False, arc=360.0, start=0.0, n=None, **kw)`  
  Revolve [(radius, z), ...] around Z, base at `at`. Bottle, vase, tower, rocket body, dome, nacelle, wheel hub... Without curve the points are joined by straight lines (cones and cylinders). curve=True runs a smooth spline THROUGH the points (see curve(): about n points in all, default 8 per span); a point written (r, z, "corner") stays a sharp corner, and the profile's two ends always do. 5-8 points then give a fair bottle, nose cone or engine nacelle: m.lathe([(0, 0), (.33, 0, "corner"), (.35, .55), (.14, .85), (.12, 1.25, "corner"), (0, 1.25)], curve=True, seg=32) arc < 360 revolves only that many degrees from angle `start` (0 = +X, counter-clockwise) and closes the two cut faces: half domes, cut-away views, quarter-round mouldings, apses, half pipes. Points on the axis (r = 0) close the shape to a single point. seg = segments around.
- `loft(rings, at=(0, 0, 0), rot=(0, 0, 0), cap=True, **kw)`  
  Skin through a list of rings (each a list of 3D points, same count, same winding).
- `tube(path, r=0.02, seg=8, at=(0, 0, 0), rot=(0, 0, 0), r_end=None, **kw)`  
  Round tube along 3D points (pipes, cables, rails, limbs). crease=60 shades a low-seg tube round (only the end caps hard; default: the classic 38 deg crease).
- `capsule(r0, r1, length, at=(0, 0, 0), rot=(0, 0, 0), seg=14, sx=1.0, sy=1.0, bulge=0.0, **kw)`  
  Tapered rounded limb pointing DOWN -Z from `at` (r0 at top, r1 at bottom).
- `terrain(size=(40, 40), res=(48, 48), height=None, at=(0, 0, 0), **kw)`  
  Height-field grid. height(x, y) -> z. Faceted by default (low-poly look).
- `array(part, count, step=(1, 0, 0), at=(0, 0, 0))`  
  Repeat another Mesh `count` times, offset by `step` each time.
- `poly(verts, faces, at=(0, 0, 0), rot=(0, 0, 0), smooth=False, **kw)`  
  Raw polygons, placed at `at`: verts = [(x, y, z), ...], faces = [(i, j, k, ...), ...] (indices into verts, counter-clockwise seen from outside). Closed shells are re-wound outward on build, so winding mistakes there are forgiven; an open sheet keeps the winding you give it. Takes paint= / emit= like every primitive.
- `torus(r=0.5, minor=0.05, at=(0, 0, 0), rot=(0, 0, 0), arc=360.0, start=0.0, seg=None, sides=12, **kw)`  
  Ring CENTRED on `at`, lying in the XY plane around +Z: `r` = radius of the centre line, `minor` = radius of the tube. arc < 360 makes a closed-off bend (a pipe elbow) from angle `start` (0 = +X) counter-clockwise. Wheels' tyres, hoops, rings, handles, elbows; stand it up with rot=(90, 0, 0).
- `arc(r=1.0, angle=90.0, width=0.2, h=0.05, at=(0, 0, 0), rot=(0, 0, 0), start=0.0, seg=None, **kw)`  
  Flat curved band with its BASE on `at` (the centre of the circle), rising +Z by h: centre-line radius `r`, radial `width`, from angle `start` (0 = +X) counter-clockwise through `angle` degrees. width >= 2 r gives a pie slice; angle=360 a flat ring (washer, track, dial). Curved kerbs, rails, gauge faces, arches (stood up).
- `prism(pts, length=1.0, at=(0, 0, 0), rot=(0, 0, 0), axis='x', **kw)`  
  A 2D profile pushed straight along `axis`, CENTRED on `at` along that axis: axis="x" takes pts as (y, z), "y" as (x, z), "z" as (x, y). Any polygon (concave ok): I-beams, rails, gutters, roof ridges, ramps, steps.
- `wedge(size=(1, 1, 1), at=(0, 0, 0), rot=(0, 0, 0), **kw)`  
  Ramp with its BASE on `at` (centred in x and y): size = (width x, depth y, height z); the slope rises toward +Y (low edge at -Y on the ground, the tall face at +Y). Ramps, loading wedges, door stops, roof halves.
- `frame(size=(1.0, 1.0), bar=0.06, depth=None, at=(0, 0, 0), rot=(0, 0, 0), bottom=True, **kw)`  
  Hollow rectangle standing upright in the XZ plane with its BOTTOM centre on `at`: size = (outer width, outer height), `bar` = width of the sides, `depth` = thickness along Y (default = bar). bottom=False leaves the bottom bar out: a gantry, goal, door frame or arch. Window and picture frames, portal cranes.
- `truss(a=(0, 0, 0), b=(0, 0, 3), width=0.5, bays=None, section='square', chord=None, lace=None, pattern='zigzag', rungs=True, up=None, at=(0, 0, 0), rot=(0, 0, 0), seg=8, **kw)`  
  Lattice beam whose centre line runs from `a` to `b` (both relative to `at`): chords along it plus lacing. section: "square" (4 chords, a crane mast), "triangle" (3 chords, apex toward `up`: a crane jib) or "flat" (2 chords one above the other: a girder, a ladder laid on edge). width = section size; bays = panels along it (default: about square panels); chord / lace = tube radii (default 4.5 % and 2.5 % of width); pattern = "zigzag" (Warren) | "x" (cross-braced) | "none"; rungs = struts across at every panel joint. up = which way the section's top faces (default +Z, or +Y for an upright beam). Masts, jibs, pylons, bridges, gantries, towers. Where the chords are (tube CENTRES, so the outside is one chord radius further out): "square" at +-width/2 both ways from the centre line; "triangle" two at -0.29 width and the apex at +0.58 width along `up`, +-width/2 across; "flat" at +-width/2 along `up`. The beam ends exactly at `a` and `b`: what sits on it or hangs under it must reach those tubes (a top plate at b, a trolley at -0.29 width - chord radius under a triangle jib).
- `wheel(r=0.3, width=0.2, hub=None, axis='x', at=(0, 0, 0), rot=(0, 0, 0), seg=None, bolts=5, spokes=0, hub_paint=None, kind=None, rim=None, whitewall=None, flange=None, flange_side=-1, crank=0.0, counterweight=False, **kw)`  
  Tyre + hub CENTRED on `at` (the middle of the axle), axle along `axis`: "x" (default) for a wheel that rolls along +Y - the way every vehicle faces. hub = hub radius as a fraction of r (0 = none; default .45); bolts = studs on both hub faces (they show the wheel turning); spokes = bars from hub to rim instead of a solid web (cart, bicycle); hub_paint colours the web, hub, bolts and spokes (the tyre keeps the node colour / paint=). To make it turn: give each wheel its own node, at the axle, parented to the vehicle - s.add(Mesh().wheel(.3, .2), at=(x, y, .3), parent=cart).roll(.3) - and it rolls by itself. kind= builds a real wheel of that type (r = rolling radius, width = tyre / tread width; the outer face is +axis): "car" tyre with a true sidewall (shoulder at .92 r, bead on the rim at rim= .62 r), dished rim, domed hubcap (hub= its radius, default .26), bolts on the dish, spokes= N alloy spokes; whitewall=True or "#hex" paints the sidewalls. hub_paint default silver. m.wheel(.31, .19, kind="car", whitewall=True) "rail" steel railway / locomotive wheel: coned tread, flange (flange= its height as a fraction of r, default .07) on the inner side (flange_side=-1: toward -axis - the right-hand wheels; +1 for the left), thin tyre, a disc web or spokes= N tapered spokes, hub boss (hub= .2); crank= the crank pin radius as a fraction of r (a boss and pin on the outer face), counterweight=True a crescent opposite it. m.wheel(.94, .14, kind="rail", spokes=18, crank=.33, counterweight=True) "wire" bicycle / vintage wire wheel: round tyre, thin rim, spokes= (default 32) thin crossed spokes laced to a narrow hub (hub= .05). hub_paint default silver. m.wheel(.34, .035, kind="wire", spokes=36) seg = points round the wheel: default 24 (classic), 28 (car), 32 (rail), 36 (wire); a kind= wheel takes any seg from 12 up (seg=12: a light car wheel, ~600 triangles, for crowds of cars and far shots). Triangles: classic ~700; car ~1,300; rail with 16 spokes ~1,400; wire with 32 spokes ~1,400.
- `pipe(points, r=0.05, bend=None, at=(0, 0, 0), rot=(0, 0, 0), seg=12, **kw)`  
  Round pipe through 3D points (relative to `at`) with ROUNDED corners of radius `bend` (default 2 r): plumbing, handrails, roll cages, exhausts, bent bars. (For a smooth curve through the points use tube().)
- `body(sections, axis='y', seg=28, rings=24, at=(0, 0, 0), rot=(0, 0, 0), curve=True, nose=0.0, tail=0.0, floor=None, ceil=None, cap=True, **kw)`  
  Smooth skin through cross-sections along `axis` - THE shape for fuselages, car bodies and cabins, boilers, bottles, torpedoes, fish, animal bodies, guitar bodies, bullets, bananas. One section per place where the shape changes; the skin is a fair spline between them (curve=False: straight joins, like loft). A section is a dict, or the short tuple (at, w, h[, z[, shape]]): at station along the axis (m; strictly increasing from section to section) w, h full width and height there (w = h = 0 closes the body to a point) z height of the section's centre (default 0) x sideways offset of the centre (default 0) shape "ellipse" (default) | "round" (superellipse 4: rounded box) | "box" (12) | "diamond" (1) | a power top / bottom a different shape for the upper / lower half (a car cabin: bottom="box", top="round"; a hull: top="box", bottom="ellipse") sharp True keeps a hard break in the skin's curvature there (a windscreen base, a step in a hull) axis "y" (default: length along +Y, the nose at the largest `at`; w along X, h along Z), "x" (w along Y), "z" (standing up: bottles, towers; w along X, h along Y and `z` shifts along Y). nose / tail = length (m) of a rounded dome that closes the front (largest `at`) / back end beyond the last / first section - an airliner nose, a bullet, a bottle's base; (length, dz) also droops the tip by dz. floor / ceil clip the skin flat below / above that height (a car's flat underside, a hull's deck). Open ends are capped flat (cap=False leaves them open). seg = points round each section (multiple of 4), rings = about how many sections the spline is resampled to along the length. Colour parts afterwards with paint_where(). m.body([(-6, 0, 0, .3), (-5, .9, 1.0, .3), (-2, 2.0, 2.1, .05), (4, 2.0, 2.1), (5.5, 1.5, 1.4, -.1)], nose=1.4) # fuselage m.body([dict(at=-2.1, w=1.6, h=.5, z=.55, shape="round"), dict(at=-.3, w=1.75, h=.62, z=.6, shape="round"), dict(at=2.0, w=1.7, h=.42, z=.5, shape="round")], floor=.25, nose=.25, tail=.15) # a car's lower body The default (28 round x ~24 along) is ~700 faces: sober for every renderer.
- `wing(root=(0, 0, 0), span=4.0, chord=1.5, tip_chord=None, sweep=0.0, dihedral=0.0, thickness=0.12, camber=None, twist=0.0, vertical=False, tip='round', mirror=False, sections=None, at=(0, 0, 0), rot=(0, 0, 0), steps=4, n=12, **kw)`  
  A lifting surface with a real airfoil section (NACA 4-digit): wings, tailplanes, fins and rudders, propeller and rotor blades, hydrofoils, keels, spoilers, turbine blades, a shark's fin. `root` = the root LEADING edge point; the chord runs back toward -Y, the span out toward +X (vertical=True: up +Z - fins, rudders, keels with a negative span hang down). span, chord (root), tip_chord (default = chord), sweep (deg, leading edge raked back), dihedral (deg, tip up; for a vertical surface: cant toward +X), thickness (fraction of chord: .12 airliner, .06 fighter, .15 propeller root), camber (fraction, default .02, 0 for vertical surfaces), twist (deg at the tip, + = nose up; negative = washout). tip = "round" (default) or "flat". mirror=True adds the -X twin (both wings in one call). A cranked / multi-panel planform: sections=[(span_pos, chord, le_y, z[, twist]), ...] in metres from the root leading edge (span_pos outward, le_y = leading-edge offset along Y - negative is swept back, z = up) - then span / chord / sweep / dihedral are not used. steps = rings along the span, n = points per surface. m.wing((1.8, 2.0, -.6), span=15, chord=5.5, tip_chord=1.3, sweep=27, dihedral=6, mirror=True) # airliner m.wing((0, -12.6, 1.2), span=4.2, chord=4.2, tip_chord=1.6, sweep=38, vertical=True) # its fin m.wing((.06, .02, 0), span=.9, chord=.14, tip_chord=.07, twist=-18, thickness=.1) # a prop blade m.wing((1.6, 3, 0), sections=[(0, 6, 0, 0), (4.5, 4, -2.2, .4), (14, 1.4, -8.5, 1.5)], mirror=True) # cranked About 26 x 9 faces per wing.
- `hull(length=10.0, beam=None, depth=None, draught=None, at=(0, 0, 0), rot=(0, 0, 0), stern='transom', bow='raked', fullness=1.0, bow_fullness=1.0, stern_fullness=1.0, sheer=1.0, stations=None, seg=28, rings=28, **kw)`  
  A ship's or boat's hull with its deck closed flat on top, bow toward +Y, CENTRED on `at` along Y, with z = 0 at the WATERLINE (the keel is `draught` below `at`, the deck `depth - draught` above): drop it on the sea. length (m, on deck), beam (max width; default .24 length), depth (keel to deck amidships; default .42 beam), draught (keel to waterline; default .8 depth). stern = "transom" (flat stern face) | "round" (cruiser stern) | "canoe" (pointed both ends); bow = "raked" (curved forefoot) | "plumb" (straight stem: steamers, liners). fullness scales every section's bilge (2 = slack V-ish, 1 default, >1 boxier: tankers, barges); bow_fullness / stern_fullness > 1 fatten the ends (a tug, a barge), < 1 fine them (a yacht, a destroyer); sheer scales how much the deck rises toward bow and stern (0 = flat deck line). stations = your own lines: [(u, width, keel, sheer, fullness), ...], u = 0 stern .. 1 bow, width = fraction of beam, keel = keel depth as a fraction of the draught (1 = full, < 0 = above the waterline), sheer = weight of the sheer rise, fullness = section power (2 round bilge .. 4 full). Default: an 11-station merchant/sailing form. m.hull(28, 7, 3.2, 2.4) # a coaster m.hull(6, 2.1, .9, .35, stern="round", bow_fullness=.8) # a launch Paint the boot-top / waterline afterwards: m.paint_where(lambda x, y, z: z < .15, "#7a1f1f").
- `slab(outline, thickness=0.2, axis='x', at=(0, 0, 0), rot=(0, 0, 0), bevel=0.0, round=0.0, bulge=0.0, holes=(), seg=4, **kw)`  
  A 2D outline pushed ACROSS `axis` by `thickness`, CENTRED on `at`: draw an object's side view and give it its width. axis="x" (default) takes the outline as (y, z) - a side profile, +Y forward - and gives it width along X; "y" takes (x, z) - a front view - and depth along Y; "z" takes (x, y) - a plan - and height along Z (centred). Car and locomotive bodies, guitar bodies, boats' cabins, signs, gears, cut-outs, furniture sides. bevel = chamfer, round = radius of rounded edges where the outline meets the two flat faces; bulge = crown: the outline shrinks by `bulge` metres toward both flat faces along a smooth curve, so the solid swells at its middle (a car's crowned roof, rounded nose and tail seen from above, a pillow, a guitar's arched back) and its flat faces blend in without an edge. seg = steps of that curve per half. side = notch(notch(curve(car_side, closed=True), (-1.25, .32), .36), (1.3, .32), .36) # wheel arches m.slab(side, 1.7, bulge=.12) # a car body, 1.7 m wide, centred on x = 0 m.slab(fillet(sign_outline, .05), .04, axis="y", round=.01) holes = inner outlines cut through (windows of a cut-out).
- `panel(corners, thickness=0.02, billow=0.0, at=(0, 0, 0), rot=(0, 0, 0), grid=8, **kw)`  
  A thin sheet through 3 or 4 corner points (in order round the edge) that can belly out: sails, awnings, flags, banners, tarps, canopies, curtains, solar wings, a hammock. billow = bulge along the sheet's normal as a fraction of its shorter side (sin x sin shape, highest in the middle; negative bellies the other way). thickness = full thickness (m). grid = subdivisions per side (8: about 160 faces). m.panel([(0, 0, 1.2), (0, -3.2, 1.2), (0, 0, 9)], billow=.12) # a jib (3 corners) m.panel([(-2, 0, 2.4), (2, 0, 2.4), (2, 1.5, 2.1), (-2, 1.5, 2.1)], .01, billow=-.05) # an awning
- `decal(outline, view='+y', paint=None, emit=0.0, since=0, lift=0.0035)`  
  Paint an outline onto the faces of this Mesh it lands on when seen from `view` - a projected decal with crisp edges, for any shape (slabs, extrusions, lofts, imported-style meshes), e.g. a car's headlamps on a slab nose, a number on a door, a logo on a tail fin. view = "+x" | "-x" | "+y" | "-y" | "+z" | "-z" (where the viewer stands); the outline is drawn in that view's plane: (y, z) for +-x, (x, z) for +-y, (x, y) for +-z. Only the first surface along the line of sight is painted (faces turned toward the viewer, nothing hidden behind them). since = only faces added after that mark(). Lifted `lift` (m, >= 3.5 mm) off the faces, no outline ink; outline = one outline or a list of them. m.decal(rounded_rect(.6, .64, .32, .14), view="+y", paint="#f6f1dc", emit=1) # a headlamp m.decal([rounded_rect(x, .62, .3, .14) for x in (-.6, .6)], view="+y", paint="#fff", emit=1) # the pair For a body / lathe / hull / wing, m.skin() paints in the skin's own coordinates (wraps round, follows heights).
- `lattice(chords, bays=None, pattern='x', chord=None, lace=None, rings=True, closed=None, seg=4, flat=False, at=(0, 0, 0), rot=(0, 0, 0), **kw)`  
  A lattice between 2+ chords that follow ANY curves: tapering, curved tower legs (a lattice tower is one call per leg pier, or one for the whole top), pylons, crane jibs and masts, radio masts, a bridge arch with its spandrel bracing. chords = [path0, path1, ...] in order round the section; each path is a list of 3D points (followed through every point; panel joints spread by length along it) or a function u -> (x, y, z) for u = 0..1 (full control: joints at equal u). closed (default True for 3+ chords) also laces the last chord to the first; 2 chords = one flat face (a girder, an arch rib to its deck). bays = number of panels (default: about square panels) or a list of joint positions u (0..1) - e.g. panels that shrink toward the top. pattern per panel and face: "x" (cross-braced, default) | "zigzag" (Warren) | "k" (chevron: two diagonals meeting under the middle of the ring member above) | "none". rings = members across each face at every joint. chord / lace = bar radius (m): a number, (bottom, top) or a function of u (default 4.5 % / 2.5 % of the mean face width). Cost (triangles): a bar of `seg` sides is 4 seg - 4 (seg 4: 12; seg 6: 20); chords get seg + 2 sides. One panel of one face with "x" and rings is 3 bars: seg 4 -> 36 triangles; a 4-face, 30-panel tower ~ 4,500. flat=True makes every bar a flat strip lying in its face (rectangular, 2 r wide, 0.6 r thick; 12 triangles): crisp riveted-lattice look for big structures seen from afar. Outlines (looks with ink, the studio view) of lattice bars stay thinner than the bars themselves on screen (Mesh.fthin), so a far-off tower whose bars are 2-3 px wide reads as bars, not as one mass of ink. leg = lambda k: [(sx * (4 - 3.2 * u ** .6), sy * (4 - 3.2 * u ** .6), 30 * u) for u in [i / 12 for i in range(13)]] m.lattice([leg((1, 1)), leg((-1, 1)), leg((-1, -1)), leg((1, -1))], bays=14, pattern="x") # (see tests) m.lattice([lambda u: (8 * u - 4, 0, 3 * (1 - (2 * u - 1) ** 2)), lambda u: (8 * u - 4, 0, 3.2)], bays=10) # arch
- `sweep(profile, path, closed=False, scale=None, up=None, at=(0, 0, 0), rot=(0, 0, 0), cap=True, **kw)`  
  Push a 2D cross-section along a 3D path, with true mitred corners: handrails, cornices and mouldings, bumpers, gutters, rails, running boards, window and door trim, guitar binding, a skirting board, a kerb. profile = closed 2D outline [(x, y), ...] (concave ok) in the plane across the path: x to the right of the direction of travel, y up (toward `up`, default +Z; +Y for a vertical path). path = 3D points (straight between them, mitred at each corner; feed curve(...) for a smooth one). closed=True joins the path's end back to its start (a picture frame, a ring of cornice). scale = number or function u -> factor (u = 0..1 along the path's length) that grows / shrinks the section (a tapering horn, a bumper's ends). Ends are capped (cap=False: open). m.sweep(fillet([(-.04, 0), (.04, 0), (.04, .05), (-.04, .05)], .015), [(0, 0, 1), (2, 0, 1), (2, 1.5, 1)]) m.sweep([(0, 0), (.12, 0), (.12, .03), (.05, .06), (0, .12)], frame4, closed=True) # a cornice round a room Cost: (points of the profile) x (path points) quads.
- `skin(k=-1)`  
  The Surface of the last body / lathe / hull / wing added to this Mesh (k=-2: the one before, 0: the first): query points ON it and paint crisp decals on it - windows, windscreens, stripes, door lines, belly paint. See Surface (`python -m umbra api Surface`). m.body(sections, nose=1.4); sk = m.skin() sk.row(8, -1.0, 4.0, height=.28, size=(.3, .36), paint="#1b232c")
- `mark()`  
  The number of faces so far: pass it as paint_where(..., since=m.mark()) to recolour only what you add after.
- `paint_where(fn, color, emit=0.0, since=0, facing=None)`  
  Recolour the faces already added whose CENTRE (x, y, z, in this Mesh's coordinates) makes fn(x, y, z) true - detail without new geometry: window bands, cockpit glass, cheat lines, liveries, racing stripes, a boot-top at the waterline, tyre walls, lit windows on a tower. color = "#hex" (None clears paint back to the node colour); emit=1 makes them glow. since = only faces added after that mark() (default: all). facing = (x, y, z): only faces that look that way (within ~70 deg) - e.g. (1, 0, 0) paints the right side only. m.body(fuselage_sections, nose=2) m.paint_where(lambda x, y, z: .25 < z < .55 and -14 < y < 12 and (y * 1.9) % 1 < .5, "#d8e6f0", emit=1) # windows m.paint_where(lambda x, y, z: y > 13 and z > .3, "#1b2430") # cockpit glass A face is coloured whole, so the edge of a painted patch follows the faces: more seg= / rings= / grid= (or a finer curve()) makes it crisper; a band narrower than one face is missed.
- `mirror(axis='x', at=0.0)`  
  Add the mirror image of everything added so far, reflected across the plane axis = `at` (default x = 0): build one side of a symmetric thing, then mirror it. Faces are re-wound so the copy points outward too.
- `radial(part, n=6, r=0.0, axis='z', at=(0, 0, 0), start=0.0)`  
  n copies of the Mesh `part` spaced evenly around `axis` through `at`, each pushed out by `r` first (along +X for axis z, +Y for axis x, +Z for axis y) and turned with its slot: spokes, bolts, blades, fins, chairs round a table, columns round a dome.
- `build(name='mesh', ink=False, ink_angle=28.0, ink_color='#f2f2f2', uv=None, recalc=False, outward=True, ink_thin=False)`  
  -> bpy mesh. ink=True adds outline geometry (material slots: 0 fill, 1 ink, 2 ink hull). Faces tagged thin (lattice bars) - and with ink_thin=True (the studio view) every slender part, measured - keep their outline a fraction of their own width on screen (vertex attribute ink_r, read by the ink shaders).

## Surface (sk = m.skin() after a body / lathe / hull / wing: points ON it, crisp decals)

```
The skin of one body / lathe / hull / wing in a Mesh, as something to measure and to paint on: get it with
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
is ~4 small polygons (~20 triangles); a band costs about the faces it covers.
```
- `range()`  
  (first, last) station of the skin.
- `point(at, angle=None, height=None, across=None, side=1, out=0.0)`  
  (x, y, z) on the skin at station `at` and angle= / height= (+side) / across= (+side); default angle 90 (the top). out = metres off the skin along its normal (negative: into it). sk.point(2.0, height=-.5, side=-1) # where the left wing root meets a fuselage
- `normal(at, angle=None, height=None, across=None, side=1)`  
  Outward unit normal (x, y, z) of the skin there (same arguments as point).
- `top(at)`  
  Highest point of the section at `at` on its centre line (the roof, the deck, a wing's upper surface).
- `bottom(at)`  
  Lowest point of the section at `at` on its centre line (the keel, the belly).
- `side(at, height=None, side=1)`  
  The flank at station `at`, height `height` (default the section's centre); side=1 right, -1 left.
- `width(at)`  
  Full width of the section at `at` (m, across).
- `height(at)`  
  Full height of the section at `at` (m).
- `patch(outline, by=None, side=1, paint=None, emit=0.0, mirror=None)`  
  Paint any outline on the skin: outline = [(at, v), ...] (or a list of such outlines), v read by `by` ("height" (default for body / hull), "angle" (default for lathe), "across" (default for wing)); side picks the flank (1 / -1; 0 = both) for height / across. Outlines from fillet / curve / arc_pts / rounded_rect work: sk.patch(arc_pts((3.0, .2), .18, 0, 360, 16)[:-1], side=0, paint="#222") # round portholes sk.patch([(6.2, 30), (7.3, 50), (7.3, 130), (6.2, 150)], by="angle", paint=GLASS) # a windscreen mirror (wings built with mirror=True: default True) paints the twin as well.
- `row(n, start, end, height=None, angle=None, across=None, size=(0.3, 0.35), r=None, side=0, paint=None, emit=0.0, skip=())`  
  n rounded rectangles (windows, portholes with r = half the size, vents, lamps) with their CENTRES evenly from station `start` to `end`, at height= (side 1 / -1 / 0 = both flanks) / angle= / across=. size = (along the axis (m), across it (m for height / across, degrees for angle)); r = corner radius (default 30 % of the smaller size). skip = indices to leave out (a door where window 7 would be). sk.row(10, -1.1, 4.0, height=.28, size=(.28, .34), paint="#1b232c")
- `band(start, end, lo=None, hi=None, by=None, side=0, paint=None, emit=0.0, steps=24)`  
  Everything between stations start .. end and between lo .. hi (heights for by="height", angles for "angle", sideways x for "across"). lo / hi may be numbers, None (= the bottom / top of the skin; by="angle": 0 .. lo + 360, all the way round) or functions of the station (a cheat line that sweeps up toward the tail: lo=lambda a: -.3 + .02 * max(a - 8, 0)). sk.band(-12, 13, -.45, -.25, paint="#1d4f91") # a stripe along both flanks sk.band(-14, 15, None, -1.0, paint="#9aa0a6") # the belly sk.band(6.2, 7.4, 25, 155, by="angle", paint=GLASS) # a windscreen band over the top
- `line(path, width=0.02, by=None, side=1, closed=False, paint=None, emit=0.0)`  
  A painted line of `width` (m) along path = [(at, v), ...]: door and panel shut lines, trim and chrome strips, seams, pinstripes, a waterline. closed=True for a loop (a door outline). With by="angle" the width is still in metres (converted with the local radius). sk.line(fillet([(.4, -.5), (1.4, -.5), (1.4, .55), (.4, .55)], .08), .012, closed=True, paint="#222")

## Model (what s.model returns: a Node, plus these)

- `part(name)`  
  A part by the file's object name, or a glob ("Wheels*") - several matches act together.
- `play(name, t=0.0, dur=None, loop=True, speed=1.0, fade=0.2)`  
  Play one of the file's clips from scene time t: for dur seconds, or (loop=True) until the next play() or the end of the film, or (loop=False, dur=None) once. speed scales the clip's own tempo. Consecutive clips and the rest pose cross-fade over `fade` seconds. Call it again to chain clips: m.play("Walk", t=8, dur=6).play("Survey", t=14).
- `prop(name, value, t=0.0, dur=0.0, ease='inout')`
- `flicker(t=0.0, dur=1.0, lo=0.75, hi=1.0, freq=1.0)`
- `pulse(t=0.0, dur=1000000.0, lo=0.4, hi=1.0, freq=1.0, prop='glow')`

## Poses

`stand` `attention` `relaxed` `tpose` `arms_open` `sit` `sit_back` `sit_lean` `sit_table` `sit_floor` `crouch` `kneel` `lean_over` `examine` `lie` `lie_front` `sprawl` `arms_crossed` `hands_hips` `hands_up` `cheer` `wave` `point` `point_up` `reach_up` `phone` `think` `drink` `talk` `shrug` `desk` `drive` `carry` `push` `guard` `punch` `punch_l` `kick` `strike` `windup` `dive` `recoil` `choke` `grab` `cower` `aim` `salute` `pray` `hang` `float` `fall` `run_pose` `dance` `hug` `toast` `eat`

## Colours (color=, any '#rrggbb' or (r, g, b) 0-1 works too)

- `white` #f4f4f2  (WHITE)
- `bone` #e8e4da  (BONE)
- `grey` #b9b9b9  (GREY)
- `gray` #b9b9b9
- `mid` #7d7d7d  (MID)
- `dim` #4a4a4a  (DIM)
- `dark` #2a2a2a  (DARK)
- `black` #0b0b0b  (BLACK)
- `red` #ff4136  (RED)
- `blue` #2f9bff  (BLUE)
- `amber` #ffb224  (AMBER)
- `yellow` #ffd84a  (YELLOW)
- `green` #3ddc84  (GREEN)
- `teal` #2ad4c4  (TEAL)
- `cyan` #4fd8ff  (CYAN)
- `orange` #ff7a1a  (ORANGE)
- `pink` #ff5c8a  (PINK)
- `violet` #9a7bff  (VIOLET)
- `lime` #b6f23e  (LIME)
- `fire` #ff8a1f  (FIRE)
- `ember` #ff4a12  (EMBER)
- `ice` #bfe6ff  (ICE)
- `gold` #e8b649  (GOLD)
- `bg` #151515

## Eases (ease=, or any function u -> u)

- `linear`
- `in`
- `out`
- `inout`
- `soft`  smoothstep
- `softer`  smootherstep
- `in2`
- `out2`
- `expo`  fast then settle
- `expo_in`
- `expo_inout`
- `back`  overshoot
- `back_in`
- `elastic`
- `bounce`
- `spring`
- `step`

## Looks (look = "noir", or NOIR.but(field=value, ...))

- `noir` (NOIR)  the Look() defaults: bg=BG ('#151515'), ground='#232323', fade=(14.0, 34.0), ambient_power=0.04, key=1.3, person='white', glow=0.3, dof=2.8
- `clay` (CLAY)  bg='#d2d2d0', ground='#d6d6d4', ambient='#ffffff', ambient_power=0.4, key=2.5, key_color='#fff6ea', key_dir=(-50.0, 46.0), key_soft=7.0, fill=0.08, prop='#dededc', rough=0.9, person='red', person_light=1.5, glow=0.14, dof=1.2, miniature=1.0, vignette=0.26, fade=(30.0, 70.0), text='#1b1b1b', text_dim='#5c5c5c', aberration=0.0015
- `blueprint` (BLUEPRINT)  bg='#151515', ground=None, mat='fill', prop='#272727', ink=True, ink_width=1.15, ink_color='#e9e9e9', ambient_power=0.0, key=0.0, fill=0.0, person='white', person_light=0.0, glow=0.3, glow_size=0.3, dof=None, vignette=0.3, aberration=0.007, fade=None, ao=False
- `dusk` (DUSK)  bg='#1a1d2b', ground='#2b2d3a', ambient='#7f8fd0', ambient_power=0.22, key=2.4, key_color='#ffb27a', key_dir=(-110.0, 14.0), key_soft=6.0, fill=0.18, fill_color='#6f86ff', prop='#8d8a92', fade=(40.0, 120.0), dof=2.8, glow=0.6
- `paper` (PAPER)  bg='#efece4', ground=None, mat='fill', prop='#e6e2d8', ink=True, ink_color='#2b2924', ink_width=1.25, ambient_power=0.0, key=0.0, fill=0.0, person='#1c1c1c', person_light=0.0, glow=0.0, dof=None, vignette=0.12, aberration=0.0, fade=None, text='#1c1c1c', text_dim='#6b675f', ao=False

## Look fields (LOOK.but(...); ambient=<number> sets ambient_power)

- `bg` = BG ('#151515')  what the camera sees behind everything
- `ground` = '#232323'  ground plane colour (None = no ground)
- `ground_mat` = 'clay'  ground material (clay = lit; gloss mirrors the key)
- `fade` = (14.0, 34.0)  ground/objects dissolve into bg between these radii (m) around fade_center
- `fade_center` = (0.0, 0.0)  (x, y) the fade radii are measured from
- `fog` = None  (start, end[, max]) camera-distance fade into bg
- `ambient` = '#ffffff'  sky light colour
- `ambient_power` = 0.04
- `key` = 1.3  sun strength (low: the silhouettes' own glow does much of the lighting)
- `key_color` = '#ffffff'
- `key_dir` = (-58.0, 46.0)  (azimuth, elevation) deg, where the key comes FROM (azimuth: see key_rel)
- `key_rel` = True  azimuth relative to the first camera angle: 0 = from the camera, -90 = camera-left, 180 = backlight; False = world (0 = from +Y, 90 = from +X)
- `key_soft` = 14.0  sun angular size (deg) -> shadow softness
- `fill` = 0.25  shadowless counter light, fraction of key
- `fill_color` = '#dfe6f5'  fill light colour
- `ao` = True  ambient occlusion (contact shading in corners and under things)
- `prop` = '#868686'  default object colour
- `mat` = 'clay'  default material
- `rough` = 0.82  roughness of the clay material
- `person` = 'white'  default silhouette colour
- `person_light` = 1.0  colour pool each silhouette casts on the floor around it (x 60 W)
- `ink` = False  outline feature edges
- `ink_color` = '#f2f2f2'  outline colour
- `ink_width` = 1.5  outline width in px (constant on screen)
- `ink_thin` = False  True: every slender part's outline stays a fraction of its width on screen
- `glow` = 0.3  bloom strength around emissive things
- `glow_size` = 0.35
- `dof` = 2.8  default f-stop (None = everything sharp)
- `miniature` = 0.3  0 = real lens; 1 = blur grows with distance like a tilt-shift miniature
- `vignette` = 0.42
- `grain` = 5  film grain / dither strength at encode (0-12)
- `aberration` = 0.006  chromatic fringe at frame edges
- `motion_blur` = 0.4  shutter (0 = off)
- `exposure` = 0.0
- `text` = '#f1f1ef'  overlay text colour
- `text_dim` = '#9a9a98'  secondary text (speaker tags, sub-lines)
- `accent` = 'red'  accent colour (stamp rules, focus rings, arrows, zones)

## Materials (mat=)

- `clay`  lit, matte (the default)
- `satin`  lit, a soft sheen
- `gloss`  lit, shiny (mirrors lights)
- `metal`  lit, metallic
- `glass`  lit, see-through
- `water`  rippling glossy water surface
- `flat`  unlit colour that glows (subjects, silhouettes)
- `fill`  unlit colour, no glow (masks, blueprint bodies)

## Poses by kind (p.pose(name, t), s.person(pose=...))

- standing: `stand` `attention` `relaxed` `tpose` `arms_open`
- seated: `sit` `sit_back` `sit_lean` `sit_table` `sit_floor` `desk` `drive` `eat`
- low: `crouch` `kneel` `lean_over` `examine` `cower`
- lying (feet toward the heading): `lie` `lie_front` `sprawl`
- arms: `arms_crossed` `hands_hips` `hands_up` `cheer` `wave` `point` `point_up` `reach_up` `salute` `pray` `hug` `toast`
- talking, holding, handling: `phone` `think` `drink` `talk` `shrug` `carry` `push` `aim`
- fighting: `guard` `punch` `punch_l` `kick` `recoil` `choke` `grab`
- football: `windup` `strike` `dive`
- in motion: `hang` `float` `fall` `run_pose` `dance`
- joints for p.pose(t=..., joint=...): hips spine head (fwd, side, twist) | arm_l arm_r leg_l leg_r (fwd, out, twist) | elbow_l elbow_r knee_l knee_r foot_l foot_r (degrees) | lift (m) | grip_l grip_r (0 open - 1 fist) | hand_l hand_r (x, y, z[, surface]) IK target in chest space

## Actions (p.act(name, t, dur=None, **options); .t_end = when it ends)

- act `bow`
- act `celebrate`
- act `check_watch`
- act `cheer`
- act `clap`
- act `climb`(height=2.5)
- act `dance`
- act `drink`
- act `facepalm`
- act `flinch`
- act `hop`(height=0.16, dist=0.0)
- act `jump`(height=0.45, dist=0.0)
- act `kick`
- act `knock`
- act `look_around`
- act `pick_up`(target=None, side='r')
- act `point`(target=None)
- act `punch`(side='r')
- act `shrug`
- act `sit_down`(seat=0.46, pose='sit', step=0.35)
- act `stand_up`(step=0.3)
- act `stumble`
- act `throw`(side='r')
- act `type`
- act `wait`
- act `wave`

## Walk styles (p.walk(to, t, style=...), p.run, p.pace)

- `stroll`  0.85 m/s
- `walk`  1.25 m/s
- `march`  1.4 m/s
- `carry`  1.05 m/s
- `sneak`  0.65 m/s
- `limp`  0.7 m/s
- `trudge`  0.75 m/s
- `drunk`  0.65 m/s
- `jog`  2.6 m/s (runs: both feet leave the ground)
- `run`  4.2 m/s (runs: both feet leave the ground)
- `sprint`  6.5 m/s (runs: both feet leave the ground)

## Gestures (p.gesture(kind, t, dur) - layered on any pose)

- gesture `talk`
- gesture `nod`
- gesture `shake`
- gesture `laugh`
- gesture `tremble`
- gesture `struggle`
- gesture `breathe_hard`
- gesture `wave`
- gesture `sway`
- gesture `type`
- gesture `chew`

## Figures (s.person / s.figure: build=, hair=, hat=, outfit=)

- build: man woman slim heavy child robot  (a child is 1.15 m by default)
- hair: short bun pony spiky curly afro mohawk bob long bald
- hat: tophat fedora cap helmet bobby beanie hood crown chef
- outfit: dress skirt gown robe coat backpack

## Text (s.text / caption / stamp / counter / clock / title)

- style=: `label` (30 px)  `tag` (24 px)  `caption` (36 px)  `small` (22 px)  `mono` (26 px)  `data` (44 px)  `title` (96 px)  `quote` (54 px)  `display` (150 px)  `heading` (52 px)
- enter=: letters words fade rise drop slide wipe pop flicker type cut
- exit=: fade sink wipe cut
- at= (named places): top_left top top_right left center right bottom_left bottom bottom_right  - or (x, y) px from the top left of the 1920x1080 canvas

## Label styles (s.label(target, text, style=...))

- label style `box`
- label style `tag`
- label style `line`
- label style `plain`

## Kinds and options (kind=, walls=)

- lamp(kind=): pendant floor desk street gas
- room(walls=): any of n e s w (north = +Y)
- car(kind=): sedan van truck police taxi hatch suv pickup
- airliner(kind=): narrow wide jumbo regional
- cabin(walls=): left right both ''
- boat(kind=): fishing ship sail
- tree(kind=): round pine palm bare
- forest(kind=): round pine palm bare
- light(kind=): point spot area sun

## Anchors and handles (node.anchor('name'), node.parts / attributes)

- person: p.anchor('head' | 'above' | 'face' | 'chest' | 'hips' | 'hand_l' | 'hand_r' | 'foot_l' | 'foot_r' | 'feet'); body parts p.part[...]: pelvis chest head uarm_l farm_l hand_l thigh_l shin_l foot_l uarm_r farm_r hand_r thigh_r shin_r foot_r; p.head p.chest p.pelvis p.hand_l p.hand_r p.foot_l p.foot_r
- chair: .seat
- stool: .seat
- table: anchors 'top'; .h
- desk: .h
- sofa: .seat
- bed: .h
- candle: parts ['flame'] ['light']
- lamp: parts ['bulb'] ['light']
- door: parts ['leaf']; .open()
- room: .w .d .h
- building: anchors 'top'; .h
- city: .pitch
- road: .length .path
- car: anchors 'front' 'rear' 'roof' 'center'; .length .beams
- airliner: anchors 'nose' 'tail' 'engine_l' 'engine_r' 'wing_l' 'wing_r'
- cabin: .seat_h .rows .width .length .seat() .aisle()
- helicopter: anchors 'nose' 'cabin' 'tail'; parts ['body'] ['rotor'] ['tail_rotor'] ['disc']
- boat: anchors 'bow' 'deck' 'foredeck' 'aft_deck' 'helm' 'masthead' 'stern'; .length .beam .deck_z
- rocket: anchors 'nozzle' 'tip'; .h

## Helpers (from umbra import *)

- `lin(c, alpha=None)`  Any colour spec -> linear (r, g, b, a) for Blender.  (colors.py)
- `srgb(c)`  Any colour spec -> (r, g, b, a) in sRGB 0-1.  (colors.py)
- `mix_color(a, b, f)`  Blend two colour specs in sRGB space, returns an sRGB tuple.  (colors.py)
- `ease(name, u)`  (track.py)
- `lerp(a, b, u)`  (track.py)
- `clamp(x, a=0.0, b=1.0)`  (track.py)
- `smoothstep(a, b, x)`  (track.py)
- `noise1(x, seed=0.0)`  Cheap smooth 1D noise in [-1, 1] (sum of incommensurate sines).  (track.py)
- `v3(p, z=0.0)`  Accept (x, y) or (x, y, z).  (xform.py)
- `Path(points, smooth=True, closed=False)`  Arc-length parametrised polyline: .at(u) position, .dir(u) tangent, u in 0..1.  (xform.py)
- `yaw_to(frm, to)`  Heading (deg) that makes a +Y-forward object at `frm` face `to`.  (xform.py)
- `prop(fn=None, *, name=None)`  Decorator: `@prop` on `def thing(s, at=(0, 0), ...)` makes `s.thing(...)` available on every Scene.  (props.py)
- `curve(points, n=None, closed=False)`  Smooth curve THROUGH the points (centripetal Catmull-Rom: no loops, no overshoot at tight turns), resampled to about `n` points in all (default 8 per span; spans get points in proportion to their length; every given point is kept).  (shape.py)
- `fillet(points, r, n=4, closed=True)`  Round the corners of a polygon (closed=True) or polyline with true circular arcs of radius `r` (one number, or one per point - 0 keeps that corner sharp; the ends of an open polyline always stay).  (shape.py)
- `arc_pts(center=(0, 0), r=1.0, a0=0.0, a1=180.0, n=12)`  n+1 points on a circle (r = number) or ellipse (r = (rx, ry)) around `center`, from angle a0 to a1 in degrees (0 = +x, counter-clockwise; a1 < a0 runs clockwise).  (shape.py)
- `mirror_pts(points, axis='x')`  Whole symmetric outline from one half: the points, then their mirror image in reverse order.  (shape.py)
- `notch(outline, center, r, n=12)`  Cut a circular bite of radius `r` round `center` out of a closed 2D outline: the stretch of edge inside the circle is replaced by the arc of the circle that lies inside the outline.  (shape.py)
- `rounded_rect(cx, cy, w, h, r=None, n=3)`  Outline of a w x h rectangle centred on (cx, cy) with corners rounded by r (default 30 % of the short side).  (shape.py)
- `box(size=(1, 1, 1), **kw)`  (geom.py)
- `cyl(r=0.5, h=1.0, **kw)`  (geom.py)
- `cone(r=0.5, h=1.0, **kw)`  (geom.py)
- `sphere(r=0.5, **kw)`  (geom.py)
- `rock(r=0.5, **kw)`  (geom.py)
- `plane(size=(1, 1), **kw)`  (geom.py)
- `extrude(pts, h=1.0, **kw)`  (geom.py)
- `lathe(profile, **kw)`  (geom.py)
- `tube(path, r=0.02, **kw)`  (geom.py)
- `terrain(size=(40, 40), **kw)`  (geom.py)
- `poly(verts, faces, **kw)`  (geom.py)
- `torus(r=0.5, minor=0.05, **kw)`  (geom.py)
- `arc(r=1.0, angle=90.0, **kw)`  (geom.py)
- `prism(pts, length=1.0, **kw)`  (geom.py)
- `wedge(size=(1, 1, 1), **kw)`  (geom.py)
- `frame(size=(1.0, 1.0), bar=0.06, **kw)`  (geom.py)
- `truss(a=(0, 0, 0), b=(0, 0, 3), width=0.5, **kw)`  (geom.py)
- `wheel(r=0.3, width=0.2, **kw)`  (geom.py)
- `pipe(points, r=0.05, **kw)`  (geom.py)
- `Look(**kw)`  (look.py)

## Commands (python -m umbra <command> --help for the options)

- `python -m umbra render`  render the mp4
- `python -m umbra still`  render single frames
- `python -m umbra sheet`  contact sheet across the timeline (cheap visual check)
- `python -m umbra lint`  build + preflight checks only (clipping, ground, lights) - no rendering, no GPU
- `python -m umbra physics`  measure contact and collision on every moving mesh, frame by frame (report + exit code)
- `python -m umbra blend`  export an editable .blend
- `python -m umbra inspect`  what is inside a model file (.glb .gltf .obj .fbx .stl): size, parts, clips - no GPU
- `python -m umbra check`  measure flicker in a rendered video
- `python -m umbra api`  signatures and every name you can pass (colours, eases, looks, poses, kinds, anchors...): python -m umbra api trail
- `python -m umbra doctor`  check the toolchain
- `python -m umbra view`  one thing on its own, lit to judge its form: side, front, back, top and two 3/4 views on one sheet, with its size, triangles, anchors and parts; close-ups, one view full size, a check of its real dimensions and a comparison with a reference picture (python -m umbra view car | model.glb | props.py:lantern)

  ```
  python -m umbra view airliner                          # the sheet: side, front, back, top (orthographic, cropped tight,
  python -m umbra view props.py:guitar scale=1.0         # your prop function (key=value = its arguments)
  python -m umbra view car --tile side                   # one view, full size -> out/view_car_side.jpg
  python -m umbra view car --zoom wheel_fl               # close-up of a part / an anchor (nose,1.5) / a box x0,y0,z0,x1,y1,z1
  python -m umbra view airliner --expect length=70.66 span=64.4 height=19.4      # real dimensions -> OK / MISMATCH lines
  python -m umbra view props.py:loco --against ref/loco_side.png --side side     # silhouette vs a reference picture
  ```
- `python -m umbra trace`  a reference picture (side drawing, blueprint, plan, silhouette, photo) -> its outline as a polygon in metres, or heights / widths at stations (--profile), ready to paste; python -m umbra trace car_side.png --length 4.44

  ```
  python -m umbra trace car_side.png --length 4.44                  # the subject's extent along the picture's horizontal
  python -m umbra trace guitar.png --height 1.02                    # ... or along its vertical
  python -m umbra trace plan.png --scale 120,880,1460,880=12.5      # two pixels (x0,y0,x1,y1) 12.5 m apart (a scale bar)
  ```
