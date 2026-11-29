from __future__ import annotations

import copy
import html
import re
from dataclasses import dataclass, field

from docx.oxml import OxmlElement
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Flowable

SYMBOLS = {
    "times": "×", "div": "÷", "cdot": "·", "ne": "≠", "neq": "≠", "le": "≤", "leq": "≤",
    "ge": "≥", "geq": "≥", "pm": "±", "pi": "π", "alpha": "α", "beta": "β", "theta": "θ",
    "angle": "∠", "triangle": "△", "cong": "≌", "parallel": "∥", "perp": "⊥", "circ": "°",
    "infty": "∞", "because": "∵", "therefore": "∴", "in": "∈", "to": "→",
}
INLINE = re.compile(r"\\\((.*?)\\\)|\$([^$]+)\$", re.S)


@dataclass
class Node:
    kind: str
    text: str = ""
    children: list[Node] = field(default_factory=list)


@dataclass(frozen=True)
class Segment:
    kind: str
    value: str


def mark_legacy_math(text: str) -> str:
    """Adapt only unmarked legacy text, leaving existing formulas intact."""
    def convert(value: str) -> str:
        return re.sub(
            r"y=(-?\d+|k)/([a-z]|-?\d+|_{2,})(?!\w)",
            lambda m: rf"\(y=\frac{{{m[1]}}}{{{m[2].replace('_', '□')}}}\)", value,
        )
    pieces, cursor = [], 0
    for match in INLINE.finditer(text):
        pieces.extend([convert(text[cursor:match.start()]), match[0]])
        cursor = match.end()
    pieces.append(convert(text[cursor:]))
    return "".join(pieces)


def split_inline(text: str) -> list[Segment]:
    text = mark_legacy_math(text)
    result, cursor = [], 0
    for match in INLINE.finditer(text):
        if match.start() > cursor:
            result.append(Segment("text", text[cursor:match.start()]))
        result.append(Segment("math", match[1] if match[1] is not None else match[2]))
        cursor = match.end()
    if cursor < len(text):
        result.append(Segment("text", text[cursor:]))
    for s in result:
        if s.kind == "text" and ("\\(" in s.value or "\\)" in s.value):
            raise ValueError("公式定界符没有闭合")
    return result


class Parser:
    def __init__(self, source: str):
        if len(source) > 800:
            raise ValueError("单个公式超过800字符")
        self.source, self.pos, self.depth = source, 0, 0

    def group(self) -> Node:
        if self.pos >= len(self.source):
            raise ValueError("公式缺少操作数")
        if self.source[self.pos] != "{":
            return self.atom()
        self.pos += 1
        self.depth += 1
        if self.depth > 12:
            raise ValueError("公式嵌套过深")
        node = self.sequence(closing=True)
        self.depth -= 1
        return node

    def atom(self) -> Node:
        c = self.source[self.pos]
        if c == "{":
            return self.group()
        self.pos += 1
        if c != "\\":
            return Node("text", c)
        match = re.match(r"[a-zA-Z]+|.", self.source[self.pos:])
        if not match:
            raise ValueError("不完整的LaTeX命令")
        name = match[0]
        self.pos += len(name)
        if name in {"frac", "dfrac", "tfrac"}:
            return Node("frac", children=[self.group(), self.group()])
        if name == "sqrt":
            return Node("sqrt", children=[self.group()])
        if name in {"left", "right"}:
            return Node("text", "")
        if name in SYMBOLS:
            return Node("text", SYMBOLS[name])
        if name in {",", ";", " ", "quad", "qquad"}:
            return Node("text", " ")
        if name in {"{", "}", "%", "_"}:
            return Node("text", name)
        raise ValueError(f"暂不支持公式命令 \\{name}；请使用分行文字或受支持的公式")

    def sequence(self, *, closing: bool = False) -> Node:
        nodes = []
        while self.pos < len(self.source):
            c = self.source[self.pos]
            if c == "}":
                if not closing:
                    raise ValueError("公式多了右花括号")
                self.pos += 1
                return Node("row", children=nodes)
            if c in "^_":
                self.pos += 1
                if not nodes:
                    raise ValueError("上下标缺少底数")
                nodes.append(Node("sup" if c == "^" else "sub", children=[nodes.pop(), self.group()]))
            else:
                nodes.append(self.atom())
        if closing:
            raise ValueError("公式花括号没有闭合")
        return Node("row", children=nodes)


def parse_math(text: str) -> Node:
    return Parser(text).sequence()


def _omml(parent, node: Node) -> None:
    if node.kind == "row":
        for child in node.children:
            _omml(parent, child)
    elif node.kind == "text":
        run, text = OxmlElement("m:r"), OxmlElement("m:t")
        text.text = node.text
        run.append(text)
        parent.append(run)
    else:
        names = {"frac": ("f", ["num", "den"]), "sqrt": ("rad", ["e"]),
                 "sup": ("sSup", ["e", "sup"]), "sub": ("sSub", ["e", "sub"])}
        tag, slots = names[node.kind]
        root = OxmlElement(f"m:{tag}")
        if node.kind == "sqrt":
            root.append(OxmlElement("m:deg"))
        for slot, child in zip(slots, node.children, strict=True):
            element = OxmlElement(f"m:{slot}")
            _omml(element, child)
            root.append(element)
        parent.append(root)


def append_rich_paragraph(paragraph, text: str) -> None:
    for s in split_inline(text):
        if s.kind == "text":
            paragraph.add_run(s.value)
        else:
            root = OxmlElement("m:oMath")
            _omml(root, parse_math(s.value))
            paragraph._p.append(root)


