"""Re-open each saved model and apply the same checks used before rendering."""

import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blender_checks import validate_scene

for path in sys.argv[sys.argv.index("--") + 1 :]:
    d = Path(path).resolve()
    plan = json.loads((d / "after.json").read_text())
    bpy.ops.wm.open_mainfile(filepath=str(d / "house.blend"))
    validate_scene(plan)
