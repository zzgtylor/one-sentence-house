"""Shared checks for the generated scene and re-opened Blender files."""

from itertools import combinations, product

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

EPS = 1e-5  # metres, for Blender's single-precision world coordinates
MIN_SWING_GAP = 0.05

# Parts of one assembly may meet or overlap (e.g. the WC and its tank).
# Ignore soft accessories, plants' foliage, and other decorative details.
BED = {
    "bed": ("Recessed base", "Walnut frame", "Headboard", "Mattress", "Duvet"),
}
SLEEPING = {
    **BED,
    "tables": ("Bedside table", "Drawer"),
    "planter": ("Ceramic pot",),
}
STUDY = {
    **BED,
    "nightstand": ("Nightstand",),
    "desk": ("Writing desk", "Trestle", "Laptop", "Display", "Panel"),
    "chair": ("Seat", "Chair back", "Chair support"),
    "planter": ("Ceramic pot",),
}
BATH = {
    "vanity": ("Vanity", "Marble", "Vessel", "Tap", "Spout", "Ceramic pot"),
    "toilet": ("WC", "Lid", "Cistern", "Flush"),
    "shower": (
        "Shower screen",
        "Shower jamb",
        "Shower rail",
        "Rain shower",
        "Slatted shower floor",
        "Shower pipe",
    ),
}


PRIMARY = "04  /  Primary bedroom"
THIRD = "04b  /  Third bedroom"
SECONDARY = "05  /  Secondary bedroom"
LIVING = ("07  /  Lounge", "08  /  Dining room", "09  /  Kitchen", "09b  /  Tall unit")
COMMON = {
    "sofa": ("Sofa base", "Sofa seat", "Sofa back", "Arm"),
    "tables": ("Coffee table", "Pedestal"),
    "dining": ("Dining table", "Table foot"),
    "chairs": ("Seat", "Chair back", "Chair support"),
    "kitchen": ("Kitchen plinth", "Kitchen cabinet", "Worktop", "Sink", "Induction"),
    "fridge": ("Tall unit", "Fridge", "Handle"),
    "planter": ("Ceramic pot",),
}


def bounds(obj):
    corners = [obj.matrix_world @ Vector(v) for v in obj.bound_box]
    return tuple((min(axis), max(axis)) for axis in zip(*corners))


def check_room(collections, groups, west, east, door, walls):
    """Conservative world-axis boxes for this rectangular floor plan."""
    living = door == "entry"
    south, north = ("south", "hall") if living else ("hall", "north")
    sides = (west, east, south, north)
    left = bounds(bpy.data.objects[west])[0][1]
    right = bounds(bpy.data.objects[east])[0][0]
    bottom = bounds(bpy.data.objects[south])[1][1]
    top = bounds(bpy.data.objects[north])[1][0]
    parts = {name: group for group, names in groups.items() for name in names}
    found = set()
    boxes = []
    # Reserve the entire square containing the inward 90° swing, starting
    # at the room-side face of the hall wall, not its centreline.
    host = walls[south]
    opening = next(op for op in host["openings"] if op["id"] == door)
    width = opening["width"]
    hinge = host["a"][0] + opening["at"] - width / 2
    swing_end = bottom + width
    nearest = float("inf")
    objects = (obj for c in collections for obj in bpy.data.collections[c].objects)
    for obj in objects:
        name = obj.name.partition(".")[0]
        if name not in parts:
            continue
        found.add(name)
        box = bounds(obj)
        (x0, x1), (y0, y1), _ = box
        for wall, gap in zip(sides, (x0 - left, right - x1, y0 - bottom, top - y1)):
            if gap < -EPS:
                raise ValueError(f"{obj.name} crosses {wall} by {-gap:.4f} m")
        # Separating distance along the clearest axis of the swing square.
        gap = max(hinge - x1, x0 - (hinge + width), y0 - swing_end)
        if gap < MIN_SWING_GAP - EPS:
            raise ValueError(f"{door} clearance to {obj.name} is {gap:.4f} m")
        nearest = min(nearest, gap)
        # Reserve a clear approach to each north-side doorway from the lounge.
        if living and top - y1 < 0.70 - EPS:
            for op in walls["hall"]["openings"]:
                half = op["width"] / 2 + MIN_SWING_GAP
                if x1 > op["at"] - half and x0 < op["at"] + half:
                    raise ValueError(f"{obj.name} blocks approach to {op['id']}")
        boxes.append((parts[name], obj.name, box))
    if missing := parts.keys() - found:
        raise ValueError(f"Missing {collections} furniture: {sorted(missing)}")
    for (group, name, box), (other_group, other, other_box) in combinations(boxes, 2):
        if group == other_group:
            continue
        if all(min(b, d) - max(a, c) > EPS for (a, b), (c, d) in zip(box, other_box)):
            raise ValueError(f"{name} intersects {other}")
    print(f"PASS {collections[0]} furniture, {door} swing clearance {nearest:.3f} m")


def validate_scene(plan):
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    walls = {w["id"]: w for w in plan["walls"]}
    rooms = {r["id"]: r["rect"] for r in plan["rooms"]}
    count = plan.get("bedrooms", 2)
    focus = plan.get("focus", "second")
    check_room(
        ("06  /  Bathroom",),
        BATH,
        "west" if count == 1 else "main-bath",
        "divider",
        "bath-door",
        walls,
    )
    check_room(
        (PRIMARY if focus == "main" else SECONDARY,),
        STUDY,
        "divider",
        "east",
        focus + "-door",
        walls,
    )
    for name, layer, west, east in (
        ("main", PRIMARY, "third-main" if count == 3 else "west", "main-bath"),
        ("third", THIRD, "west", "third-main"),
    ):
        if name == focus or name not in rooms:
            continue
        groups = SLEEPING.copy()
        if rooms[name][2] - rooms[name][0] >= 4.4:
            groups.update(
                wardrobe=("Wardrobe", "Pull"), bench=("Bench", "Bench cushion")
            )
        check_room((layer,), groups, west, east, name + "-door", walls)
    common = COMMON.copy()
    if count > 1:
        common["armchair"] = ("Reading chair", "Barrel chair")
        if rooms.get("third", rooms["main"])[2] >= 4.4:
            common["tv"] = ("Media console", "Cabinet", "Television", "Screen", "Stand")
    check_room(LIVING, common, "west", "east", "entry", walls)
    divider = walls["divider"]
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
            for i, j, k in product(
                (-0.1, plan["width"] + 0.1),
                (-0.1, plan["depth"] + 0.1),
                (-0.42, plan["wallHeight"]),
            )
        ]
        print(cam, [(round(p.x, 3), round(p.y, 3)) for p in points])
        assert all(0.01 < p.x < 0.99 and 0.01 < p.y < 0.99 for p in points)
    assert abs(bpy.data.objects["Plinth"].dimensions.x - plan["width"] - 0.2) < EPS
    for name in ["Writing desk", "Display", "Panel"]:
        o = bpy.data.objects[name]
        for b in o.bound_box:
            p = world_to_camera_view(
                scene, bpy.data.objects["detail"], o.matrix_world @ Vector(b)
            )
            assert 0.01 < p.x < 0.99 and 0.01 < p.y < 0.99
    print("PASS framing", x)
