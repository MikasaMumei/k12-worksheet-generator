from __future__ import annotations

import copy
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from k12_exercises_generator.contracts import parse_lesson
from k12_exercises_generator.generation import content_payload, export_lesson, generate_lesson, sample_lesson
from k12_exercises_generator.providers.minimax import MiniMaxError, MiniMaxResult, _extract_json
from k12_exercises_generator.rendering.docx import render_docx
from k12_exercises_generator.rendering.layout import lesson_blocks
from k12_exercises_generator.rendering.math import parse_math, rich_html, split_inline
from k12_exercises_generator.schemas import LessonRequest
from k12_exercises_generator.storage import LessonStore
from k12_exercises_generator.validation import arithmetic, validate_lesson

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    return {
        "title": "一元一次方程：等式的基本性质", "subtitle": "先理解同解变形，再模仿步骤",
        "objectives": [{"id": "equal", "text": "利用等式两边同加或同减一个数求解"}],
        "prerequisites": ["有理数加减"], "scope_exclusions": ["复杂应用题"],
        "knowledge_blocks": [{"id": "one", "title": "等式两边怎样变化", "objective_id": "equal",
                              "method_id": "balance", "content": ["等号表示两边的值相等。",
                              "等式两边同时加上同一个数，结果仍相等。", "只改一边通常会破坏相等关系。"]}],
        "method_cards": [{"id": "balance", "title": "保持等式成立", "steps": ["确定要消去的数", "两边做相同运算"]}],
        "items": [{"id": f"q{n}", "number": f"题{n}", "role": role, "objective_id": "equal",
                   "method_id": "balance", "prompt": rf"解方程 \(x+{n}={n+3}\)。", "answer": r"\(x=3\)",
                   "solution_steps": [rf"两边同时减去{n}，得到 \(x=3\)。"], "difficulty": "basic",
                   "required": True, "estimated_minutes": 3, "stage": "class" if n < 4 else "homework",
                   "workspace_mm": 12, "checks": [{"left": f"3+{n}", "right": str(n+3)}]}
                  for n, role in enumerate(["worked-example", "guided-practice", "independent-practice",
                                             "independent-practice"], 1)],
        "schedule": [{"name": "讲解与练习", "minutes": 60}, {"name": "错题讲解", "minutes": 20},
                     {"name": "机动", "minutes": 10}], "summary": ["每一步都要保持等式两边相等。"],
    }


