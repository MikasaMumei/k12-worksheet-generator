from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def validate_figure(spec: dict) -> None:
    def number(n):
        return type(n) in {int, float} and math.isfinite(n) and abs(n) <= 100
    points = spec.get("points", {})
    if not isinstance(points, dict) or len(points) > 20:
        raise ValueError("图形点数最多20个")
    for label, point in points.items():
        if not isinstance(label, str) or len(label) > 8:
            raise ValueError("点标签过长")
        if not isinstance(point, list) or len(point) != 2 or not all(number(n) for n in point):
            raise ValueError("点坐标必须是两个有限数，范围-100到100")
    segments = spec.get("segments", [])
    if not isinstance(segments, list) or len(segments) > 40:
        raise ValueError("图形线段最多40条")
    for segment in segments:
        if not isinstance(segment, list) or len(segment) != 2 or any(p not in points for p in segment):
            raise ValueError("线段引用了不存在的点")
    curves = spec.get("curves", [])
    if not isinstance(curves, list) or len(curves) > 3:
        raise ValueError("最多3条曲线")
    for curve in curves:
        if not isinstance(curve, dict) or curve.get("kind") not in {"linear", "quadratic", "reciprocal"}:
            raise ValueError("不支持的曲线类型")
        for name, value in curve.items():
            if name != "kind" and not number(value):
                raise ValueError("曲线参数必须是有限数")
        if curve["kind"] == "reciprocal" and not curve.get("k"):
            raise ValueError("反比例函数k不能为0")
    bounds = spec.get("range", [-6, 6, -6, 6])
    if (not isinstance(bounds, list) or len(bounds) != 4 or not all(number(n) for n in bounds)
            or bounds[1]-bounds[0] < .1 or bounds[3]-bounds[2] < .1):
        raise ValueError("图形范围无效")
    if not points and not curves:
        raise ValueError("图形没有点或曲线")
    if "caption" in spec and not isinstance(spec["caption"], str):
        raise ValueError("图注必须是文字")
    if set(spec) - {"points", "segments", "axes", "caption", "curves", "range"}:
        raise ValueError("图形包含工具尚不支持的属性")


