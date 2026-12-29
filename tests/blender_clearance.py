"""Run in Blender with -- RUN_DIR [RUN_DIR ...] for fresh after.json fixtures."""

import runpy
import sys
from pathlib import Path

import bpy

root = Path(__file__).resolve().parents[1]
runs = sys.argv[sys.argv.index("--") + 1 :]
if not runs:
    raise ValueError("Provide at least one fixture directory")


def expect_collision(name, axis, offset, message):
    obj = bpy.data.objects[name]
    old = obj.location.copy()
    try:
        obj.location[axis] += offset
        validate_scene(plan)
    except ValueError as exc:
        assert message in str(exc), str(exc)
    else:
        raise AssertionError(f"Missed {name} collision")
    finally:
        obj.location = old


for directory in runs:
    path = Path(directory).resolve()
    assert set(path.iterdir()) == {path / "after.json"}, "Use a fresh fixture directory"
    sys.argv = ["blender", "--", str(path), "--check-only"]
    model = runpy.run_path(str(root / "render.py"))
    assert set(path.iterdir()) == {path / "after.json"}, "Check-only wrote output"
    plan = model["plan"]
    validate_scene = model["validate_scene"]
    # Recreate the old 4.3 cm gap at the bathroom-side face of the hall wall.
    expect_collision("Marble", 1, -0.07, "bath-door")
    expect_collision("Vanity", 1, -0.10, "bath-door")
    expect_collision("Marble", 1, 0.19, "Shower")
    expect_collision("Cistern", 0, 0.02, "divider")
    expect_collision("Headboard.001", 0, -0.05, "divider")
    divider = bpy.data.objects["divider"].location.x
    expect_collision("Trestle.001", 0, divider - 7.10, "Walnut frame")
    expect_collision("Ceramic pot.001", 0, divider - 7.08, "Walnut frame")
    expect_collision("Nightstand", 1, 0.3, "Walnut frame")
    expect_collision("WC", 0, 5.68 - divider, "Vanity")
    validate_scene(plan)
    print("PASS collision regressions", directory)
