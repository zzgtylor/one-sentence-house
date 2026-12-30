import json
import os

import httpx
import pytest

from prompts import parse

EXAMPLES = [
    (
        "设计一套东西宽10米、南北深8米的两居室，客餐厅朝南，次卧至少14平方米。",
        (2, 80, 14),
    ),
    ("设计一套总面积52平方米的一居室，客餐厅朝南，主卧至少18平方米。", (1, 52, 18)),
    ("设计一套总面积88平方米的两居室，客餐厅朝南，次卧至少14平方米。", (2, 88, 14)),
    ("设计一套总面积112平方米的三居室，客餐厅朝南，次卧至少14平方米。", (3, 112, 14)),
    ("60平一室一厅", (1, 60, None)),
    ("100㎡三房", (3, 100, None)),
    ("一百二平三居", (3, 120, None)),
    ("80平，卧室两间", (2, 80, None)),
    ("80平两居，主卧一间，次卧一间", (2, 80, None)),
    ("80平两居，次卧至少要15", (2, 80, 15)),
    ("80平两居，次卧不少于15平", (2, 80, 15)),
    ("80m2两居，次卧至少15m2", (2, 80, 15)),
]


@pytest.fixture
def reply(monkeypatch):
    data = {"bedrooms": 2, "area": 80, "minArea": 0, "southLiving": True}

    def post(url, *, trust_env, **kwargs):
        assert url == "http://127.0.0.1:11434/api/chat"
        assert not trust_env and kwargs["json"]["model"] == "test"
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps(data)}},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", post)
    return data


@pytest.mark.parametrize("prompt,expected", EXAMPLES)
def test_extract(reply, prompt, expected):
    bedrooms, area, minimum = expected
    reply.update(bedrooms=bedrooms, area=area, minArea=minimum or 0)
    assert parse(prompt, "test") == expected


@pytest.mark.parametrize(
    "prompt",
    [
        "80平两居，客餐厅朝北",
        "80平两居，客厅不朝南",
        "80平两居，客厅北向",
        "80平两居，客餐厅朝向为正北",
        "80平两居，餐厅面向西",
        "80平两居，北向客餐厅",
        "80平两居，进深9米",
        "80平两居，进深九米",
        "80平两居，10米×9米",
        "九十平两居",
        "80平两居，次卧下限十四平",
        "80平两居，东西宽11米",
        "80平两居，主卧至少14平",
        "80平两居，三房",
        "80平两居，总面积90平",
        "80平",
        "两居室",
    ],
)
def test_reject_conflict_or_missing_input(reply, prompt):
    with pytest.raises(ValueError):
        parse(prompt, "test")


@pytest.mark.parametrize(
    "change",
    [
        {"area": 88},
        {"bedrooms": 1},
        {"minArea": 15},
        {"southLiving": False},
        {"area": True},
        {"bedrooms": "2"},
        {"minArea": float("inf")},
    ],
)
def test_reject_misread_or_invalid_model_output(reply, change):
    reply.update(minArea=14)
    reply.update(change)
    with pytest.raises(ValueError):
        parse("80平两居，次卧至少14平", "test")


@pytest.mark.parametrize("prompt", ["52平一居，次卧至少14平", "52平一居，要有次卧"])
def test_no_secondary_in_single(reply, prompt):
    reply.update(area=52, bedrooms=1, minArea=14)
    with pytest.raises(ValueError):
        parse(prompt, "test")


def test_minimum_before_total(reply):
    reply.update(minArea=13.5)
    assert parse("次卧不小于13.5㎡，80平2室1厅", "test") == (2, 80, 13.5)
    assert parse("80平两居，次卧至少要13.5平", "test") == (2, 80, 13.5)
    assert parse("80m²两居，次卧面积最小为13.5平方米", "test") == (2, 80, 13.5)


def test_dimensions_and_minimum(reply):
    assert parse("开间10米、进深8米、二室一厅", "test") == (2, 80, None)
    assert parse("十米×八米的二室一厅", "test") == (2, 80, None)
    reply.update(minArea=14)
    assert parse("一套八十平的两居室，次卧下限14平", "test") == (2, 80, 14)


def test_model_interprets_chinese_numerals(reply):
    reply.update(minArea=13)
    assert parse("两个卧室，八十平，次卧至少十三平", "test") == (2, 80, 13)


@pytest.mark.skipif(
    not os.getenv("HOUSE_OLLAMA"), reason="requires a local Ollama model"
)
@pytest.mark.parametrize("prompt,expected", EXAMPLES)
def test_local_ollama(prompt, expected):
    assert parse(prompt, os.environ["HOUSE_OLLAMA"]) == expected


def test_reject_unmatched_minimum(reply):
    reply.update(minArea=15)
    with pytest.raises(ValueError):
        parse("80平两居，次卧尽量做到15", "test")
    with pytest.raises(ValueError):
        parse("80平两居", "test")
    reply.update(minArea=0)
    with pytest.raises(ValueError):
        parse("80平两居，次卧至少要15", "test")


@pytest.mark.parametrize("constraint", ["14平以内", "14平以下", "14平封顶", "最多14平"])
def test_upper_limit_is_not_a_minimum(reply, constraint):
    for model_value in (0, 14):
        reply.update(minArea=model_value)
        with pytest.raises(ValueError):
            parse("80平两居，次卧" + constraint, "test")


def test_zero_in_hundreds_and_explicit_bed_count(reply):
    reply.update(bedrooms=3, area=102)
    assert parse("一百零二平三居", "test") == (3, 102, None)
    with pytest.raises(ValueError):
        parse("一百二平三居", "test")
    with pytest.raises(ValueError):
        parse("102平三居，卧室两间", "test")


@pytest.mark.parametrize("limit", ["14平内", "14平之内", "14㎡内", "14平方米内"])
def test_abbreviated_ceiling_for_single_bedroom(reply, limit):
    reply.update(bedrooms=1, area=64, minArea=14)
    with pytest.raises(ValueError):
        parse("64平一居，主卧" + limit, "test")
    assert parse("64平一居，室内主卧至少14平", "test") == (1, 64, 14)


def test_secondary_count_still_conflicts_with_single(reply):
    reply.update(bedrooms=1, area=52)
    with pytest.raises(ValueError):
        parse("52平一居，主卧一间，次卧一间", "test")
