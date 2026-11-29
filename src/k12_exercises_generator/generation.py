from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict
from importlib.resources import files
from pathlib import Path
from time import monotonic
from uuid import uuid4

from .contracts import parse_lesson
from .providers.minimax import MiniMaxError, call_json, is_configured
from .rendering.docx import render_docx
from .rendering.figures import render_figure
from .rendering.reportlab_pdf import render_pdf
from .schemas import Lesson, LessonRequest
from .validation import validate_lesson, validate_request

CONTENT_KEYS = (
    "title", "subtitle", "objectives", "prerequisites", "scope_exclusions",
    "knowledge_blocks", "method_cards", "items", "schedule", "summary",
)


def content_payload(lesson: Lesson) -> dict:
    value = lesson.to_dict()
    return {key: value[key] for key in CONTENT_KEYS}


def _check_preserved(candidate: Lesson, previous: Lesson | None, target: str | None) -> None:
    if previous is None:
        return
    new_items = {item.id: asdict(item) for item in candidate.items}
    for item in previous.items:
        if item.locked or (target and item.id != target):
            expected = asdict(item)
            actual = new_items.get(item.id)
            if actual is not None:
                actual["locked"] = expected["locked"]
            if actual != expected:
                raise ValueError(f"必须保持题目 {item.id} 不变")
    if target:
        if {i.id for i in previous.items} != set(new_items):
            raise ValueError("单题替换不能增删其他题目")
        for key in CONTENT_KEYS:
            if key != "items" and getattr(candidate, key) != getattr(previous, key):
                raise ValueError(f"单题替换不能改变 {key}")
    for item in candidate.items:
        item.locked = next((old.locked for old in previous.items if old.id == item.id), False)


def generate_lesson(
    request: LessonRequest, project_root: Path, *, seed: int | None = None,
    previous: Lesson | None = None, feedback: str = "", target_item: str | None = None,
    progress: Callable[[str], None] | None = None, provider: Callable | None = None,
) -> Lesson:
    """Bounded plan -> generate -> validate -> review -> repair pipeline."""
    validate_request(request)
    if provider is None and not is_configured():
        raise MiniMaxError("请先配置 MiniMax Key；真实生成不会用固定反比例函数样板替代。")
    if len(feedback) > 4000:
        raise ValueError("反馈最多4000字")
    if target_item:
        item = next((i for i in previous.items if i.id == target_item), None) if previous else None
        if item is None or item.locked:
            raise ValueError("题目不存在或已锁定")
    notify = progress or (lambda _: None)
    invoke = provider or call_json
    custom_prompt = project_root / "prompts" / "lesson-harness.md"
    prompt = custom_prompt if custom_prompt.is_file() else files(__package__).joinpath("prompts", "lesson-harness.md")
    contract = prompt.read_text(encoding="utf-8")
    run_id, started = uuid4().hex[:12], monotonic()
    trace = {"id": run_id, "request": asdict(request), "feedback": feedback, "calls": [], "status": "running"}
    trace_path = project_root / "data" / "runs" / f"{run_id}.json"
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    context = {"request": asdict(request), "feedback": feedback}
    if previous:
        context["previous"] = content_payload(previous)
        context["locked"] = [asdict(i) for i in previous.items if i.locked or (target_item and i.id != target_item)]
        context["target_item"] = target_item

    def call(stage, data):
        if len(trace["calls"]) >= 7:
            raise ValueError("本次已达到7次模型调用上限，请缩小范围或修改要求后重试")
        notify({"plan": "规划学习目标与课堂", "generate": "编写知识点、题目与解析",
                "review": "复核解题与教学质量", "repair": "根据检查结果修订"}[stage])
        entry = {"stage": stage, "status": "running"}
        trace["calls"].append(entry)
        try:
            result = invoke(stage, data, contract)
            entry.update(status="complete", model=result.model, usage=result.usage, content=result.content)
            return result
        except (MiniMaxError, ValueError) as exc:
            entry.update(status="failed", error=str(exc))
            raise
        finally:
            trace_path.write_text(json.dumps(trace, ensure_ascii=False, indent=2))

    try:
        if target_item:
            plan = {"title": previous.title, "change": f"只替换 {target_item}，其余内容完整保留"}
        else:
            plan = call("plan", context).content
            if not isinstance(plan.get("title"), str) or not plan.get("objectives"):
                raise ValueError("模型规划缺少标题或目标")
        context["plan"] = plan
        result = call("generate", context)
        review = None
        for attempt in range(3):
            try:
                notify("检查结构、算式、时间与排版能力")
                lesson = parse_lesson(result.content, request, {
                    "provider": "minimax" if provider is None else "test-provider",
                    "model": result.model, "plan": plan, "run_id": run_id, "harness_version": "v2",
                })
                _check_preserved(lesson, previous, target_item)
                report = validate_lesson(lesson)
                issues = report["errors"]
                if not issues:
                    review = call("review", {"request": asdict(request), "lesson": content_payload(lesson),
                                             "warnings": report["warnings"], "feedback": feedback}).content
                    if review.get("verdict") not in {"pass", "revise"} or not isinstance(review.get("issues"), list):
                        raise ValueError("模型复核结果缺少 verdict 或 issues")
                    if not all(isinstance(i, str) for i in review["issues"]):
                        raise ValueError("模型复核 issues 格式无效")
                    issues = review["issues"]
                    if review["verdict"] == "revise" and not issues:
                        issues = ["模型要求修订但未说明问题，请重新检查教学密度和答案。"]
                if not issues:
                    break
            except (ValueError, TypeError, KeyError) as exc:
                issues = [str(exc)]
            if attempt == 2:
                raise ValueError("讲义仍未通过检查：" + "；".join(issues))
            result = call("repair", {**context, "candidate": result.content, "errors": issues})
        lesson.validation_report = report
        lesson.validation_report["model_review"] = review
        if previous:
            lesson.id, lesson.revision = previous.id, previous.revision+1
            lesson.generation_metadata["parent_revision"] = previous.revision
        lesson.generation_metadata.update({
            "feedback": feedback, "call_count": len(trace["calls"]),
            "usage": [c.get("usage", {}) for c in trace["calls"]],
            "elapsed_seconds": round(monotonic()-started, 2),
        })
        notify("生成学生版、教师版与打印文件")
        export_lesson(lesson, project_root)
        trace.update(status="complete", lesson_id=lesson.id, revision=lesson.revision)
        return lesson
    except Exception as exc:
        trace.update(status="failed", error=str(exc))
        raise
    finally:
        trace["elapsed_seconds"] = round(monotonic()-started, 2)
        trace_path.write_text(json.dumps(trace, ensure_ascii=False, indent=2))


