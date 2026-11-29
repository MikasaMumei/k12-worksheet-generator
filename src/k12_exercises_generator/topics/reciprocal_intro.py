from __future__ import annotations

import random
from datetime import UTC, datetime
from fractions import Fraction
from uuid import uuid4

from ..schemas import Lesson, LessonItem, LessonRequest

ALLOWED_K = (-12, -8, -6, -4, 4, 6, 8, 12)
OUT_OF_SCOPE_TERMS = ("增减性", "面积", "一次函数交点", "函数交点", "参数分类", "压轴")


def _fmt(value: Fraction | int) -> str:
    value = Fraction(value)
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def _value_item(
    item_id: str,
    number: str,
    role: str,
    k: int,
    x: int,
    *,
    guided: bool = False,
    difficulty: str = "basic",
) -> LessonItem:
    if k == 0 or x == 0:
        raise ValueError("k 和 x 均不能为 0")
    y = Fraction(k, x)
    prompt = f"已知 y={k}/x，当 x={x} 时，求 y。"
    if guided:
        prompt = f"已知 y={k}/x，当 x={x} 时，y={k}/____=____。"
    return LessonItem(
        id=item_id,
        number=number,
        role=role,  # type: ignore[arg-type]
        objective_id="value",
        method_id="substitute",
        prompt=prompt,
        answer=f"y={_fmt(y)}",
        solution_steps=[f"把 x={x} 代入 y={k}/x。", f"y={k}/{x}={_fmt(y)}。"],
        hints=["先把给定的 x 写到分母的位置。"] if guided else [],
        misconception="把 x 乘到 k 上，或漏掉负号。",
        template_id="substitute-value",
        parameters={"k": k, "x": x},
        estimated_minutes=2 if guided else 3,
        workspace_lines=2,
        difficulty=difficulty,  # type: ignore[arg-type]
    )


def _point_item(
    item_id: str,
    number: str,
    role: str,
    a: int,
    b: int,
    *,
    guided: bool = False,
    difficulty: str = "basic",
) -> LessonItem:
    if a == 0 or b == 0:
        raise ValueError("点的横、纵坐标均不能为 0")
    k = a * b
    prompt = f"反比例函数图像经过点 P({a},{b})，求这个反比例函数的表达式。"
    if guided:
        prompt = (
            f"反比例函数图像经过点 A({a},{b})。填空："
            "k=____×____=____，所以表达式为____。"
        )
    return LessonItem(
        id=item_id,
        number=number,
        role=role,  # type: ignore[arg-type]
        objective_id="expression",
        method_id="point-product",
        prompt=prompt,
        answer=f"y={k}/x",
        solution_steps=[
            f"点 ({a},{b}) 在图像上，所以 x={a}，y={b}。",
            f"k=xy={a}×{b}={k}。",
            f"把 k={k} 写回 y=k/x，得到 y={k}/x。",
        ],
        hints=["横坐标与纵坐标相乘得到 k。"] if guided else [],
        misconception="把两个坐标相除，或算出 k 后没有写最终表达式。",
        template_id="point-to-expression",
        parameters={"a": a, "b": b, "k": k},
        estimated_minutes=3 if guided else 4,
        workspace_lines=3,
        difficulty=difficulty,  # type: ignore[arg-type]
    )


def _recognition_items() -> list[LessonItem]:
    return [
        LessonItem(
            id="A1",
            number="例1",
            role="worked-example",
            objective_id="recognize",
            method_id="recognize-standard",
            prompt="指出 y=6/x 中的 k，并判断 x 能否取 0。",
            answer="k=6；x 不能取 0。",
            solution_steps=["表达式已经是 y=k/x 的形式，分子位置的固定数是 6。", "除数不能为 0，所以 x≠0。"],
            misconception="认为 k 可以随着 x 改变，或认为 x 可以取 0。",
            template_id="recognize-standard",
            parameters={"k": 6},
            estimated_minutes=4,
        ),
        LessonItem(
            id="A2",
            number="练1",
            role="guided-practice",
            objective_id="recognize",
            method_id="recognize-standard",
            prompt="指出 y=8/x 中的 k。",
            answer="k=8。",
            solution_steps=["与 y=k/x 对照，分子位置的固定数是 8，所以 k=8。"],
            hints=["看分子位置的固定数。"],
            misconception="把 x 当成 k。",
            template_id="recognize-standard",
            parameters={"k": 8},
            estimated_minutes=2,
        ),
        LessonItem(
            id="A3",
            number="练2",
            role="independent-practice",
            objective_id="recognize",
            method_id="recognize-standard",
            prompt="在 y=-3/x 与 y=3x 中找出反比例函数，并指出 k。",
            answer="y=-3/x 是反比例函数，k=-3。",
            solution_steps=["y=-3/x 符合 y=k/x 且 k=-3≠0；y=3x 不符合这一形式。"],
            misconception="只看到含 x 就判断为反比例函数。",
            template_id="recognize-choice",
            parameters={"k": -3},
            estimated_minutes=2,
        ),
    ]


