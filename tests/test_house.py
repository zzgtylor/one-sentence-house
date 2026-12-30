import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from house import SAMPLE, adjust, extract, plan, validate
from layouts import brief_for


def test_template():
    first = plan(SAMPLE, 7)
    assert [r["area"] for r in first["rooms"]] == [40, 18, 10, 12]
    assert len(first["walls"]) == 7
    assert sum(len(w["openings"]) for w in first["walls"]) == 13


@pytest.mark.parametrize("goal,expected", [(12, 7), (13, 6.75), (14, 6.5), (15, 6.25)])
def test_slide(goal, expected):
    assert adjust(12, goal) == expected
    after = plan(SAMPLE, expected)
    assert sum(r["area"] for r in after["rooms"]) == 80
    assert after["rooms"][-1]["area"] == goal
    assert after["rooms"][2]["area"] == 22 - goal


@pytest.mark.parametrize(
    "bad",
    [
        {"bedrooms": 3},
        {"width": 12.125},
        {"southLiving": False},
        {"minSecond": 16},
        {"minSecond": -2},
        {"minSecond": True},
    ],
)
def test_refuse_unsupported_requests(bad):
    with pytest.raises(ValueError):
        validate(
            {
                "width": 10,
                "depth": 8,
                "bedrooms": 2,
                "southLiving": True,
                "minSecond": 14,
            }
            | bad
        )


def test_invalid_ai_output(monkeypatch):
    monkeypatch.setattr(
        "httpx.post",
        lambda *a, **kw: httpx.Response(
            200,
            json={"message": {"content": "{}"}},
            request=httpx.Request("POST", "http://localhost"),
        ),
    )
    with pytest.raises(ValueError):
        extract(SAMPLE, "test")


@pytest.mark.skipif(not os.getenv("PASCAL_TEST"), reason="requires npm ci")
def test_local_pascal(tmp_path):
    out = tmp_path / "run"
    cmd = [
        sys.executable,
        str(Path(__file__).resolve().parents[1] / "house.py"),
        "--fixture",
        "--out",
        str(out),
        "--plan-only",
    ]
    subprocess.run(cmd, check=True, timeout=120)

    def read(name):
        return json.loads((out / f"{name}.json").read_text())

    receipt = read("receipt")
    assert receipt["verified"] and receipt["mode"] == "local"
    assert {"apply_patch", "get_scene", "load_scene"} <= set(receipt["tools"])
    assert read("before")["rooms"][-1]["area"] == 12
    assert read("after")["rooms"][-1]["area"] == 14
    assert read("after")["walls"][-1]["a"] == [6.5, 4]
    assert len([n for n in read("scene")["nodes"].values() if n["type"] == "door"]) == 4
    assert (
        subprocess.run(cmd, capture_output=True, check=False, timeout=15).returncode
        != 0
    )
    assert read("receipt") == receipt


def test_semantic_openings(tmp_path):
    import asyncio
    from types import SimpleNamespace

    from house import build

    openings = []

    class ReachedPatch(Exception):
        pass

    async def capture(tool, **kw):
        if tool == "create_project":
            return {"projectId": "one", "editorUrl": "/editor/one"}
        if tool == "place_building":
            return {"fit": "buildable"}
        if tool == "run_batch":
            return {
                "calls": [
                    {"result": {"wallId": str(i), "levelId": "ground"}}
                    for i in range(7)
                ]
            }
        if tool == "paint":
            return {"createdMaterial": {"id": "cream"}}
        if tool in ("add_window", "add_door"):
            openings.append((tool, kw))
            return {
                tool.removeprefix("add_") + "Id": str(len(openings)),
                "clamped": False,
            }
        if tool == "get_zones":
            graph = json.loads(
                (
                    Path(__file__).resolve().parents[1] / "example/initial.json"
                ).read_text()
            )
            return {
                "zones": [n for n in graph["nodes"].values() if n["type"] == "zone"]
            }
        if tool == "apply_patch":
            raise ReachedPatch()
        raise AssertionError(tool)

    with pytest.raises(ReachedPatch):
        asyncio.run(
            build(
                SimpleNamespace(out=tmp_path, prompt=SAMPLE), brief_for(2, 80), capture
            )
        )
    assert len(openings) == 13
    assert sum(tool == "add_door" for tool, _ in openings) == 4
    assert openings[0] == (
        "add_window",
        {"wallId": "0", "t": 0.26, "width": 3.6, "height": 1.62, "sillHeight": 0.72},
    )
    assert openings[1][1]["t"] == 0.545
