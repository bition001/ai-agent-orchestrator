"""OpenAI 兼容的 LLM 客户端（仅标准库 urllib）。

支持任何 OpenAI 兼容服务：OpenAI / DeepSeek / Moonshot / 通义 / 豆包 / 本地 vLLM 等，
通过 base_url + api_key + model 三个配置即可切换。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional


class LLMError(RuntimeError):
    pass


@dataclass
class LLMConfig:
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    temperature: float = 0.7
    max_tokens: int = 2048
    timeout: int = 120

    @classmethod
    def from_env(cls, prefix: str = "OPENAI", **overrides: Any) -> "LLMConfig":
        def env(name: str, default: str = "") -> str:
            return os.getenv(name) or default

        cfg = cls(
            api_key=env(f"{prefix}_API_KEY", env("OPENAI_API_KEY")),
            base_url=env(
                f"{prefix}_BASE_URL",
                env("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            ),
            model=env(f"{prefix}_MODEL", env("OPENAI_MODEL", "gpt-4o-mini")),
        )
        for key, value in overrides.items():
            if value is not None:
                setattr(cfg, key, value)
        return cfg


class LLMClient:
    """调用任意 OpenAI 兼容的 chat/completions 接口，带重试与 JSON 模式。"""

    def __init__(self, config: Optional[LLMConfig] = None):
        self.config = config or LLMConfig()

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        json_mode: bool = False,
        max_retries: int = 3,
    ) -> str:
        url = self.config.base_url.rstrip("/") + "/chat/completions"
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": (
                self.config.temperature if temperature is None else temperature
            ),
            "max_tokens": self.config.max_tokens if max_tokens is None else max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.api_key}",
        }
        last_err: Optional[Exception] = None
        for attempt in range(1, max_retries + 1):
            try:
                req = urllib.request.Request(url, data=body, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                return data["choices"][0]["message"]["content"]
            except (
                urllib.error.URLError,
                urllib.error.HTTPError,
                KeyError,
                json.JSONDecodeError,
            ) as err:
                last_err = err
                if attempt < max_retries:
                    time.sleep(1.5 * attempt)
        raise LLMError(f"LLM 调用失败（{self.config.model}）: {last_err}")