def build_lesson(request: LessonRequest, *, seed: int | None = None) -> Lesson:
    if request.difficulty not in {"basic", "medium"}:
        raise ValueError("难度只支持 basic 或 medium")
    if request.duration_minutes != 90:
        raise ValueError("首个版本固定为 90 分钟")
    if len(request.input_text) > 4000:
        raise ValueError("输入内容不能超过 4000 个字符")
    matched_terms: list[str] = []
    for term in OUT_OF_SCOPE_TERMS:
        if term in request.input_text and not any(term in existing for existing in matched_terms):
            matched_terms.append(term)
    if matched_terms:
        raise ValueError(
            "输入包含本课暂不处理的内容："
            + "、".join(matched_terms)
            + "。请另建后续课次，不要混入这份 90 分钟入门讲义。"
        )

    rng = random.Random(seed)
    items = _recognition_items()
    items.extend(
        [
            _value_item("B1", "例2", "worked-example", 12, 3),
            _value_item("B2", "练3", "guided-practice", 8, 2, guided=True),
            _value_item("B3", "练4", "independent-practice", 6, 3),
            _value_item("B4", "练5", "independent-practice", 6, -2),
            _point_item("C1", "例3", "worked-example", 2, 3),
            _point_item("C2", "练6", "guided-practice", 2, 4, guided=True),
            _point_item("C3", "练7", "independent-practice", 3, 4),
            _point_item("C4", "练8", "independent-practice", -2, 3),
        ]
    )

    if request.difficulty == "medium":
        a, b, x = rng.choice([(2, 3, -3), (-2, 4, 4), (3, -4, -6)])
        k = a * b
        y = Fraction(k, x)
        items.append(
            LessonItem(
                id="M1",
                number="练9",
                role="independent-practice",
                objective_id="combine",
                method_id="point-then-substitute",
                prompt=f"反比例函数图像经过点 ({a},{b})，求当 x={x} 时 y 的值。",
                answer=f"y={_fmt(y)}",
                solution_steps=[
                    f"先求 k={a}×{b}={k}，得到 y={k}/x。",
                    f"再代入 x={x}，得到 y={k}/{x}={_fmt(y)}。",
                ],
                difficulty="medium",
                estimated_minutes=5,
                misconception="没有先求表达式，或两步中的符号前后不一致。",
                template_id="point-then-value",
                parameters={"a": a, "b": b, "k": k, "x": x},
                workspace_lines=4,
            )
        )

    input_note = {
        "idea": "系统按已支持的首课范围生成。",
        "knowledge": "已参考老师提供的知识点；首课以外内容不纳入本讲义。",
        "examples": "已参考老师粘贴的例题；当前版本仍使用受约束模板确保答案可核验。",
    }[request.input_mode]

    lesson = Lesson(
        id=uuid4().hex[:12],
        revision=1,
        created_at=datetime.now(UTC).isoformat(),
        request=request,
        title="反比例函数入门",
        subtitle="认识反比例函数·代入求值·由一点确定表达式",
        review_status="待教学审核",
        objectives=[
            {"id": "recognize", "text": "识别标准形式 y=k/x，指出 k，并知道 k≠0、x≠0。"},
            {"id": "value", "text": "给定非零 x，代入表达式求 y。"},
            {"id": "expression", "text": "已知图像经过一点，用 k=xy 求表达式。"},
        ],
        prerequisites=["有理数乘除", "简单代入", "分清点坐标中的横坐标与纵坐标"],
        scope_exclusions=["图像的象限和增减性", "面积规律", "与一次函数的交点", "复杂应用题与压轴题"],
        knowledge_blocks=[
            {
                "id": "concept",
                "title": "1. 什么是反比例函数",
                "content": [
                    "当 x 与 y 的乘积始终是同一个非零数 k 时，可以写成 y=k/x。",
                    "同一个函数中的 k 是固定数；因为不能除以 0，所以 x≠0。",
                ],
                "table": [["x", "1", "2", "3", "6"], ["y", "6", "3", "2", "1"]],
            },
            {
                "id": "substitute",
                "title": "2. 代入求值",
                "content": ["把给定的 x 放到分母位置，再按有理数运算规则计算 y。"],
            },
            {
                "id": "point",
                "title": "3. 由一个点确定表达式",
                "content": ["点 (a,b) 在图像上，说明 x=a、y=b，所以 k=ab，再写回 y=k/x。"],
            },
        ],
        method_cards=[
            {
                "id": "recognize-standard",
                "title": "识别三步",
                "steps": ["对照 y=k/x", "找到固定数 k", "检查 k≠0、x≠0"],
            },
            {
                "id": "substitute",
                "title": "代入四步",
                "steps": ["找到 x", "代入分母", "完成计算", "写出 y"],
            },
            {
                "id": "point-product",
                "title": "由点求式四步",
                "steps": ["读出横、纵坐标", "计算 k=xy", "写成 y=k/x", "代回给定点检查"],
            },
        ],
        items=items,
        schedule=[
            {"name": "前置检查", "minutes": 7},
            {"name": "知识点与方法解释", "minutes": 13},
            {"name": "例题与紧邻模仿", "minutes": 25},
            {"name": "独立练习", "minutes": 20},
            {"name": "集中讲解错题", "minutes": 15},
            {"name": "总结与机动", "minutes": 10},
        ],
        summary=["看形式：y=k/x。", "代入时把 x 放到分母。", "经过点 (a,b) 时，k=ab。"],
        generation_metadata={
            "provider": "local-template",
            "model": None,
            "template_version": "reciprocal-intro-v1",
            "input_note": input_note,
            "input_excerpt": request.input_text[:200],
        },
    )
    return lesson


