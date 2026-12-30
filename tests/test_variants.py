import asyncio
import json
import os
import sys

import pytest

import house
from layouts import brief_for


@pytest.mark.parametrize(
    "bedrooms,area,goal",
    [
        (1, 44, 12),
        (1, 52, 18),
        (1, 64, 14),
        (2, 68, 12.5),
        (2, 88, 14),
        (3, 90, 15),
        (3, 112, 14),
        (3, 128, 13.5),
    ],
)
def test_explicit_cli(monkeypatch, tmp_path, bedrooms, area, goal):
    seen = []

    async def record(args, brief, key):
        seen.append((args, brief))

    out = tmp_path / "plan"
    monkeypatch.setattr(house, "run", record)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "house.py",
            "--area",
            str(area),
            "--bedrooms",
            str(bedrooms),
            "--minimum",
            str(goal),
            "--out",
            str(out),
            "--plan-only",
        ],
    )
    house.main()
    args, brief = seen[0]
    assert args.fixture and not args.hosted
    assert brief == brief_for(bedrooms, area, goal)
    assert (
        f"{area}平方米" in args.prompt
        and ("主卧" if bedrooms == 1 else "次卧") in args.prompt
    )
    assert json.loads((out / "brief.json").read_text())["bedrooms"] == bedrooms


@pytest.mark.parametrize(
    "flags",
    [
        ["--area", "80"],
        ["--bedrooms", "2"],
        ["--minimum", "14"],
        ["--area", "40", "--bedrooms", "1"],
        ["--area", "112", "--bedrooms", "1"],
        ["--area", "68", "--bedrooms", "2", "--fixture"],
        ["--area", "90", "--bedrooms", "3", "other"],
    ],
)
def test_bad_flags_before_writes(monkeypatch, tmp_path, flags):
    out = tmp_path / "plan"
    monkeypatch.setattr(sys, "argv", ["house.py", "--out", str(out), *flags])
    with pytest.raises(SystemExit):
        house.main()
    assert not out.exists()


@pytest.mark.parametrize("beds,size", [(1, 45), (2, 88), (3, 112)])
def test_project_title_and_wall_count(tmp_path, beds, size):
    from types import SimpleNamespace

    class Stop(Exception):
        pass

    brief = brief_for(beds, size)

    async def capture(tool, **kw):
        if tool == "create_project":
            assert brief.title in kw["name"]
            assert kw["isPrivate"]
            return {"projectId": "test", "editorUrl": "test"}
        if tool == "place_building":
            assert kw["outline"] == [[0, 0], [size / 8, 0], [size / 8, -8], [0, -8]]
            return {"fit": "buildable"}
        assert tool == "run_batch" and len(kw["calls"]) == 5 + beds
        raise Stop()

    with pytest.raises(Stop):
        asyncio.run(
            house.build(SimpleNamespace(out=tmp_path, prompt="测试"), brief, capture)
        )


@pytest.mark.skipif(os.getenv("PASCAL_TEST") != "1", reason="requires npm ci")
@pytest.mark.parametrize(
    "beds,area,goal",
    [
        (1, 44, 15),
        (1, 45, 12),
        (1, 52, 18),
        (1, 64, 25),
        (2, 68, 15),
        (2, 88, 14),
        (2, 96, 12),
        (3, 90, 15),
        (3, 91, 13.5),
        (3, 112, 14),
        (3, 128, 12),
    ],
)
def test_local_round_trip(tmp_path, beds, area, goal):
    from types import SimpleNamespace

    brief = brief_for(beds, area, goal)
    args = SimpleNamespace(out=tmp_path, prompt="验证户型", fixture=True, hosted=False)
    asyncio.run(house.run(args, brief, ""))

    def read(key):
        return json.loads((tmp_path / f"{key}.json").read_text())

    record = read("receipt")
    rooms = read("after")["rooms"]
    assert record["verified"] and record["bedrooms"] == beds
    assert record["totalArea"] == sum(r["area"] for r in rooms) == area
    assert len(rooms) == beds + 2
    assert record["after"] == max(brief.base, goal)
    assert record["westMetres"] == max(0, goal - brief.base) / 4
    assert record["focus"] == brief.focus
    assert record["tools"][:3] == ["create_project", "place_building", "run_batch"]
    assert (
        len([n for n in read("scene")["nodes"].values() if n["type"] == "door"])
        == beds + 2
    )


def test_refuse_lot_overflow_before_walls(tmp_path):
    from types import SimpleNamespace

    async def capture(tool, **kw):
        if tool == "create_project":
            return {"projectId": "test", "editorUrl": "test"}
        assert tool == "place_building"
        return {"fit": "outside"}

    with pytest.raises(ValueError, match="lot"):
        asyncio.run(
            house.build(
                SimpleNamespace(out=tmp_path, prompt="test"), brief_for(3, 128), capture
            )
        )


@pytest.mark.parametrize("beds,area,goal", [(1, 52, 18), (2, 88, 14), (3, 112, 14)])
def test_published_plans_match_pascal_snapshots(beds, area, goal):
    root = house.ROOT / "examples" / f"{area}m2-{beds}br"

    def read(key):
        return json.loads((root / f"{key}.json").read_text(encoding="utf8"))

    brief = brief_for(beds, area, goal)
    assert house.validate(read("brief")) == brief
    receipt = read("receipt")
    assert receipt["verified"] and receipt["mode"] == "local"
    assert receipt["totalArea"] == area and receipt["focus"] == brief.focus
    assert receipt["target"] == goal and receipt["westMetres"] == 0.5
    assert read("checks")["valid"] and not read("checks")["hasIssues"]
    for phase, snapshot, moved in (("before", "initial", 0), ("after", "scene", 0.5)):
        graph = read(snapshot)
        plan = read(phase)
        assert house.building_position(graph) == [-brief.width / 2, 0, 4]
        expected = house.make_plan(brief, plan["prompt"], brief.start - moved)
        assert house.verify_geometry(expected, graph) == plan
        rooms = {r["id"]: r["area"] for r in plan["rooms"]}
        assert sum(rooms.values()) == area
        assert rooms[brief.focus] == receipt[phase] == brief.base + moved * 4