def render_figure(spec: dict, output_path: Path) -> Path:
    validate_figure(spec)
    points = spec.get("points", {})
    if "range" in spec:
        xmin, xmax, ymin, ymax = spec["range"]
    elif points and not spec.get("curves"):
        xs, ys = [p[0] for p in points.values()], [p[1] for p in points.values()]
        xmin, xmax, ymin, ymax = min(xs)-1, max(xs)+1, min(ys)-1, max(ys)+1
    else:
        xmin, xmax, ymin, ymax = -6, 6, -6, 6
    width, height, margin = 1000, 706, 80
    scale = min((width-2*margin)/(xmax-xmin), (height-2*margin)/(ymax-ymin))
    cx, cy = (xmin+xmax)/2, (ymin+ymax)/2

    def xy(x, y):
        return width/2+(x-cx)*scale, height/2-(y-cy)*scale

    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    if spec.get("axes"):
        if ymin <= 0 <= ymax:
            draw.line([xy(xmin, 0), xy(xmax, 0)], fill="black", width=2)
            x, y = xy(xmax, 0)
            draw.polygon([(x, y), (x-13, y-6), (x-13, y+6)], fill="black")
            draw.text((x-15, y+8), "x", font=_font(24), fill="black")
        if xmin <= 0 <= xmax:
            draw.line([xy(0, ymin), xy(0, ymax)], fill="black", width=2)
            x, y = xy(0, ymax)
            draw.polygon([(x, y), (x-6, y+13), (x+6, y+13)], fill="black")
            draw.text((x+10, y), "y", font=_font(24), fill="black")
        if xmin <= 0 <= xmax and ymin <= 0 <= ymax:
            x, y = xy(0, 0)
            draw.text((x+7, y+7), "O", font=_font(24), fill="black")
    for curve in spec.get("curves", []):
        part, last_x = [], None
        for i in range(1201):
            x = xmin+(xmax-xmin)*i/1200
            if curve["kind"] == "reciprocal":
                y = curve["k"]/x if abs(x) > 1e-8 else float("inf")
            else:
                y = curve.get("a", 1)*x + curve.get("b", 0)
                if curve["kind"] == "quadratic":
                    y = curve.get("a", 1)*x*x+curve.get("b", 0)*x+curve.get("c", 0)
            crossing = curve["kind"] == "reciprocal" and last_x is not None and last_x*x <= 0
            if not ymin <= y <= ymax or crossing:
                if len(part) > 1:
                    draw.line(part, fill="black", width=3)
                part = []
            if ymin <= y <= ymax:
                part.append(xy(x, y))
            last_x = x
        if len(part) > 1:
            draw.line(part, fill="black", width=3)
    for a, b in spec.get("segments", []):
        draw.line([xy(*points[a]), xy(*points[b])], fill="black", width=3)
    for label, (x, y) in points.items():
        if not xmin <= x <= xmax or not ymin <= y <= ymax:
            raise ValueError("图形点超出绘图范围")
        px, py = xy(x, y)
        draw.ellipse((px-4, py-4, px+4, py+4), fill="black")
        draw.text((px+10, py-27), label, font=_font(25), fill="black")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, dpi=(260, 260))
    return output_path


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render_reciprocal_graph(
    output_path: Path,
    *,
    k: int = 6,
    point: tuple[int, int] | None = (2, 3),
    width: int = 1200,
    height: int = 760,
) -> Path:
    if k == 0:
        raise ValueError("k 不能为 0")
    if point is not None and point[0] * point[1] != k:
        raise ValueError("标注点不在曲线上")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = _font(25)
    small_font = _font(21)
    margin = 72
    x_limit, y_limit = 7.0, 7.0
    plot_w, plot_h = width - 2 * margin, height - 2 * margin

    def px(x: float) -> float:
        return margin + (x + x_limit) / (2 * x_limit) * plot_w

    def py(y: float) -> float:
        return height - margin - (y + y_limit) / (2 * y_limit) * plot_h

    # light grid
    for value in range(-6, 7):
        draw.line([(px(value), py(-y_limit)), (px(value), py(y_limit))], fill="#e5e7eb", width=1)
        draw.line([(px(-x_limit), py(value)), (px(x_limit), py(value))], fill="#e5e7eb", width=1)

    # axes and arrowheads
    axis_color = "#111827"
    draw.line([(px(-x_limit), py(0)), (px(x_limit), py(0))], fill=axis_color, width=3)
    draw.line([(px(0), py(-y_limit)), (px(0), py(y_limit))], fill=axis_color, width=3)
    draw.polygon([(px(x_limit), py(0)), (px(x_limit) - 18, py(0) - 8), (px(x_limit) - 18, py(0) + 8)], fill=axis_color)
    draw.polygon([(px(0), py(y_limit)), (px(0) - 8, py(y_limit) + 18), (px(0) + 8, py(y_limit) + 18)], fill=axis_color)
    draw.text((px(x_limit) - 25, py(0) + 10), "x", font=font, fill=axis_color)
    draw.text((px(0) + 12, py(y_limit) - 4), "y", font=font, fill=axis_color)
    draw.text((px(0) + 8, py(0) + 7), "O", font=small_font, fill=axis_color)

    for value in range(-6, 7):
        if value == 0:
            continue
        draw.line([(px(value), py(0) - 5), (px(value), py(0) + 5)], fill=axis_color, width=2)
        draw.line([(px(0) - 5, py(value)), (px(0) + 5, py(value))], fill=axis_color, width=2)
        if value in {-6, -3, 3, 6}:
            draw.text((px(value) - 9, py(0) + 9), str(value), font=small_font, fill=axis_color)
            draw.text((px(0) + 9, py(value) - 13), str(value), font=small_font, fill=axis_color)

    curve_color = "#1d4ed8"
    # Separate the two branches explicitly. Values outside the visible y-range are skipped.
    for start, end in [(-7.0, -0.08), (0.08, 7.0)]:
        points: list[tuple[float, float]] = []
        steps = 1600
        for index in range(steps + 1):
            x = start + (end - start) * index / steps
            y = k / x
            if math.isfinite(y) and -y_limit <= y <= y_limit:
                points.append((px(x), py(y)))
            elif len(points) > 1:
                draw.line(points, fill=curve_color, width=4)
                points = []
        if len(points) > 1:
            draw.line(points, fill=curve_color, width=4)

    if point is not None:
        x, y = point
        radius = 8
        draw.ellipse(
            [(px(x) - radius, py(y) - radius), (px(x) + radius, py(y) + radius)],
            fill="#b91c1c",
        )
        draw.text((px(x) + 12, py(y) - 34), f"P({x},{y})", font=font, fill="#7f1d1d")

    draw.text((margin + 10, margin + 5), f"y={k}/x", font=font, fill=curve_color)
    image.save(output_path, format="PNG", dpi=(220, 220))
    return output_path
