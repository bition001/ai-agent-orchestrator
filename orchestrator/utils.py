"""通用工具：环境变量、JSON 解析、文件 IO、路径解析。"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_dotenv(path: str | os.PathLike | None = None) -> None:
    """极简 .env 加载器：不覆盖已存在的环境变量。"""
    candidates = [Path(path)] if path else [Path.cwd() / ".env"]
    for p in candidates:
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def parse_json(text: str) -> Any:
    """从 LLM 输出中稳健地提取 JSON（自动去除 markdown 代码围栏）。"""
    if text is None:
        raise ValueError("空输出，无法解析 JSON")
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s*```$", "", text, flags=re.MULTILINE)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # 尝试截取最外层成对的花括号 / 方括号
    for start, end in (("{", "}"), ("[", "]")):
        s = text.find(start)
        if s == -1:
            continue
        depth, in_str, esc = 0, False, False
        for i in range(s, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == start:
                depth += 1
            elif ch == end:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[s : i + 1])
                    except json.JSONDecodeError:
                        break
    raise ValueError(f"无法从输出中解析 JSON: {text[:200]}...")


def resolve_path(data: Any, path: str) -> Any:
    """按点分路径从嵌套 dict/list 中取值，如 steps.script.result.title。"""
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict):
            if part not in cur:
                raise KeyError(f"路径不存在: {path}")
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit():
            cur = cur[int(part)]
        else:
            raise KeyError(f"路径不存在: {path}")
    return cur


def sleep_with_backoff(attempt: int, base: float = 1.0) -> None:
    time.sleep(base * (2 ** (attempt - 1)))