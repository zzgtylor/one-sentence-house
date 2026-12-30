"""Re-open each saved model and apply the same checks used before rendering."""

import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_checks import validate_scene

paths = sys.argv[sys.argv.index("--") + 1 :]
if not paths:
    raise ValueError("Provide at least one saved model directory")

for path in paths:
    d = Path(path).resolve()
    plan = json.loads((d / "after.json").read_text())
    bpy.ops.wm.open_mainfile(filepath=str(d / "house.blend"))
    validate_scene(plan)
    if "bedrooms" in plan:
        sill = bpy.data.objects["kitchen sill"]
        cabinet = bpy.data.objects["Kitchen cabinet"]
        inner_edge = sill.location.x - sill.dimensions.y / 2
        back = cabinet.location.x + cabinet.dimensions.x / 2
        assert inner_edge >= back, "Kitchen sill intersects the cabinet"
        print("PASS kitchen sill gap", round(inner_edge - back, 4))
    print("PASS reloaded model", path)
