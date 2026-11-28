"""Imported models, end to end, on three tiny files this scene writes itself (no downloaded assets):

    cabinet.glb   a static prop with three materials, plus a camera and a light that must be dropped on import; its
                  faces are wound inside out (as in some files): the import turns it right side out (log line)
    windmill.glb  a post with a rotor on a hub empty, and a node-transform clip "Spin"
    critter.glb   a box body on a two-bone armature, with skeletal clips "Wag" (tail) and "Hop" (body)

    python -m umbra lint   tests/models.py        # the log lines + the flags provoked on purpose (below)
    python -m umbra sheet  tests/models.py
    python -m umbra physics tests/models.py

Flags provoked on purpose (lint): the AMBER person walks straight through the cabinet (avoid=False) - "clipping?
person #2 (line ...) goes through 'cabinet'" (and in `physics` the one FAIL row, cabinet x person #2). Everything
else must lint clean. The error messages of s.model() are
exercised in build() and printed as log lines ("error: ...").
"""
import math
import os
import tempfile

import bpy
from umbra import *

DIR = os.path.join(tempfile.gettempdir(), "umbra_test_models_2")       # (bump the number when the files below change)


# ------------------------------------------------------------------------------------------------ the model files
def _mat(name, rgb):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    return m


def _box(name, size, at=(0, 0, 0), mats=None, face_mat=None, segs=1):
    """A box mesh object (segs = cuts along y, for skinning)."""
    sx, sy, sz = size
    verts, faces = [], []
    ys = [-sy / 2 + sy * i / segs for i in range(segs + 1)]
    for y in ys:
        verts += [(-sx / 2, y, 0), (sx / 2, y, 0), (sx / 2, y, sz), (-sx / 2, y, sz)]
    for i in range(segs):
        a, b = 4 * i, 4 * (i + 1)
        faces += [(a, a + 1, b + 1, b), (a + 1, a + 2, b + 2, b + 1), (a + 2, a + 3, b + 3, b + 2), (a + 3, a, b, b + 3)]
    faces += [(3, 2, 1, 0), (4 * segs, 4 * segs + 1, 4 * segs + 2, 4 * segs + 3)]
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x + at[0], y + at[1], z + at[2]) for x, y, z in verts], [], faces)
    for m in mats or ():
        me.materials.append(m)
    if face_mat:
        for i, p in enumerate(me.polygons):
            p.material_index = face_mat(i, p)
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def _export(path, objs, **kw):
    sc = bpy.context.scene
    frame = sc.frame_current
    for o in sc.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    tmp = path + ".%d.tmp.glb" % os.getpid()
    bpy.ops.export_scene.gltf(filepath=tmp, export_format="GLB", use_selection=True, export_apply=False, **kw)
    os.replace(tmp, path)
    sc.frame_current = frame
    for o in objs:
        o.select_set(False)


def _cleanup(objs, actions=()):
    for o in objs:
        data = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if data is not None and data.users == 0:
            (bpy.data.meshes if isinstance(data, bpy.types.Mesh) else bpy.data.armatures if isinstance(data, bpy.types.Armature)
             else bpy.data.cameras if isinstance(data, bpy.types.Camera) else bpy.data.lights).remove(data)
    for a in actions:
        bpy.data.actions.remove(a)


def make_cabinet(path):
    """1 x 0.6 x 1.8 m cabinet, nose (its door) toward +X; a light body, a dark door face, a red top."""
    body, door, top = _mat("cab_body", (0.75, 0.75, 0.72)), _mat("cab_door", (0.04, 0.04, 0.05)), _mat("cab_top", (0.8, 0.08, 0.04))

    def which(i, p):
        c = p.center
        return 1 if c.x > 0.29 else 2 if c.z > 1.79 else 0
    cab = _box("Cabinet", (0.6, 1.0, 1.8), mats=[body, door, top], face_mat=which)
    cd = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("FileCamera", cd)
    cam.location = (3, -3, 2)
    bpy.context.scene.collection.objects.link(cam)
    ld = bpy.data.lights.new("lamp", "POINT")
    ld.energy = 1000
    lamp = bpy.data.objects.new("FileLamp", ld)
    lamp.location = (1, 1, 2.5)
    bpy.context.scene.collection.objects.link(lamp)
    _export(path, [cab, cam, lamp], export_cameras=True, export_lights=True, export_animations=False)
    _cleanup([cab, cam, lamp])
    for m in (body, door, top):
        bpy.data.materials.remove(m)