def _mathml(node: Node) -> str:
    if node.kind == "text":
        return f"<mi>{html.escape(node.text)}</mi>"
    tag = {"row": "mrow", "frac": "mfrac", "sqrt": "msqrt", "sup": "msup", "sub": "msub"}[node.kind]
    return f"<{tag}>" + "".join(_mathml(child) for child in node.children) + f"</{tag}>"


def rich_html(text: str) -> str:
    return "".join(
        html.escape(s.value).replace("\n", "<br>") if s.kind == "text" else
        '<math xmlns="http://www.w3.org/1998/Math/MathML">' + _mathml(parse_math(s.value)) + "</math>"
        for s in split_inline(text)
    )


@dataclass
class Box:
    width: float
    ascent: float
    descent: float
    text: str = ""
    size: float = 11
    children: list = field(default_factory=list)
    lines: list = field(default_factory=list)


def box(node: Node, font: str, size: float) -> Box:
    if node.kind == "text":
        return Box(pdfmetrics.stringWidth(node.text, font, size), size * .82, size * .23, node.text, size)
    if node.kind == "row":
        children, width, asc, desc = [], 0., 0., 0.
        for child in node.children:
            b = box(child, font, size)
            children.append((width, 0, b))
            width += b.width
            asc, desc = max(asc, b.ascent), max(desc, b.descent)
        return Box(width, asc, desc, children=children)
    if node.kind == "frac":
        n, d = [box(c, font, size * .85) for c in node.children]
        w, axis = max(n.width, d.width) + 5, size * .25
        ny, dy = axis + 2 + n.descent, axis - 2 - d.ascent
        return Box(w, ny + n.ascent, max(0, -dy + d.descent),
                   children=[((w-n.width)/2, ny, n), ((w-d.width)/2, dy, d)],
                   lines=[(1, axis, w-1, axis)])
    if node.kind == "sqrt":
        inner, root = box(node.children[0], font, size), box(Node("text", "√"), font, size)
        return Box(root.width + inner.width + 2, inner.ascent + 2, inner.descent,
                   children=[(0, 0, root), (root.width, 0, inner)],
                   lines=[(root.width, inner.ascent+1, root.width+inner.width+1, inner.ascent+1)])
    base, power = box(node.children[0], font, size), box(node.children[1], font, size*.7)
    y = base.ascent*.7 if node.kind == "sup" else -size*.3
    return Box(base.width+power.width, max(base.ascent, y+power.ascent), max(base.descent, power.descent-y),
               children=[(0, 0, base), (base.width, y, power)])


def draw_box(canvas, value: Box, x: float, y: float, font: str) -> None:
    if value.text:
        canvas.setFont(font, value.size)
        canvas.drawString(x, y, value.text)
    for dx, dy, child in value.children:
        draw_box(canvas, child, x+dx, y+dy, font)
    canvas.setLineWidth(.5)
    for x1, y1, x2, y2 in value.lines:
        canvas.line(x+x1, y+y1, x+x2, y+y2)


class RichMathLine(Flowable):
    """Wrap text and recursive math boxes using actual print dimensions."""
    def __init__(self, text: str, *, font_name: str, font_size: float, color, indent: float = 0):
        super().__init__()
        self.font_name, self.font_size, self.color, self.indent = font_name, font_size, color, indent
        self.tokens = []
        self.fixed = None
        self.spaceAfter = 4
        for s in split_inline(text):
            if s.kind == "math":
                self.tokens.append(box(parse_math(s.value), font_name, font_size))
            else:
                self.tokens.extend(None if c == "\n" else box(Node("text", c), font_name, font_size) for c in s.value)

    def wrap(self, availWidth, availHeight):  # noqa: N803
        if self.fixed is not None:
            self.rows = self.fixed
        else:
            self.rows, row, width = [], [], 0
            for token in self.tokens:
                if token is not None and token.width > availWidth-self.indent:
                    raise ValueError("单个公式超过版心宽度，请拆成多行")
                carry = []
                if (token is not None and row and width+token.width > availWidth-self.indent
                        and token.text in "，。；：！？、）】" and len(row) > 1):
                    carry = [row.pop()]
                if token is None or (row and width+token.width > availWidth-self.indent):
                    self.rows.append(row)
                    row, width = carry, sum(b.width for b in carry)
                if token is not None:
                    row.append(token)
                    width += token.width
            if row:
                self.rows.append(row)
        self.heights = [max((b.ascent for b in r), default=9) + max((b.descent for b in r), default=3) + 5
                        for r in self.rows]
        self.width, self.height = availWidth, sum(self.heights)
        return self.width, self.height

    def split(self, availWidth, availHeight):  # noqa: N803
        self.wrap(availWidth, availHeight)
        used, count = 0, 0
        for h in self.heights:
            if used+h > availHeight:
                break
            used, count = used+h, count+1
        if not count or count == len(self.rows):
            return []
        if len(self.rows)-count == 1:
            count -= 1
        if count < 2:
            return []
        first, second = copy.copy(self), copy.copy(self)
        first.fixed, second.fixed = self.rows[:count], self.rows[count:]
        return [first, second]

    def draw(self):
        self.canv.setFillColor(self.color)
        self.canv.setStrokeColor(self.color)
        top = self.height
        for row, height in zip(self.rows, self.heights, strict=True):
            y = top - max((b.ascent for b in row), default=9)
            x = self.indent
            for b in row:
                draw_box(self.canv, b, x, y, self.font_name)
                x += b.width
            top -= height


def has_math(text: str) -> bool:
    return any(s.kind == "math" for s in split_inline(text))
