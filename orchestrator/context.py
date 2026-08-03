"""工作流上下文：步骤间共享状态、产物注册与模板渲染。"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .utils import ensure_dir, resolve_path

_TEMPLATE_RE = re.compile(r"\{([a-zA-Z0-9_.]+)\}")


@dataclass
class WorkflowContext:
    """一次运行的共享上下文。

    - inputs:    用户输入（topic、episodes 等）
    - steps:     step_id -> {status, result, agent, meta, duration_ms, feedback}
    - artifacts: 产物 key -> 文件路径
    """

    run_id: str
    workflow_name: str
    output_dir: Path
    inputs: dict[str, Any] = field(default_factory=dict)
    steps: dict[str, dict[str, Any]] = field(default_factory=dict)
    artifacts: dict[str, str] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        self.output_dir = ensure_dir(self.output_dir)

    # ---------- 输入 ----------
    def get(self, key: str, default: Any = None) -> Any:
        return self.inputs.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.inputs[key] = value

    # ---------- 步骤结果 ----------
    def step_result(self, step_id: str, default: Any = None) -> Any:
        step = self.steps.get(step_id)
        return step.get("result", default) if step else default

    def record_step(self, step_id: str, data: dict[str, Any]) -> None:
        with self._lock:
            self.steps[step_id] = data

    # ---------- 模板渲染 ----------
    def render(self, template: str) -> str:
        """渲染 {inputs.xxx} / {steps.xxx.result(.yyy)} 占位符；无法解析的占位符替换为空串。"""

        def repl(m: re.Match) -> str:
            path = m.group(1)
            try:
                value = resolve_path(self._tree(), path)
            except KeyError:
                return ""
            if isinstance(value, (dict, list)):
                return json.dumps(value, ensure_ascii=False, indent=2)
            return str(value)

        return _TEMPLATE_RE.sub(repl, template)

    def _tree(self) -> dict[str, Any]:
        return {
            "inputs": self.inputs,
            "steps": {sid: {"result": s.get("result")} for sid, s in self.steps.items()},
        }

    # ---------- 产物 ----------
    def save_artifact(self, key: str, filename: str, content: str) -> Path:
        art_dir = ensure_dir(self.output_dir / "artifacts")
        path = art_dir / filename
        path.write_text(content, encoding="utf-8")
        with self._lock:
            self.artifacts[key] = str(path)
        return path

    def save_json_artifact(self, key: str, filename: str, data: Any) -> Path:
        return self.save_artifact(
            key, filename, json.dumps(data, ensure_ascii=False, indent=2)
        )

    # ---------- 追踪 ----------
    def trace(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "workflow": self.workflow_name,
            "inputs": self.inputs,
            "steps": self.steps,
            "artifacts": self.artifacts,
        }

    def save_trace(self) -> Path:
        path = self.output_dir / "trace.json"
        path.write_text(
            json.dumps(self.trace(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return path