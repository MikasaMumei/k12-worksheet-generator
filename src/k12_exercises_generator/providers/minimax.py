from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


class MiniMaxError(RuntimeError):
    pass


@dataclass(slots=True)
class MiniMaxResult:
    content: dict[str, Any]
    model: str
    usage: dict[str, Any]


def is_configured() -> bool:
    return bool(os.environ.get("MINIMAX_API_KEY"))


def _extract_json(text: str) -> dict[str, Any]:
    if not isinstance(text, str):
        raise MiniMaxError("模型响应缺少文本正文")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MiniMaxError("模型没有返回可解析JSON；请检查公式中的反斜杠转义") from exc
    if not isinstance(value, dict):
        raise MiniMaxError("模型返回的顶层结构不是对象")
    return value


def call_json(stage: str, context: dict, contract: str, *, timeout: int = 120) -> MiniMaxResult:
    key = os.environ.get("MINIMAX_API_KEY")
    if not key:
        raise MiniMaxError("尚未配置 MiniMax Key；可以先查看排版样板，真实生成不会用固定模板代替。")
    model = os.environ.get("MINIMAX_MODEL", "MiniMax-M3")
    base = os.environ.get("MINIMAX_BASE_URL", "https://api.minimax.io/v1").rstrip("/")
    instructions = {
        "plan": "先规划而非写完整讲义。返回 {title, rationale, objectives:[string], units:[string], "
                "question_budget:{worked, guided, independent, homework}, "
                "timing:[{name,minutes}], limitations:[string]}。",
        "generate": "按教学规范和本次plan生成完整讲义JSON。若有previous与feedback，按反馈修订；"
                    "严格保持locked题目逐字段不变。返回讲义对象本身。",
        "repair": "按照errors修复candidate，返回完整讲义JSON。保留用户要求及locked题目，不只返回改动片段。",
        "review": "审阅本次讲义的题干、答案、解析及教学有效性。重新解题，不因已有答案而默认正确。"
                  "逐题检查概念、推导、图形条件、难度，检查解释是否有依据而非空洞复述。"
                  "返回 {verdict:'pass'或'revise', issues:[string], summary:string}。"
                  "此结论仅为模型复核，不能代替证明。",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": contract+"\n\n当前任务："+instructions[stage]},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ],
        "temperature": .2, "max_completion_tokens": 14000, "reasoning_split": True,
    }
    request = urllib.request.Request(
        base+"/chat/completions", data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer "+key, "Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = json.loads(response.read(2_000_000).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Never echo provider bodies, which might repeat input or credentials.
        raise MiniMaxError(f"MiniMax 请求失败（HTTP {exc.code}），请检查地址、Key、权限或额度。") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise MiniMaxError("MiniMax 连接失败或超时；原讲义保留，可稍后重试。") from exc
    except (ValueError, UnicodeError) as exc:
        raise MiniMaxError("MiniMax 返回了无效响应") from exc
    try:
        choice = raw["choices"][0]
        if choice.get("finish_reason") == "length":
            raise MiniMaxError("模型输出被截断，请缩小本次专题或题量后重试")
        content = _extract_json(choice["message"]["content"])
    except (KeyError, IndexError, TypeError) as exc:
        raise MiniMaxError("MiniMax 响应缺少正文") from exc
    return MiniMaxResult(content, str(raw.get("model") or model), raw.get("usage") or {})