def make_windmill(path):
    """A 1.6 m post; a hub empty at its top; a rotor bar on the hub. Clip "Spin": the rotor turns once a second."""
    grey = _mat("mill", (0.5, 0.5, 0.5))
    post = _box("Post", (0.16, 0.16, 1.6), at=(0, 0, 0), mats=[grey])
    hub = bpy.data.objects.new("Hub", None)
    hub.location = (0, -0.12, 1.5)
    hub.parent = post
    bpy.context.scene.collection.objects.link(hub)
    rotor = _box("Rotor", (1.4, 0.04, 0.12), at=(0, 0, -0.06), mats=[grey])
    rotor.parent = hub
    rotor.rotation_mode = "XYZ"
    sc = bpy.context.scene
    sc.render.fps = 30
    for f in range(0, 31, 5):
        rotor.rotation_euler = (0.0, f / 30 * 2 * math.pi, 0.0)            # around the hub's y axis (it faces -y)
        rotor.keyframe_insert("rotation_euler", index=1, frame=f)
    act = rotor.animation_data.action
    act.name = "Spin"
    _export(path, [post, hub, rotor], export_animations=True)
    _cleanup([rotor, hub, post], [act])
    bpy.data.materials.remove(grey)


def make_critter(path):
    """A 0.9 m long box body on an armature: bone "Body" (front half) and its child "Tail" (back half).
    Clips: "Wag" (the tail swings, 1 s) and "Hop" (the body rises 15 cm and comes down, 0.8 s)."""
    from mathutils import Quaternion
    sc = bpy.context.scene
    sc.render.fps = 30
    ad_ = bpy.data.armatures.new("rig")
    arm = bpy.data.objects.new("Rig", ad_)
    sc.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    b = ad_.edit_bones.new("Body")
    b.head, b.tail = (0, 0.0, 0.2), (0, 0.4, 0.2)
    t = ad_.edit_bones.new("Tail")
    t.head, t.tail, t.parent = (0, 0.0, 0.2), (0, -0.45, 0.2), b
    bpy.ops.object.mode_set(mode="OBJECT")
    skin = _mat("fur", (0.6, 0.35, 0.15))
    body = _box("Critter", (0.25, 0.9, 0.3), at=(0, 0, 0.05), mats=[skin], segs=6)
    body.parent = arm
    gb, gt = body.vertex_groups.new(name="Body"), body.vertex_groups.new(name="Tail")
    for v in body.data.vertices:
        w = min(max((v.co.y + 0.1) / 0.2, 0.0), 1.0)                   # front: Body, back: Tail, blended across the middle
        if w > 0:
            gb.add([v.index], w, "REPLACE")
        if w < 1:
            gt.add([v.index], 1 - w, "REPLACE")
    md = body.modifiers.new("Armature", "ARMATURE")
    md.object = arm
    arm.animation_data_create()
    acts = []
    for name, frames, key in (("Wag", 30, "tail"), ("Hop", 24, "body")):
        act = bpy.data.actions.new(name)
        arm.animation_data.action = act
        for pb in arm.pose.bones:
            pb.rotation_mode = "QUATERNION"
            pb.location, pb.rotation_quaternion = (0, 0, 0), (1, 0, 0, 0)
        for f in range(0, frames + 1, 3):
            u = f / frames
            if key == "tail":
                pb = arm.pose.bones["Tail"]
                pb.rotation_quaternion = Quaternion((0, 0, 1), 0.6 * math.sin(2 * math.pi * u))
                pb.keyframe_insert("rotation_quaternion", frame=f)
            else:
                pb = arm.pose.bones["Body"]
                pb.location = (0, 0, 0.15 * math.sin(math.pi * u))            # (bone y is along the bone: up is local z)
                pb.keyframe_insert("location", frame=f)
        acts.append(act)
    arm.animation_data.action = None
    for act in acts:                                                     # every action stays exportable
        tr = arm.animation_data.nla_tracks.new()
        tr.name = act.name
        tr.strips.new(act.name, 0, act)
    _export(path, [arm, body], export_animations=True, export_animation_mode="ACTIONS")
    _cleanup([body, arm], acts)
    bpy.data.materials.remove(skin)


