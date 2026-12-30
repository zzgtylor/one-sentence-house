"""Exercise both Pascal readbacks without a network, a token, or a model."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import house

EXAMPLE = Path(__file__).resolve().parents[1] / "example"


def read(name):
    return json.loads((EXAMPLE / f"{name}.json").read_text(encoding="utf8"))


def nodes(scene, kind):
    return [n for n in scene["nodes"].values() if n["type"] == kind]


def second_area(plan):
    return next(r["area"] for r in plan["rooms"] if r["id"] == "second")


def replay(tmp_path, final, *, goal=14, version=2, lookup_noise=0):
    initial = read("initial")
    first = house.plan(house.SAMPLE, 7)
    scenes = iter((initial, final))
    ids = [str(i) for i in range(len(first["walls"]))]

    async def call(tool, **kw):
        if tool in ("add_window", "add_door"):
            return {"clamped": False, tool[4:] + "Id": "opening"}
        if tool == "get_zones":
            zones = nodes(read("initial"), "zone")
            zones[0]["polygon"][0][0] -= lookup_noise
            return {"zones": zones}
        if tool == "apply_patch":
            return {}
        if tool == "get_scene":
            return next(scenes)
        if tool == "verify_scene":
            return {"valid": True, "hasIssues": False}
        if tool == "get_project_status":
            return {"version": 1}
        if tool == "save_scene":
            assert kw["expectedVersion"] == 1 and kw["publish"] is False
            return {"version": 2, "id": "sample"}
        if tool == "load_scene":
            return {"version": version, "id": "sample"}
        raise AssertionError(tool)

    args = SimpleNamespace(out=tmp_path, prompt=house.SAMPLE)
    brief = house.validate(read("brief") | {"minSecond": goal})
    return asyncio.run(
        house.complete(args, brief, call, "sample", first, ids, "level", "floor")
    )


def test_receipt_reports_reloaded_polygon_not_requested_value(tmp_path):
    scene = read("scene")
    for zone in nodes(scene, "zone"):
        for point in zone["polygon"]:
            if point[0] == 6.5:
                point[0] -= 1e-10
    record = replay(tmp_path, scene)
    actual = second_area(json.loads((tmp_path / "after.json").read_text()))
    assert record["after"] == actual
    assert 14 < actual < 14.000001


def test_independent_minimum_check(tmp_path, monkeypatch):
    # Simulate a buggy solver and a Pascal graph that agrees with it.
    monkeypatch.setattr(house, "adjust", lambda measured, target, start: 6.5)
    with pytest.raises(ValueError, match="minimum"):
        replay(tmp_path, read("scene"), goal=15)
    assert not (tmp_path / "after.json").exists()


def test_version_mismatch(tmp_path):
    with pytest.raises(ValueError, match="version"):
        replay(tmp_path, read("scene"), version=3)


def test_no_motion_for_roundoff(tmp_path):
    assert house.adjust(12 - 1e-10, 12) == 7
    assert replay(tmp_path, read("initial"), goal=12)["westMetres"] == 0


@pytest.mark.parametrize("eps", [1e-10, 0.001])
def test_roundoff_during_zone_lookup(tmp_path, eps):
    if eps < 1e-6:
        assert replay(tmp_path, read("scene"), lookup_noise=eps)["after"] == 14
    else:
        with pytest.raises(ValueError, match="zone"):
            replay(tmp_path, read("scene"), lookup_noise=eps)


@pytest.mark.parametrize("eps", [1e-10, 0.001])
@pytest.mark.parametrize(
    "item", ["wall", "section", "position", "width", "sill", "zone"]
)
def test_tolerance_limits(eps, item):
    graph = read("scene")
    wall = nodes(graph, "wall")[0]
    window = nodes(graph, "window")[0]
    if item == "wall":
        wall["start"][0] += eps
    elif item == "section":
        wall["thickness"] += eps
    elif item == "position":
        window["position"][0] += eps
    elif item == "width":
        window["width"] += eps
    elif item == "sill":
        window["position"][1] += eps
    else:
        nodes(graph, "zone")[0]["polygon"][0][0] += eps
    expected = house.plan(house.SAMPLE, 6.5)
    if eps < 1e-6:
        house.verify_geometry(expected, graph)
    else:
        with pytest.raises(ValueError):
            house.verify_geometry(expected, graph)


@pytest.mark.parametrize(
    "error", ["extra_wall", "duplicate_zone", "hole", "nan", "dent"]
)
def test_reject_bad_geometry(error):
    graph = read("scene")
    zone = nodes(graph, "zone")[0]
    if error == "extra_wall":
        graph["nodes"]["extra"] = nodes(graph, "wall")[0].copy()
    elif error == "duplicate_zone":
        nodes(graph, "zone")[1]["name"] = zone["name"]
    elif error == "hole":
        zone["holes"] = [[[1, -6], [2, -6], [1, -5]]]
    elif error == "nan":
        zone["polygon"][1][1] = float("nan")
    else:
        zone["polygon"].insert(1, [2, -7.99])
    with pytest.raises(ValueError):
        house.verify_geometry(house.plan(house.SAMPLE, 6.5), graph)


def test_deep_notch_smaller_than_area_tolerance():
    scene = read("scene")
    room = next(z for z in nodes(scene, "zone") if z["name"] == "次卧")
    room["polygon"][1:1] = [[8.25, -8], [8.25, -6], [8.250005, -8]]
    with pytest.raises(ValueError, match="boundary"):
        house.verify_geometry(house.plan(house.SAMPLE, 6.5), scene)


@pytest.mark.parametrize(
    "field,wrong",
    [
        ("hingesSide", "right"),
        ("swingDirection", "outward"),
        ("doorType", "sliding"),
        ("leafCount", 2),
    ],
)
def test_reject_swing_inconsistent_with_film(field, wrong):
    scene = read("scene")
    door = next(d for d in nodes(scene, "door") if d["name"] == "bath-door")
    door[field] = wrong
    with pytest.raises(ValueError, match="bath-door"):
        house.verify_geometry(house.plan(house.SAMPLE, 6.5), scene)


@pytest.mark.parametrize(
    "field,value",
    [
        ("position", [200, 0, 0]),
        ("rotation", [0, 3.14159, 0]),
    ],
)
def test_reloaded_building_transform(tmp_path, field, value):
    final = read("scene")
    nodes(final, "building")[0][field] = value
    with pytest.raises(ValueError, match="building"):
        replay(tmp_path, final)
    assert not (tmp_path / "after.json").exists()
