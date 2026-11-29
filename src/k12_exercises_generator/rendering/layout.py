from __future__ import annotations

from typing import Any

from ..schemas import Lesson, LessonItem


def lesson_blocks(lesson: Lesson, *, teacher: bool) -> list[dict[str, Any]]:
    """The same content order feeds DOCX, PDF and browser previews."""
    result: list[dict[str, Any]] = []

    def add(kind: str, text: str = "", **values: Any) -> None:
        result.append({"kind": kind, "text": text, **values})

    def item_blocks(item: LessonItem) -> None:
        add("question", f"{item.number}  {item.prompt}", item_id=item.id)
        if item.figure:
            add("figure", item.figure.get("caption", ""), item_id=item.id)
        if teacher or item.role == "worked-example":
            for index, step in enumerate(item.solution_steps):
                add("answer", ("解：" if index == 0 else "") + step)
            add("answer", "答：" + item.answer)
            if teacher and item.misconception:
                add("note", "易错辨析：" + item.misconception)
        else:
            if item.role == "guided-practice" and item.hints:
                add("note", "起步提示：" + item.hints[0])
            add("space", height=item.workspace_mm)

    add("title", lesson.title)
    level = "基础" if lesson.request.difficulty == "basic" else "中等"
    add("meta", f"{lesson.request.grade_or_exam} · {lesson.request.textbook} · {level} · "
        f"{'教师版' if teacher else '学生版'} · {lesson.request.duration_minutes}分钟以内 · 待教学审核")
    if lesson.subtitle:
        add("paragraph", lesson.subtitle)
    add("paragraph", "学习目标：" + "；".join(o["text"] for o in lesson.objectives))
    if lesson.prerequisites:
        add("note", "先备知识：" + "；".join(lesson.prerequisites))
    diagnostics = [i for i in lesson.items if i.role == "diagnostic" and i.stage == "class"]
    if diagnostics:
        add("heading", "课前小检查")
        for item in diagnostics:
            item_blocks(item)
    used: set[str] = set()
    method_map = {m["id"]: m for m in lesson.method_cards}
    for index, block in enumerate(lesson.knowledge_blocks):
        objective = block.get("objective_id") or lesson.objectives[min(index, len(lesson.objectives)-1)]["id"]
        method_id = block.get("method_id") or lesson.method_cards[min(index, len(lesson.method_cards)-1)]["id"]
        add("heading", block["title"])
        for text in block["content"]:
            add("paragraph", text)
        if block.get("table"):
            add("table", rows=block["table"])
        method = method_map[method_id]
        add("method", method["title"] + "：" + "；".join(method["steps"]))
        for item in lesson.items:
            if (item.objective_id == objective and item.stage == "class" and item.id not in used
                    and item.role in {"worked-example", "guided-practice"}):
                item_blocks(item)
                used.add(item.id)
    for stage, label in [("class", "独立巩固 · 完成后集中讲错题"), ("homework", "课后练习 · 不计入课堂用时")]:
        items = [i for i in lesson.items if i.stage == stage and i.id not in used and i.role != "diagnostic"]
        if items:
            add("heading", label)
            for item in items:
                item_blocks(item)
        if stage == "class" and lesson.summary:
            add("heading", "回顾与检查")
            for text in lesson.summary:
                add("paragraph", text)
    if teacher:
        add("heading", "教师课堂安排（估计用时）")
        add("note", "；".join(f"{p['name']} {p['minutes']}分钟" for p in lesson.schedule) + "。")
        add("note", "模型复核与算术检查不等于整份讲义正确性证明。请重点复核题干、图形条件与解析依据。")
    return result