def files():
    os.makedirs(DIR, exist_ok=True)
    out = {}
    for name, fn in (("cabinet", make_cabinet), ("windmill", make_windmill), ("critter", make_critter)):
        p = os.path.join(DIR, name + ".glb")
        if not os.path.exists(p):
            fn(p)
        out[name] = p
    return out


# ------------------------------------------------------------------------------------------------ the scene
class Models(Scene):
    duration = 8
    look = NOIR.but(dof=None, fade=(40, 80))

    def build(s):
        F = files()
        # A. a static prop: three materials as tones of one grey; a camera and a light in the file are dropped (log line)
        cab = s.model(F["cabinet"], at=(-2.2, 1.5), fit=1.8, ground=True, forward="+x", paint="tones", name="cabinet",
                      color="#8a8a8a")
        s.log("cabinet size", tuple(round(x, 2) for x in cab.size), "parts", list(cab.parts), "front", cab.anchors["front"])
        cab.color("#c4c4c4", t=4.0, dur=1.5)                               # the tones follow the colour
        s.label(cab, "Cabinet", t=0.5, out=7.5, style="line")             # labels aim at the middle of a model
        s.box((0.3, 0.3, 0.2), at=(-2.2, 1.5, 1.8), color="#555555", name="parcel").rests_on(cab)   # resting ON a model
        # I. the same file again: the mesh is reused, not re-imported; its own colours, see-through, outlined, fades in
        ghost = s.model(F["cabinet"], at=(-3.6, 3.2), rot=30, fit=1.2, ground=True, forward="+x", paint="keep",
                        name="cabinet_keep", alpha=0.6, ink=True)
        ghost.fade_in(t=1.0)
        # B. parts and a node clip: the rotor spins from t = 1 to 5 (cross-fading in and out); the post turns red
        mill = s.model(F["windmill"], at=(1.8, 3.0), ground=True, forward="-y", name="windmill", color="#9a9a9a")
        mill.play("Spin", t=1.0, dur=4.0, speed=0.5)
        mill["Post"].color(RED, t=2.0, dur=1.0)
        mill.part("Ro*").glow(1.0)                                         # a glob (one match here: Rotor)
        s.log("windmill parts", list(mill.parts), "clips", mill.clips)
        # F. skeletal clips: wag, then one hop; it is on a turntable group that turns (parent=)
        table = s.group(at=(0.4, 0.2), name="turntable")
        table.rotate(40, t=0, dur=8, ease="linear")
        critter = s.model(F["critter"], fit=0.9, fit_axis="y", ground=True, forward="+y", name="critter", color=AMBER,
                          mat="flat", parent=table)
        critter.play("Wag", t=0.0, dur=3.0).play("Hop", t=3.2, loop=False).play("Wag", t=4.5, speed=2.0)
        critter.rests_on(t=0, out=3.1)                                     # G. one body for support (lint + physics)
        critter.pop_in(t=0.3)
        # A. walk() routes around a model; a person who insists on walking through it is flagged (on purpose)
        s.person(at=(-4.4, 1.5), color=WHITE).walk((-0.7, 1.5), t=0.5, dur=4.0)
        s.person(at=(-2.2, -0.4), color=AMBER).walk((-2.2, 3.6), t=4.0, dur=3.0, avoid=False)
        # D / C. errors say what to do
        for kw in (dict(path="nowhere/thing.glb"), dict(path="thing.blend"), dict(path=F["cabinet"], fit=1, scale=2),
                   dict(path=F["cabinet"], forward="up")):
            try:
                path = kw.pop("path")
                s.model(path, **kw)
            except (FileNotFoundError, ValueError) as e:
                s.log("error:", str(e).splitlines()[0])
        for bad in (lambda: mill.play("Run"), lambda: mill.part("Wheel")):
            try:
                bad()
            except KeyError as e:
                s.log("error:", str(e))
        s.cam.set(pos=(4.5, -7.0, 3.2), look=(-0.6, 1.4, 0.8), lens=35)
        s.cam.cut(5.5, pos=(4, -4, 2), look=(0, 0, 0), lens=50)
        s.cam.frame([critter, mill], az=-20, el=18, lens=45, t=5.5)        # cam.frame sees the model's meshes