def export_lesson(lesson: Lesson, project_root: Path, *, output_dir: Path | None = None) -> Lesson:
    output_root = project_root / "output" if output_dir is None else output_dir.resolve()
    relative_to = project_root if output_dir is None else output_root
    stem = f"lesson-{lesson.request.difficulty}-{lesson.id}-r{lesson.revision}"
    figure_paths = {}
    for item in lesson.items:
        if item.figure:
            figure_paths[item.id] = render_figure(item.figure, output_root / "figures" / f"{stem}-{item.id}.png")
    artifacts = {f"figure_{key}": str(path.relative_to(relative_to)) for key, path in figure_paths.items()}
    for version, teacher in [("student", False), ("teacher", True)]:
        for extension, render in [("docx", render_docx), ("pdf", render_pdf)]:
            path = render(lesson, output_root / extension / f"{stem}-{version}.{extension}",
                          teacher=teacher, figure_paths=figure_paths)
            artifacts[f"{version}_{extension}"] = str(path.relative_to(relative_to))
    lesson.artifacts = artifacts
    return lesson


def sample_lesson(project_root: Path, *, output_dir: Path | None = None) -> Lesson:
    """Load an explicit fixture, separate from the model-driven production path."""
    sample = files(__package__).joinpath("examples", "reciprocal-layout-sample.json")
    payload = json.loads(sample.read_text(encoding="utf-8"))
    lesson = parse_lesson(
        payload, LessonRequest(topic="反比例函数入门"),
        {"provider": "offline-sample", "fixture": "reciprocal-layout-sample", "harness_version": "v2"},
    )
    lesson.validation_report = validate_lesson(lesson)
    if lesson.validation_report["status"] != "pass":
        raise ValueError("样板校验失败："+"；".join(lesson.validation_report["errors"]))
    return export_lesson(lesson, project_root) if output_dir is None else export_lesson(lesson, project_root, output_dir=output_dir)
