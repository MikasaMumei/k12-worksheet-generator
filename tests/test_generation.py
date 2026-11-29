from __future__ import annotations

import copy
import unittest
from fractions import Fraction

from k12_exercises_generator.schemas import LessonRequest
from k12_exercises_generator.topics.reciprocal_intro import build_lesson, replace_item
from k12_exercises_generator.validation import validate_lesson


class LessonGenerationTests(unittest.TestCase):
    def test_basic_lesson_is_valid_and_exactly_90_minutes(self) -> None:
        lesson = build_lesson(LessonRequest(), seed=1)
        report = validate_lesson(lesson)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(sum(part["minutes"] for part in lesson.schedule), 90)
        self.assertEqual(lesson.request.difficulty, "basic")
        self.assertFalse(any(item.difficulty == "medium" for item in lesson.items))

    def test_medium_adds_only_the_combined_step_item(self) -> None:
        lesson = build_lesson(LessonRequest(difficulty="medium"), seed=1)
        report = validate_lesson(lesson)
        medium = [item for item in lesson.items if item.difficulty == "medium"]
        self.assertEqual(report["status"], "pass")
        self.assertEqual(len(medium), 1)
        item = medium[0]
        self.assertEqual(Fraction(item.parameters["k"], item.parameters["x"]), Fraction(-2))
        self.assertEqual(item.answer, "y=-2")

    def test_invalid_zero_parameter_is_rejected(self) -> None:
        lesson = build_lesson(LessonRequest())
        target = next(item for item in lesson.items if item.template_id == "substitute-value")
        target.parameters["x"] = 0
        report = validate_lesson(lesson)
        self.assertEqual(report["status"], "fail")
        self.assertTrue(any("0 参数" in error for error in report["errors"]))

    def test_wrong_answer_is_rejected(self) -> None:
        lesson = build_lesson(LessonRequest())
        target = next(item for item in lesson.items if item.template_id == "point-to-expression")
        target.answer = "y=999/x"
        report = validate_lesson(lesson)
        self.assertEqual(report["status"], "fail")
        self.assertTrue(any("答案不一致" in error for error in report["errors"]))

    def test_replace_changes_one_unlocked_item_and_increments_revision(self) -> None:
        lesson = build_lesson(LessonRequest())
        before = copy.deepcopy(lesson.to_dict())
        replace_item(lesson, "B3")
        self.assertEqual(lesson.revision, 2)
        for old, new in zip(before["items"], lesson.to_dict()["items"], strict=True):
            if old["id"] == "B3":
                self.assertNotEqual(old["parameters"], new["parameters"])
            else:
                self.assertEqual(old, new)
        self.assertEqual(validate_lesson(lesson)["status"], "pass")

    def test_locked_item_cannot_be_replaced(self) -> None:
        lesson = build_lesson(LessonRequest())
        target = next(item for item in lesson.items if item.id == "B3")
        target.locked = True
        with self.assertRaisesRegex(ValueError, "已锁定"):
            replace_item(lesson, "B3")

    def test_input_limit_is_enforced(self) -> None:
        with self.assertRaisesRegex(ValueError, "4000"):
            build_lesson(LessonRequest(input_text="x" * 4001))

    def test_out_of_scope_input_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "另建后续课次"):
            build_lesson(LessonRequest(input_mode="examples", input_text="反比例函数面积规律与一次函数交点"))


if __name__ == "__main__":
    unittest.main()
