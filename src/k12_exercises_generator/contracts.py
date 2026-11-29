from __future__ import annotations

from dataclasses import fields
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from .schemas import Lesson, LessonItem, LessonRequest
from .validation import ID


def text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 4000:
        raise ValueError(f"{name} 必须是非空文本且不超过4000字")
    return value


def texts(value: Any, name: str, *, empty: bool = False) -> list[str]:
    if not isinstance(value, list) or len(value) > 40 or (not empty and not value):
        raise ValueError(f"{name} 必须是文本列表")
    return [text(v, name) for v in value]


def objects(value: Any, name: str) -> list[dict]:
    if not isinstance(value, list) or not 1 <= len(value) <= 60 or not all(isinstance(v, dict) for v in value):
        raise ValueError(f"{name} 必须是非空对象列表，最多60项")
    return value


def parse_lesson(payload: dict, request: LessonRequest, metadata: dict) -> Lesson:
    if not isinstance(payload, dict):
        raise ValueError("讲义顶层必须是对象")
    for key in ["title", "subtitle"]:
        text(payload.get(key), key)
    for key in ["prerequisites", "scope_exclusions", "summary"]:
        texts(payload.get(key), key, empty=key == "scope_exclusions")
    for key in ["objectives", "knowledge_blocks", "method_cards", "items", "schedule"]:
        objects(payload.get(key), key)
    for key in ["objectives", "knowledge_blocks", "method_cards"]:
        seen = set()
        for item in payload[key]:
            if not isinstance(item.get("id"), str) or not ID.fullmatch(item["id"]):
                raise ValueError(f"{key} 的 id 必须是英文、数字或短横线")
            if item["id"] in seen:
                raise ValueError(f"{key} 中存在重复id")
            seen.add(item["id"])
    for o in payload["objectives"]:
        text(o.get("text"), "目标说明")
    for b in payload["knowledge_blocks"]:
        for key in ["title", "objective_id", "method_id"]:
            text(b.get(key), f"知识块{key}")
        texts(b.get("content"), "知识点正文")
        if b.get("table"):
            rows = b["table"]
            if not isinstance(rows, list) or not 1 <= len(rows) <= 12:
                raise ValueError("表格最多12行")
            for row in rows:
                texts(row, "表格单元格")
                if len(row) != len(rows[0]) or len(row) > 8:
                    raise ValueError("表格各行列数不一致或超过8列")
    for m in payload["method_cards"]:
        text(m.get("title"), "方法标题")
        texts(m.get("steps"), "方法步骤")
    for part in payload["schedule"]:
        text(part.get("name"), "课堂环节")
        if type(part.get("minutes")) is not int or not 1 <= part["minutes"] <= 90:
            raise ValueError("环节时间必须是1—90的整数")
    items = []
    allowed = {f.name for f in fields(LessonItem)} - {"locked"}
    for raw in payload["items"]:
        for key in ["id", "number", "role", "objective_id", "method_id", "prompt", "answer", "difficulty", "stage"]:
            text(raw.get(key), f"题目{key}")
        texts(raw.get("solution_steps"), "解析步骤")
        texts(raw.get("hints", []), "提示", empty=True)
        for key in ["misconception", "template_id"]:
            if not isinstance(raw.get(key, ""), str):
                raise ValueError(f"{key} 必须是文本")
        for key, default in [("estimated_minutes", 3), ("workspace_mm", 18), ("workspace_lines", 2)]:
            if type(raw.get(key, default)) is not int:
                raise ValueError(f"{key} 必须是整数")
        if type(raw.get("required", True)) is not bool:
            raise ValueError("required 必须是布尔值")
        if not isinstance(raw.get("figure", {}), dict) or not isinstance(raw.get("parameters", {}), dict):
            raise ValueError("图形或参数必须是对象")
        if any(type(v) is not int for v in raw.get("parameters", {}).values()):
            raise ValueError("旧题型校验证书参数必须是整数")
        assertions = raw.get("checks", [])
        if not isinstance(assertions, list) or len(assertions) > 20:
            raise ValueError("每道题最多20个算式检查")
        for assertion in assertions:
            if not isinstance(assertion, dict):
                raise ValueError("算式检查必须是对象")
            text(assertion.get("left"), "算式左边")
            text(assertion.get("right"), "算式右边")
        items.append(LessonItem(**{k: v for k, v in raw.items() if k in allowed}))
    return Lesson(
        id=uuid4().hex[:12], revision=1, created_at=datetime.now(UTC).isoformat(), request=request,
        title=payload["title"], subtitle=payload["subtitle"], review_status="待教学审核",
        objectives=payload["objectives"], prerequisites=payload["prerequisites"],
        scope_exclusions=payload["scope_exclusions"], knowledge_blocks=payload["knowledge_blocks"],
        method_cards=payload["method_cards"], items=items, schedule=payload["schedule"],
        summary=payload["summary"], generation_metadata=metadata,
    )
