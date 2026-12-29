# SPDX-License-Identifier: MIT
"""Run in Blender background mode with the JSON response from /api/model.

blender -b --factory-startup --python-exit-code 1 -P check_cameras.py -- sample.json [addon.zip]
"""
import json
from pathlib import Path
import sys
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

args = sys.argv[sys.argv.index("--")+1:]
sys.path.insert(0, args[1] if len(args) > 1 else str(Path(__file__).parent))
import farmhouse_plan_to_blender as addon

addon.register()
context = bpy.context
scene = context.scene
original = scene.camera
sample = json.loads(Path(args[0]).read_text(encoding="utf8"))


def check(aspect, offset):
    scene.render.resolution_x, scene.render.resolution_y = aspect
    result = addon.farmhouse_ops.import_plan_scene(scene, sample, "sample-plan.pdf")
    root = result["root"]
    root.location = (offset, -offset, 2)
    root.scale = (1.25,) * 3
    root.rotation_euler.z = .46
    component = next(obj for obj in root.children if obj.type == "MESH")
    context.view_layer.objects.active = component
    context.view_layer.update()
    assert bpy.ops.farmhouse.plan_cameras() == {"FINISHED"}
    assert scene.camera == original
    context.view_layer.update()
    cameras = {obj["farmhouse_view"]: obj for obj in root.children if obj.type == "CAMERA"}
    assert len(cameras) == 5
    corners = [obj.matrix_world @ Vector(v) for obj in root.children_recursive
               if obj.type == "MESH" for v in obj.bound_box]
    for key, cam in cameras.items():
        scene.farmhouse_settings.local_view = key
        assert bpy.ops.farmhouse.activate_view() == {"FINISHED"}
        assert scene.camera == cam
        for v in corners:
            x, y, z = world_to_camera_view(scene, cam, v)
            assert .04 <= x <= .96 and .04 <= y <= .96, (key, x, y, z)
            assert cam.data.clip_start <= z <= cam.data.clip_end
    scene.farmhouse_settings.local_view = "southwest"
    assert bpy.ops.farmhouse.activate_view() == {"FINISHED"}
    moved = cameras["south"]
    moved.location.x += .5
    pos = moved.location.copy()
    bpy.data.objects.remove(cameras["west"], do_unlink=True)
    assert bpy.ops.farmhouse.plan_cameras() == {"FINISHED"}
    assert bpy.ops.farmhouse.plan_cameras() == {"FINISHED"}
    assert moved.location == pos
    assert len([c for c in root.children if c.type == "CAMERA"]) == 5
    assert scene.camera == cameras["southwest"]
    scene.camera = original
    print("PASS", aspect, "meshes", result["objects"], "corners", len(corners))


check((1600, 900), 24)
check((900, 1600), -24)
addon.unregister()
print("PASS cameras", bpy.app.version_string)
