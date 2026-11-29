from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from docx import Document

from k12_exercises_generator.rendering.math import append_rich_paragraph, split_inline


class MathRenderingTests(unittest.TestCase):
    def test_legacy_fraction_is_recognised_as_math(self) -> None:
        segments = split_inline("已知 y=6/x，当 x=2 时求 y。")
        self.assertTrue(any(segment.kind == "math" and "frac" in segment.value for segment in segments))

    def test_docx_contains_native_omml_fraction(self) -> None:
        document = Document()
        paragraph = document.add_paragraph()
        append_rich_paragraph(paragraph, r"\(y=\frac{k}{x}\)")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "math.docx"
            document.save(path)
            with ZipFile(path) as archive:
                xml = archive.read("word/document.xml").decode("utf-8")
        self.assertIn("<m:oMath>", xml)
        self.assertIn("<m:f>", xml)


if __name__ == "__main__":
    unittest.main()
