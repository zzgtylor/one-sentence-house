"""Run in Blender with -- RUN_DIR [RUN_DIR ...] for fresh after.json fixtures."""

import runpy
import sys
from pathlib import Path

import bpy

root = Path(__file__).resolve().parents[1]
runs = sys.argv[sys.argv.index("--") + 1 :]
if not runs:
    raise ValueError("Provide at least one fixture directory")


def part(collection, name, index=0):
    objects = bpy.data.collections[collection].objects
    return [obj for obj in objects if obj.name.partition(".")[0] == name][index]


def expect_collision(obj, axis, offset, message):
    if isinstance(obj, str):
        obj = bpy.data.objects[obj]
    old = obj.location.copy()
    try:
        obj.location[axis] += offset
        validate_scene(plan)
    except ValueError as exc:
        assert message in str(exc), str(exc)
    else:
        raise AssertionError(f"Missed {obj.name} collision")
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
    bedrooms = plan.get("bedrooms", 2)
    primary = "04  /  Primary bedroom"
    focus = primary if bedrooms == 1 else "05  /  Secondary bedroom"
    west = next(r["rect"][0] for r in plan["rooms"] if r["id"] == "bath")
    assert (
        len([o for o in bpy.data.objects if o.name.startswith("Mattress")]) == bedrooms
    )
    # Recreate the old 4.3 cm gap at the bathroom-side face of the hall wall.
    expect_collision("Marble", 1, -0.07, "bath-door")
    expect_collision("Vanity", 1, -0.10, "bath-door")
    expect_collision("Marble", 1, 0.19, "Shower")
    expect_collision("Cistern", 0, 0.02, "divider")
    expect_collision(part(focus, "Headboard"), 0, -0.05, "divider")
    divider = bpy.data.objects["divider"].location.x
    trestle = part(focus, "Trestle", 1)
    pot = part(focus, "Ceramic pot")
    expect_collision(trestle, 0, divider + 2.47 - trestle.location.x, "Walnut frame")
    expect_collision(pot, 0, divider + 2.42 - pot.location.x, "Walnut frame")
    expect_collision("Nightstand", 1, 0.21 if bedrooms == 1 else 0.3, "Walnut frame")
    expect_collision("WC", 0, west + 1.18 - divider, "Vanity")
    if bedrooms > 1:
        expect_collision(part(primary, "Mattress"), 1, 0.25, "north")
    if bedrooms == 3:
        expect_collision(part("04b  /  Third bedroom", "Mattress"), 1, 0.25, "north")
    entry = bpy.data.objects["entry threshold"]
    arm = part("07  /  Lounge", "Arm", 1)
    expect_collision(arm, 0, entry.location.x - arm.location.x, "entry")
    expect_collision("Worktop", 0, 0.05, "east")
    expect_collision("Vanity", 0, -0.03, "west" if bedrooms == 1 else "main-bath")
    # A chair can block the approach without intruding into the room itself.
    door = bpy.data.objects["main-door threshold"]
    seat = part("08  /  Dining room", "Seat")
    saved = seat.location.copy()
    try:
        seat.location.x = door.location.x
        expect_collision(
            seat, 1, 3.53 - seat.location.y, "blocks approach to main-door"
        )
    finally:
        seat.location = saved
    validate_scene(plan)
    print("PASS collision regressions", directory)
