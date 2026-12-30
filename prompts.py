"""Extract a housing brief with local Ollama and check it against the original text."""

import re

import httpx
from pydantic import BaseModel, ConfigDict


class Extraction(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    bedrooms: int
    area: float
    minArea: float
    southLiving: bool


def _extract(prompt: str, model: str) -> Extraction:
    instruction = (
        "提取住宅户型数据为JSON。bedrooms是卧室数量（一室=1，两居=2，三房=3）；"
        "area是住宅总面积（平方米）；minArea是要求的卧室最小面积（平方米）。"
        "未说明的数字一律填0。southLiving表示客餐厅朝南，未说明填true。"
    )
    response = httpx.post(
        "http://127.0.0.1:11434/api/chat",
        timeout=120,
        trust_env=False,
        json={
            "model": model,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_ctx": 2048},
            "format": Extraction.model_json_schema(),
            "messages": [
                {"role": "system", "content": instruction},
                {"role": "user", "content": prompt},
            ],
        },
    )
    response.raise_for_status()
    return Extraction.model_validate_json(response.json()["message"]["content"])


_NUMBER = r"[+-]?\d+(?:\.\d+)?"
_AREA = r"(?:平方米|平米|平方|平|㎡|m²)"
_TARGET = re.compile(
    r"(主卧|次卧|卧室)室?(?:面积)?(?:至少|最小|下限|不小于|不低于|不少于|≥)?"
    rf"(?:面积)?(?:需要|要|需|为|达到|有)?({_NUMBER})"
)
_SIZE = re.compile(rf"({_NUMBER})(?:米|m)?[x×*]({_NUMBER})")


def _digits(match: re.Match) -> str:
    """Convert Chinese integers such as 一百零八 before checking numeric constraints."""
    total = digit = 0
    for char in match[0]:
        if char in "十百":
            total += (digit or 1) * (10 if char == "十" else 100)
            digit = 0
        else:
            digit = digit * 10 + "零一二三四五六七八九".index(char)
    # "一百二" is shorthand for 120, whereas "一百零二" means 102.
    if match[0][-2:-1] == "百" and digit:
        digit *= 10
    return str(total + digit)


def parse(prompt: str, model: str) -> tuple[int, float, float | None]:
    result = _extract(prompt, model)
    text = "".join(prompt.lower().split()).replace("两", "二").replace("〇", "零")
    # Keep the unit separate from the following count in e.g. "80m2两居".
    text = text.replace("m2", "m²")
    text = re.sub("[零一二三四五六七八九十百]+", _digits, text)
    counts = re.findall(r"(\d+)(?:个|间)?(?:居|室|房|卧)", text)
    counts += re.findall(r"卧室(?:共|有)?(\d+)(?:间|个)", text)
    if not counts or any(int(n) != result.bedrooms for n in counts):
        raise ValueError("请明确卧室数量，并确保与模型提取结果一致。")
    if not result.southLiving or re.search(
        r"(?:朝向?|向)[为是]?正?[东西北]|(?:不|非|不要)朝南|[东西北]向的?(?:客餐|客|餐)厅|厅[东西北]向",
        text,
    ):
        raise ValueError("仅支持客餐厅朝南。")

    text = _SIZE.sub(r"宽\1米深\2米", text)
    depths = re.findall(rf"(?:进深|深度?|南北)[为是]?({_NUMBER})", text)
    if any(float(depth) != 8 for depth in depths):
        raise ValueError("仅支持进深 8 米。")
    widths = re.findall(rf"(?:宽度?|东西|开间)[为是]?({_NUMBER})", text)
    if re.search(
        rf"以内|之内|{_NUMBER}{_AREA}内|以下|封顶|最多|至多|上限|不超过|不大于|不高于|≤",
        text,
    ):
        raise ValueError("请指定总面积和卧室面积下限，暂不支持上限。")
    # Exclude counts only for area parsing. Keep room names for conflict checks.
    area_text = re.sub(r"(?:主卧|次卧|卧室)(?:共|有)?\d+(?:间|个)", "", text)
    targets = _TARGET.findall(area_text)
    if (result.bedrooms == 1 and "次卧" in text) or (
        result.bedrooms > 1 and any(room == "主卧" for room, _ in targets)
    ):
        raise ValueError("一居室调整主卧，两居室和三居室调整次卧。")
    if (not targets and result.minArea != 0) or any(
        float(value) != result.minArea for _, value in targets
    ):
        raise ValueError("模型提取的卧室面积下限与原文不一致。")

    # A bedroom minimum has the same units as the overall area. Exclude it first.
    areas = re.findall(rf"({_NUMBER}){_AREA}", _TARGET.sub("", area_text))
    if (
        not (areas or widths)
        or any(float(w) * 8 != result.area for w in widths)
        or any(float(a) != result.area for a in areas)
    ):
        raise ValueError("请明确总面积，并确保与外框尺寸和模型提取结果一致。")
    return result.bedrooms, result.area, result.minArea if targets else None
