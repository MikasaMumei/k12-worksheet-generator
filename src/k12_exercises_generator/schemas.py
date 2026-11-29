from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Difficulty = Literal["basic", "medium"]
InputMode = Literal["idea", "knowledge", "examples"]
ItemRole = Literal[
    "diagnostic", "worked-example", "guided-practice", "independent-practice", "optional"
]


@dataclass(slots=True)
class LessonRequest:
    difficulty: Difficulty = "basic"
    input_mode: InputMode = "idea"
    input_text: str = ""
    duration_minutes: int = 90
    grade_or_exam: str = "初三"
    use_ai: bool = False
    topic: str = ""
    subject: str = "数学"
    textbook: str = ""
    region: str = ""


@dataclass(slots=True)
class LessonItem:
    id: str
    number: str
    role: ItemRole
    objective_id: str
    method_id: str
    prompt: str
    answer: str
    solution_steps: list[str]
    difficulty: Difficulty = "basic"
    required: bool = True
    estimated_minutes: int = 2
    hints: list[str] = field(default_factory=list)
    misconception: str = ""
    template_id: str = ""
    parameters: dict[str, int] = field(default_factory=dict)
    workspace_lines: int = 2
    locked: bool = False
    stage: str = "class"
    workspace_mm: int = 18
    figure: dict[str, Any] = field(default_factory=dict)
    checks: list[dict[str, str]] = field(default_factory=list)


@dataclass(slots=True)
class Lesson:
    id: str
    revision: int
    created_at: str
    request: LessonRequest
    title: str
    subtitle: str
    review_status: str
    objectives: list[dict[str, str]]
    prerequisites: list[str]
    scope_exclusions: list[str]
    knowledge_blocks: list[dict[str, Any]]
    method_cards: list[dict[str, Any]]
    items: list[LessonItem]
    schedule: list[dict[str, Any]]
    summary: list[str]
    generation_metadata: dict[str, Any]
    validation_report: dict[str, Any] = field(default_factory=dict)
    artifacts: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def lesson_from_dict(data: dict[str, Any]) -> Lesson:
    request = LessonRequest(**data["request"])
    items = [LessonItem(**item) for item in data["items"]]
    remaining = {key: value for key, value in data.items() if key not in {"request", "items"}}
    return Lesson(request=request, items=items, **remaining)
