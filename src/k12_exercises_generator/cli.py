"""Validate and export worksheets without sending them to a service."""

import argparse
import json
from pathlib import Path

from .contracts import parse_lesson
from .generation import export_lesson, sample_lesson
from .rendering.reportlab_pdf import WorksheetFontError
from .schemas import LessonRequest
from .validation import validate_lesson, validate_request


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("sample", help="Export the bundled offline lesson")
    render = commands.add_parser("render", help="Validate and export a lesson JSON file")
    render.add_argument("input", type=Path)
    render.add_argument("--minutes", type=int, default=90)
    render.add_argument("--difficulty", choices=("basic", "medium"), default="basic")
    for command in (sample, render):
        command.add_argument("--output-dir", type=Path, default=Path("output"))
    args = parser.parse_args(argv)
    try:
        if args.command == "sample":
            lesson = sample_lesson(Path.cwd(), output_dir=args.output_dir)
        else:
            request = LessonRequest(difficulty=args.difficulty, duration_minutes=args.minutes)
            validate_request(request)
            payload = json.loads(args.input.read_text(encoding="utf-8"))
            lesson = parse_lesson(payload, request, {"provider": "local-json"})
            report = validate_lesson(lesson)
            if report["errors"]:
                raise ValueError("；".join(report["errors"]))
            lesson.validation_report = report
            export_lesson(lesson, Path.cwd(), output_dir=args.output_dir)
    except (ValueError, OSError, WorksheetFontError) as error:
        parser.exit(1, f"导出失败：{error}\n")
    for warning in lesson.validation_report.get("warnings", []):
        print(f"提示：{warning}")
    for path in lesson.artifacts.values():
        print(args.output_dir / path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
