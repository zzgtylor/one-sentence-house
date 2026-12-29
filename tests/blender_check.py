import json
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

for path in sys.argv[sys.argv.index("--") + 1 :]:
    d = Path(path).resolve()
    plan = json.loads((d / "after.json").read_text())
    bpy.ops.wm.open_mainfile(filepath=str(d / "house.blend"))
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    divider = next(w for w in plan["walls"] if w["id"] == "divider")
    x = divider["a"][0]
    divider_obj = bpy.data.objects["divider"]
    assert abs(divider_obj.location.x - x) < 1e-4
    xs = [(divider_obj.matrix_world @ Vector(v)).x for v in divider_obj.bound_box]
    print("World X extent", min(xs), max(xs), "local XYZ", list(divider_obj.dimensions))
    assert abs(max(xs) - min(xs) - plan["thickness"]) < 1e-4
    for w in plan["walls"]:
        for op in w["openings"]:
            if op["kind"] != "window":
                continue
            sill = bpy.data.objects[op["id"] + " sill"]
            assert abs(sill.location.z - sill.dimensions.z / 2 - op["sill"]) < 1e-4
            assert abs(sill.dimensions.x - op["width"]) < 1e-4
    print("PASS openings and divider", x)
    for cam in ["hero", "overhead"]:
        points = [
            world_to_camera_view(scene, bpy.data.objects[cam], Vector((i, j, k)))
            for i in [-0.1, 10.1]
            for j, k in [(-0.1, -0.4), (8.1, 2.8)]
        ]
        print(cam, [(round(p.x, 3), round(p.y, 3)) for p in points])
        assert all(0.01 < p.x < 0.99 and 0.01 < p.y < 0.99 for p in points)
    for name in ["Writing desk", "Display", "Panel"]:
        o = bpy.data.objects[name]
        for b in o.bound_box:
            p = world_to_camera_view(
                scene, bpy.data.objects["detail"], o.matrix_world @ Vector(b)
            )
            assert 0.01 < p.x < 0.99 and 0.01 < p.y < 0.99
    print("PASS framing", x)
    bath_door = next(
        op for w in plan["walls"] for op in w["openings"] if op["id"] == "bath-door"
    )
    top = bpy.data.objects["Marble"]
    front = min((top.matrix_world @ Vector(corner)).y for corner in top.bound_box)
    assert front - (4 + bath_door["width"]) >= 0.05, (
        "Vanity overlaps the open bathroom door"
    )
    print("PASS bathroom swing clearance", round(front - 4 - bath_door["width"], 3))
