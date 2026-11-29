from __future__ import annotations

import ast
import re
from fractions import Fraction
from typing import Any

from .rendering.math import parse_math, split_inline
from .schemas import Lesson, LessonRequest

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
ROLES = {"worked-example", "guided-practice", "independent-practice", "diagnostic", "optional"}


def validate_request(request: LessonRequest) -> None:
    if request.difficulty not in {"basic", "medium"}:
        raise ValueError("只支持基础和中等难度")
    if request.input_mode not in {"idea", "knowledge", "examples"}:
        raise ValueError("无效的输入方式")
    if type(request.duration_minutes) is not int or not 30 <= request.duration_minutes <= 90:
        raise ValueError("课堂时间应为30—90分钟")
    if len(request.input_text) > 6000 or len(request.topic) > 200 or len(request.grade_or_exam) > 60:
        raise ValueError("输入内容过长")
    if not request.grade_or_exam.strip():
        raise ValueError("请填写年级或使用场景")


def arithmetic(source: str) -> Fraction:
    """Evaluate bounded arithmetic, never arbitrary model code."""
    if not isinstance(source, str) or len(source) > 150:
        raise ValueError("算术检查过长或不是字符串")
    root = ast.parse(source, mode="eval")
    if len(list(ast.walk(root))) > 50:
        raise ValueError("算术检查过于复杂")

    def calc(node):
        if isinstance(node, ast.Constant) and type(node.value) in {int, float}:
            if abs(node.value) > 1e9:
                raise ValueError("数值过大")
            return Fraction(str(node.value))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = calc(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp):
            left, right = calc(node.left), calc(node.right)
            if isinstance(node.op, ast.Add):
                result = left+right
            elif isinstance(node.op, ast.Sub):
                result = left-right
            elif isinstance(node.op, ast.Mult):
                result = left*right
            elif isinstance(node.op, ast.Div):
                result = left/right
            elif isinstance(node.op, ast.Pow) and right.denominator == 1 and abs(right) <= 8:
                result = left**int(right)
            else:
                raise ValueError("不支持的算术操作")
            if result.numerator.bit_length() > 256 or result.denominator.bit_length() > 256:
                raise ValueError("算术结果过大")
            return result
        raise ValueError("算术检查只能包含数字和基本运算")
    return calc(root.body)


def canonical(text: str) -> str:
    text = re.sub(r"\\\((.*?)\\\)", r"\1", text)
    text = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"\1/\2", text)
    return text.replace(" ", "").rstrip("。．.")


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)


