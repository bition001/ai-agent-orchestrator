"""Agent 抽象与内置实现。

核心思想：任何“能干活的东西”都可以是 Agent——大模型 API、本地脚本、人工、Suno 网关、
图像生成服务……只要实现统一接口 run(ctx, task) -> AgentResult 即可接入编排器。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .context import WorkflowContext
from .llm import LLMClient, LLMConfig
from .utils import parse_json


class AgentError(RuntimeError):
    pass


@dataclass
class AgentResult:
    output: Any = None
    meta: dict[str, Any] = field(default_factory=dict)


class BaseAgent(ABC):
    """所有 Agent 的基类：接收任务文本，返回 AgentResult。"""

    name: str = "base"
    description: str = ""

    def __init__(
        self,
        name: Optional[str] = None,
        description: Optional[str] = None,
        config: Optional[dict[str, Any]] = None,
    ):
        if name:
            self.name = name
        if description:
            self.description = description
        self.config = config or {}
        self.mode: str = "real"  # real / mock / code / human

    @abstractmethod
    def run(self, ctx: WorkflowContext, task: str) -> AgentResult:
        """执行一个任务，返回结果。task 是渲染后的任务文本。"""

    def __repr__(self) -> str:
        return f"<Agent {self.name} ({self.mode})>"


class LLMAgent(BaseAgent):
    """通用 LLM Agent，兼容 OpenAI / DeepSeek / Moonshot / 通义 / 豆包 等。

    - env_prefix: 读取 {PREFIX}_API_KEY / {PREFIX}_BASE_URL / {PREFIX}_MODEL
    - json_mode:  为 True 时要求模型输出 JSON 并自动解析为 dict/list
    """

    system_prompt: str = "你是一个专业、严谨的 AI 助手。直接输出结果，不要输出多余的解释。"

    def __init__(
        self,
        *,
        name: str,
        description: str = "",
        system_prompt: Optional[str] = None,
        llm: Optional[LLMClient] = None,
        env_prefix: str = "OPENAI",
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        json_mode: bool = False,
        **kw: Any,
    ):
        super().__init__(name=name, description=description, **kw)
        self.system_prompt = system_prompt or self.system_prompt
        self.llm = llm or LLMClient(LLMConfig.from_env(env_prefix, model=model))
        if model:
            self.llm.config.model = model
        self.temperature = temperature
        self.json_mode = json_mode

    def run(self, ctx: WorkflowContext, task: str) -> AgentResult:
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": task},
        ]
        text = self.llm.chat(
            messages, temperature=self.temperature, json_mode=self.json_mode
        )
        output: Any = text
        if self.json_mode:
            try:
                output = parse_json(text)
            except ValueError:
                output = {"raw": text}
        return AgentResult(output=output, meta={"model": self.llm.config.model})


class FunctionAgent(BaseAgent):
    """把普通函数包装成 Agent，便于接入本地工具、脚本、Codex CLI 等。"""

    def __init__(
        self,
        func: Callable[[WorkflowContext, str], Any],
        *,
        name: str,
        description: str = "",
        **kw: Any,
    ):
        super().__init__(name=name, description=description, **kw)
        self.func = func

    def run(self, ctx: WorkflowContext, task: str) -> AgentResult:
        return AgentResult(output=self.func(ctx, task))


class HumanAgent(BaseAgent):
    """人工审查/确认节点。input_fn 为 None 时自动通过（适合 CI 与非交互场景）。"""

    def __init__(self, input_fn: Optional[Callable[[str], str]] = None, **kw: Any):
        super().__init__(**kw)
        self.mode = "human"
        self.input_fn = input_fn

    def run(self, ctx: WorkflowContext, task: str) -> AgentResult:
        if self.input_fn is None:
            print("   （人工审查未开启：自动通过）")
            return AgentResult(output={"approved": True, "comment": "auto-approved"})
        print("\n" + "=" * 66)
        print(f"[人工审查 · {self.name}] 请确认以下内容：\n")
        print(task[:4000])
        answer = self.input_fn(
            "\n输入 y/回车 通过；输入修改意见后回车将带着意见重跑: "
        ).strip()
        if answer.lower() in {"", "y", "yes", "ok", "通过", "pass"}:
            return AgentResult(output={"approved": True, "comment": answer})
        return AgentResult(output={"approved": False, "comment": answer})