class HarnessTests(unittest.TestCase):
    def test_generic_topic_renders_without_reciprocal_content(self):
        lesson = parse_lesson(fixture(), LessonRequest(topic="一元一次方程"), {})
        self.assertEqual(validate_lesson(lesson)["status"], "pass")
        self.assertNotIn("反比例", str(lesson_blocks(lesson, teacher=False)))
        with tempfile.TemporaryDirectory() as directory:
            path = render_docx(lesson, Path(directory)/"test.docx", teacher=False)
            with ZipFile(path) as archive:
                xml = archive.read("word/document.xml").decode()
            self.assertNotIn("________", xml)
            self.assertNotIn("两边同时减去2", xml)
            self.assertIn("两边同时减去1", xml)

    def test_no_key_is_not_a_template_fallback(self):
        with patch("k12_exercises_generator.generation.is_configured", return_value=False):
            with self.assertRaises(MiniMaxError):
                generate_lesson(LessonRequest(topic="三角形"), ROOT)

    def test_geometry_uses_its_own_diagram_and_unknown_proof_stays_pending(self):
        payload = fixture()
        payload["title"] = "三角形内角和"
        payload["objectives"][0]["text"] = "用内角和求第三个角"
        payload["knowledge_blocks"][0]["content"] = [
            "三角形有三个内角。", "三个内角的和为180度。", "求第三个角时减去两个已知角。",
        ]
        for item in payload["items"]:
            item.update(prompt="已知三角形两个角都是60度，求第三个角。", answer="60度",
                        solution_steps=["180-60-60=60度。"], checks=[])
        payload["items"][0]["figure"] = {
            "points": {"A": [0, 0], "B": [4, 0], "C": [2, 3.464101615]},
            "segments": [["A", "B"], ["B", "C"], ["C", "A"]], "axes": False,
            "caption": "三角形ABC示意图",
        }
        lesson = parse_lesson(payload, LessonRequest(topic="三角形内角和", grade_or_exam="初一"), {})
        report = validate_lesson(lesson)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(next(c for c in report["checks"] if c["name"] == "arithmetic")["status"], "pending")
        with tempfile.TemporaryDirectory() as directory:
            export_lesson(lesson, Path(directory))
            self.assertEqual(len(lesson.artifacts), 5)
            self.assertNotIn("反比例", str(lesson_blocks(lesson, teacher=True)))

    def test_feedback_and_targeted_replace_preserve_previous_and_locked_items(self):
        previous = parse_lesson(fixture(), LessonRequest(topic="一元一次方程"), {})
        previous.items[0].locked = True
        original = previous.to_dict()
        for target in [None, "q2"]:
            def fake(stage, context, contract):
                if stage == "plan":
                    content = {"title": previous.title, "objectives": ["等式性质"]}
                elif stage == "review":
                    content = {"verdict": "pass", "issues": [], "summary": "模拟复核"}
                else:
                    self.assertEqual(context["feedback"], "增加验算说明")
                    content = content_payload(previous)
                    content["items"][1]["solution_steps"].append("验算：3+2=5，符合原等式。")
                return MiniMaxResult(content, "test-model", {})
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root/"prompts").mkdir()
                (root/"prompts/lesson-harness.md").write_text("Test only")
                revised = generate_lesson(previous.request, root, previous=previous, feedback="增加验算说明",
                                          target_item=target, provider=fake)
                self.assertEqual(revised.id, previous.id)
                self.assertEqual(revised.revision, previous.revision+1)
                self.assertTrue(revised.items[0].locked)
                self.assertEqual(revised.items[0], previous.items[0])
                self.assertEqual(len(revised.items[1].solution_steps), 2)
                self.assertEqual(previous.to_dict(), original)

    def test_pipeline_repairs_then_reviews_and_keeps_usage(self):
        stages = []
        def fake(stage, context, contract):
            stages.append(stage)
            if stage == "plan":
                content = {"title": "等式性质", "objectives": ["理解等式"]}
            elif stage == "review":
                content = {"verdict": "pass", "issues": [], "summary": "模拟复核"}
            else:
                content = fixture()
                if stage == "generate":
                    content["items"][2]["objective_id"] = "missing"
            return MiniMaxResult(content, "test-model", {"total_tokens": 20})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/"prompts").mkdir()
            (root/"prompts/lesson-harness.md").write_text("Test only")
            lesson = generate_lesson(LessonRequest(), root, provider=fake)
            self.assertEqual(stages, ["plan", "generate", "repair", "review"])
            self.assertEqual(len(lesson.artifacts), 4)
            self.assertEqual(lesson.generation_metadata["provider"], "test-provider")

    def test_locked_change_never_publishes_and_budget_is_bounded(self):
        previous = parse_lesson(fixture(), LessonRequest(), {})
        previous.items[0].locked = True
        stages = []
        def fake(stage, context, contract):
            stages.append(stage)
            content = fixture()
            if stage == "plan":
                content = {"title": "改写", "objectives": ["目标"]}
            else:
                content["items"][0]["prompt"] = "错误地改了锁定题"
            return MiniMaxResult(content, "test-model", {})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/"prompts").mkdir()
            (root/"prompts/lesson-harness.md").write_text("Test only")
            with self.assertRaisesRegex(ValueError, "保持题目"):
                generate_lesson(LessonRequest(), root, previous=previous, feedback="补充解释", provider=fake)
            self.assertLessEqual(len(stages), 6)
            self.assertFalse((root/"output").exists())

    def test_malformed_schema_rejects_silent_number_coercion(self):
        payload = fixture()
        payload["items"][0]["estimated_minutes"] = "3"
        with self.assertRaisesRegex(ValueError, "整数"):
            parse_lesson(payload, LessonRequest(), {})

    def test_bad_arithmetic_rejected_and_unknown_proof_not_certified(self):
        payload = fixture()
        payload["items"][0]["checks"][0]["right"] = "99"
        lesson = parse_lesson(payload, LessonRequest(), {})
        self.assertEqual(validate_lesson(lesson)["status"], "fail")
        for item in lesson.items:
            item.checks = []
        report = validate_lesson(lesson)
        self.assertEqual(next(c for c in report["checks"] if c["name"] == "arithmetic")["status"], "pending")
        with self.assertRaises(ValueError):
            arithmetic("__import__('os').getcwd()")

    def test_versions_are_immutable(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LessonStore(Path(directory)/"lessons.db")
            lesson = parse_lesson(fixture(), LessonRequest(), {})
            store.save(lesson)
            with self.assertRaises(sqlite3.IntegrityError):
                store.save(lesson)
            new = copy.deepcopy(lesson)
            new.revision += 1
            new.title = "新版标题"
            store.save(new)
            self.assertNotEqual(store.get(new.id, 1).title, store.get(new.id, 2).title)

    def test_nested_math_and_safe_html(self):
        html = rich_html(r'公式 \(x^{2}+\frac{1}{\sqrt{4}}\) <script>alert(1)</script>')
        self.assertIn("<msup>", html)
        self.assertIn("<msqrt>", html)
        self.assertNotIn("<script>", html)
        self.assertEqual(len(split_inline(r'\(k=xy\)')), 1)
        with self.assertRaises(ValueError):
            parse_math(r"\frac{k}{x")
        with self.assertRaises(ValueError):
            parse_math(r"\unsupported{x}")

    def test_fenced_provider_json(self):
        self.assertEqual(_extract_json('```json\n{"ok":true}\n```'), {"ok": True})

    def test_offline_sample_is_explicit(self):
        with patch("k12_exercises_generator.generation.export_lesson", side_effect=lambda lesson, root: lesson):
            lesson = sample_lesson(ROOT)
        self.assertEqual(lesson.generation_metadata["provider"], "offline-sample")
        self.assertEqual(len([i for i in lesson.items if i.stage == "homework"]), 4)
        self.assertTrue(all(len(b["content"]) >= 4 for b in lesson.knowledge_blocks))
        self.assertEqual(validate_lesson(lesson)["status"], "pass")


if __name__ == "__main__":
    unittest.main()