def replace_item(lesson: Lesson, item_id: str) -> Lesson:
    """只替换一道未锁定练习，并创建新 revision。"""
    rng = random.Random(f"{lesson.id}:{lesson.revision}:{item_id}")
    items = list(lesson.items)
    for index, current in enumerate(items):
        if current.id != item_id:
            continue
        if current.locked:
            raise ValueError("这道题已锁定，不能替换")
        if current.role == "worked-example":
            raise ValueError("示范例题属于教学结构，第一版不支持直接替换")
        if current.template_id == "substitute-value":
            choices = [(8, 4), (12, -3), (-8, 2), (-12, -4)]
            choices = [pair for pair in choices if pair != (current.parameters["k"], current.parameters["x"])]
            k, x = rng.choice(choices)
            replacement = _value_item(
                current.id,
                current.number,
                current.role,
                k,
                x,
                guided=bool(current.hints),
                difficulty=current.difficulty,
            )
        elif current.template_id == "point-to-expression":
            choices = [(2, 3), (3, 2), (2, -4), (-3, -4), (-2, 6)]
            choices = [pair for pair in choices if pair != (current.parameters["a"], current.parameters["b"])]
            a, b = rng.choice(choices)
            replacement = _point_item(
                current.id,
                current.number,
                current.role,
                a,
                b,
                guided=bool(current.hints),
                difficulty=current.difficulty,
            )
        elif current.template_id == "recognize-standard":
            k = rng.choice([-8, -4, 4, 12])
            replacement = LessonItem(
                id=current.id,
                number=current.number,
                role=current.role,
                objective_id=current.objective_id,
                method_id=current.method_id,
                prompt=f"指出 y={k}/x 中的 k。",
                answer=f"k={k}。",
                solution_steps=[f"与 y=k/x 对照，分子位置的固定数是 {k}，所以 k={k}。"],
                hints=current.hints,
                misconception=current.misconception,
                template_id=current.template_id,
                parameters={"k": k},
                estimated_minutes=current.estimated_minutes,
            )
        else:
            raise ValueError("这类题暂不支持替换")
        items[index] = replacement
        break
    else:
        raise ValueError("没有找到指定题目")

    lesson.items = items
    lesson.revision += 1
    lesson.review_status = "待教学审核"
    lesson.validation_report = {}
    lesson.artifacts = {}
    lesson.generation_metadata = {
        **lesson.generation_metadata,
        "last_change": f"replaced:{item_id}",
    }
    return lesson
