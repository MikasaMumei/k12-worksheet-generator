from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from k12_exercises_generator.rendering.figures import render_reciprocal_graph


class FigureTests(unittest.TestCase):
    def test_graph_is_rendered_at_print_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = render_reciprocal_graph(Path(directory) / "graph.png", k=6, point=(2, 3))
            with Image.open(path) as image:
                self.assertEqual(image.size, (1200, 760))
                self.assertEqual(image.format, "PNG")

    def test_mismatched_point_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "不在曲线上"):
                render_reciprocal_graph(Path(directory) / "graph.png", k=6, point=(2, 4))


if __name__ == "__main__":
    unittest.main()
