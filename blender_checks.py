"""Shared checks for the generated scene and re-opened Blender files."""

from itertools import combinations

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

EPS = 1e-5  # metres, for Blender's single-precision world coordinates
MIN_SWING_GAP = 0.05

# Parts of one assembly may meet or overlap (e.g. the WC and its tank).
# Ignore soft accessories, plants' foliage, and other decorative details.
SECOND = {
    "bed": ("Recessed base", "Walnut frame", "Headboard", "Mattress", "Duvet"),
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


def bounds(obj):
    corners = [obj.matrix_world @ Vector(v) for v in obj.bound_box]
    return tuple((min(axis), max(axis)) for axis in zip(*corners))


def check_room(collection, groups, west, east, door, hall):
    """Conservative world-axis boxes for this rectangular floor plan."""
    walls = (west, east, "hall", "north")
    left = bounds(bpy.data.objects[west])[0][1]
    right = bounds(bpy.data.objects[east])[0][0]
    bottom = bounds(bpy.data.objects["hall"])[1][1]
    top = bounds(bpy.data.objects["north"])[1][0]
    parts = {name: group for group, names in groups.items() for name in names}
    found = set()
    boxes = []
    # Reserve the entire square containing the inward 90° swing, starting
    # at the room-side face of the hall wall, not its centreline.
    opening = next(op for op in hall["openings"] if op["id"] == door)
    width = opening["width"]
    hinge = hall["a"][0] + opening["at"] - width / 2
    swing_end = bottom + width
    nearest = float("inf")
    for obj in bpy.data.collections[collection].objects:
        name = obj.name.partition(".")[0]
        if name not in parts:
            continue
        found.add(name)
        box = bounds(obj)
        (x0, x1), (y0, y1), _ = box
        for wall, gap in zip(walls, (x0 - left, right - x1, y0 - bottom, top - y1)):
            if gap < -EPS:
                raise ValueError(f"{obj.name} crosses {wall} by {-gap:.4f} m")
        if x1 > hinge - MIN_SWING_GAP and x0 < hinge + width + MIN_SWING_GAP:
            gap = y0 - swing_end
            if gap < MIN_SWING_GAP - EPS:
                raise ValueError(f"{door} clearance to {obj.name} is {gap:.4f} m")
            nearest = min(nearest, gap)
        boxes.append((parts[name], obj.name, box))
    if missing := parts.keys() - found:
        raise ValueError(f"Missing {collection} furniture: {sorted(missing)}")
    for (group, name, box), (other_group, other, other_box) in combinations(boxes, 2):
        if group == other_group:
            continue
        if all(min(b, d) - max(a, c) > EPS for (a, b), (c, d) in zip(box, other_box)):
            raise ValueError(f"{name} intersects {other}")
    print(f"PASS {collection} furniture, {door} swing clearance {nearest:.3f} m")


def validate_scene(plan):
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    hall = next(w for w in plan["walls"] if w["id"] == "hall")
    check_room("06  /  Bathroom", BATH, "main-bath", "divider", "bath-door", hall)
    check_room(
        "05  /  Secondary bedroom", SECOND, "divider", "east", "second-door", hall
    )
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