def validate_lesson(lesson: Lesson) -> dict[str, Any]:
    errors, warnings, checks = [], [], []
    total = sum(part["minutes"] for part in lesson.schedule)
    if total <= 0 or total > lesson.request.duration_minutes:
        errors.append(f"时间预算为 {total} 分钟，要求不超过 {lesson.request.duration_minutes} 分钟")
    checks.append({"name": "time-budget", "status": "fail" if errors else "pass", "detail": f"课堂合计 {total} 分钟"})
    correction = sum(p["minutes"] for p in lesson.schedule if re.search("错题|订正|集中反馈", p["name"]))
    buffer = sum(p["minutes"] for p in lesson.schedule if re.search("机动|缓冲", p["name"]))
    if correction < 10 or buffer < 5:
        errors.append("时间安排需单独标明至少10分钟错题讲解和5分钟机动")
    objectives = {o["id"] for o in lesson.objectives}
    methods = {m["id"] for m in lesson.method_cards}
    if len(objectives) != len(lesson.objectives) or len(methods) != len(lesson.method_cards):
        errors.append("目标或方法 id 重复")
    ids, arithmetic_count, answer_count = set(), 0, 0
    classroom = 0
    for item in lesson.items:
        if not ID.fullmatch(item.id) or item.id in ids:
            errors.append(f"无效或重复的题目 id：{item.id}")
        ids.add(item.id)
        if item.role not in ROLES or item.stage not in {"class", "homework"}:
            errors.append(f"{item.id} 的角色或课内/课后阶段不合法")
        if item.role == "diagnostic" and item.stage != "class":
            errors.append(f"{item.id} 前置检查只能放在课内")
        if item.difficulty not in {"basic", "medium"}:
            errors.append(f"{item.id} 超出基础/中等难度")
        if lesson.request.difficulty == "basic" and item.difficulty != "basic":
            errors.append(f"{item.id} 不属于基础难度")
        if item.objective_id not in objectives and item.objective_id != "combine":
            errors.append(f"{item.id} 引用了不存在的目标")
        if item.method_id not in methods and item.method_id != "point-then-substitute":
            errors.append(f"{item.id} 引用了不存在的方法")
        if not item.prompt.strip() or not item.answer.strip() or not item.solution_steps:
            errors.append(f"{item.id} 缺少题干、答案或解析")
        if item.stage == "class" and item.required:
            classroom += item.estimated_minutes
        if not 0 <= item.workspace_mm <= 60 or not 1 <= item.estimated_minutes <= 30:
            errors.append(f"{item.id} 留白或时间不合理")
        if "如图" in item.prompt and not item.figure:
            errors.append(f"{item.id} 写了如图但未提供图形")
        try:
            if item.figure:
                from .rendering.figures import validate_figure
                validate_figure(item.figure)
            for assertion in item.checks:
                if arithmetic(assertion["left"]) != arithmetic(assertion["right"]):
                    errors.append(f"{item.id} 算式不成立：{assertion['left']} = {assertion['right']}")
                arithmetic_count += 1
            # Legacy certificates remain optional; they never restrict topic selection.
            p, expected = item.parameters, None
            if item.template_id == "substitute-value":
                if not p["k"] or not p["x"]:
                    raise ValueError("代入题出现了 0 参数")
                expected = f"y={Fraction(p['k'], p['x'])}"
            elif item.template_id == "point-to-expression":
                if not p["a"] or not p["b"]:
                    raise ValueError("给定点的坐标不能为0")
                expected = f"y={p['a']*p['b']}/x"
            elif item.template_id == "point-then-value":
                if not p["a"] or not p["b"] or not p["x"]:
                    raise ValueError("组合题出现了 0 参数")
                expected = f"y={Fraction(p['a']*p['b'], p['x'])}"
            if expected is not None:
                answer_count += 1
                if canonical(item.answer) != expected:
                    errors.append(f"{item.id} 答案不一致：应为 {expected}")
        except (KeyError, ValueError, SyntaxError, ZeroDivisionError, OverflowError) as exc:
            errors.append(f"{item.id} 校验失败：{exc}")
    if classroom > total-15:
        errors.append(f"课内必做题预计 {classroom} 分钟，没有为知识讲解、错题和机动留够时间")
    for objective in objectives:
        related = [i for i in lesson.items if i.objective_id == objective and i.stage == "class"]
        for role, label in [("worked-example", "示范例题"), ("independent-practice", "独立练习")]:
            if not any(i.role == role for i in related):
                errors.append(f"目标 {objective} 没有{label}")
        if not any(i.role == "guided-practice" for i in related):
            warnings.append(f"目标 {objective} 缺少紧邻模仿练习")
    for block in lesson.knowledge_blocks:
        if block.get("objective_id") and block["objective_id"] not in objectives:
            errors.append(f"知识块 {block['id']} 的目标不存在")
        if block.get("method_id") and block["method_id"] not in methods:
            errors.append(f"知识块 {block['id']} 的方法不存在")
        if len(block["content"]) < 3:
            warnings.append(f"{block['title']} 内容偏薄：需要补足条件、依据及辨析")
    if all("objective_id" in b for b in lesson.knowledge_blocks):
        covered = {b["objective_id"] for b in lesson.knowledge_blocks}
        if not objectives <= covered:
            errors.append("有学习目标缺少对应的知识讲解")
    if not any(i.stage == "homework" for i in lesson.items):
        warnings.append("缺少独立的课后练习")
    text_keys = {"prompt", "answer", "solution_steps", "hints", "misconception"}
    content = [lesson.title, lesson.subtitle, lesson.objectives, lesson.prerequisites, lesson.knowledge_blocks,
               lesson.method_cards, lesson.summary,
               [{k: v for k, v in vars_item(i).items() if k in text_keys}
                for i in lesson.items]]
    for text in strings(content):
        try:
            for s in split_inline(text):
                if s.kind == "math":
                    parse_math(s.value)
        except ValueError as exc:
            errors.append(str(exc))
    checks.extend([
        {"name": "structure", "status": "fail" if errors else "pass",
         "detail": f"{len(objectives)}个目标，{len(lesson.items)}道题；检查引用、覆盖、时间与可渲染性"},
        {"name": "arithmetic", "status": "pass" if arithmetic_count or answer_count else "pending",
         "detail": f"核验 {arithmetic_count} 条算术断言、{answer_count} 个已知题型答案；未证明整题正确"},
        {"name": "teaching-review", "status": "pending", "detail": "知识准确性、难度和真实课堂用时仍需教师审核"},
    ])
    return {"status": "fail" if errors else "pass", "errors": errors, "warnings": warnings, "checks": checks}


def vars_item(item):
    from dataclasses import asdict
    return asdict(item)
