"""真实媒体 Agent：Suno（音乐生成）与 Visual（动画/图像提示词 + 可选封面图生成）。

设计原则：
- 网络不通 / 未配置 Key 时优雅降级，保证流水线可以端到端跑通；
- Suno 官方暂无公开 API，通过可插拔网关（SUNO_API_URL）接入；未配置时输出
  “音乐制作单”，把 suno_prompt 交给用户手动在 Suno 生成。
"""
from __future__ import annotations

import base64
import json
import os
import urllib.request
from typing import Any, Optional

from orchestrator.agents import AgentResult, BaseAgent
from orchestrator.context import WorkflowContext
from orchestrator.llm import LLMClient, LLMConfig
from orchestrator.prompts import MUSIC_SYSTEM, VISUAL_SYSTEM
from orchestrator.utils import ensure_dir, parse_json


class SunoAgent(BaseAgent):
    """Suno 音乐生成 Agent。

    1. 先用 LLM 把任务整理成「音乐制作单」（JSON）；
    2. 若配置了 SUNO_API_URL + SUNO_API_KEY，则逐个曲目提交到网关生成；
       否则标记 submitted=False，提示手动在 Suno 使用 suno_prompt。
    """

    name = "music"

    def __init__(self, **kw: Any):
        super().__init__(name="music", description="音乐制作（Suno）", **kw)
        self.api_url = os.getenv("SUNO_API_URL", "").rstrip("/")
        self.api_key = os.getenv("SUNO_API_KEY", "")
        self.model = os.getenv("SUNO_MODEL", "suno-v4")

    def run(self, ctx: WorkflowContext, task: str) -> AgentResult:
        llm = LLMClient(LLMConfig.from_env("OPENAI", model=os.getenv("OPENAI_MODEL", "gpt-4o-mini")))
        text = llm.chat(
            [
                {"role": "system", "content": MUSIC_SYSTEM},
                {"role": "user", "content": task},
            ],
            json_mode=True,
        )
        sheet = parse_json(text)
        meta: dict[str, Any] = {"submitted": False}

        if self.api_url and self.api_key:
            jobs = []
            for track in sheet.get("tracks", []):
                job = self._submit(track.get("suno_prompt", ""))
                jobs.append(job)
                meta["submitted"] = True
            meta["jobs"] = jobs
        else:
            meta["note"] = (
                "未配置 SUNO_API_URL/SUNO_API_KEY：已输出音乐制作单，"
                "请把 tracks[].suno_prompt 粘贴到 Suno 手动生成。"
            )
        return AgentResult(output=sheet, meta=meta)

    def _submit(self, prompt: str) -> dict[str, Any]:
        url = f"{self.api_url}/api/v1/generate"
        payload = json.dumps(
            {"prompt": prompt, "model": self.model, "n": 1}
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return {"job": data, "prompt_preview": prompt[:120]}


class VisualAgent(BaseAgent):
    """视觉/动画 Agent。

    1. 用 LLM 生成每个镜头的动画提示词清单（可交给可灵/即梦/Runway/Pika）；
    2. 若配置了 IMAGE_API_KEY，则额外为第一个镜头生成一张封面示例图（可选）。
    """

    name = "visual"

    def __init__(self, **kw: Any):
        super().__init__(name="visual", description="动画/视觉生成", **kw)
        self.api_key = os.getenv("IMAGE_API_KEY", "")
        self.base_url = os.getenv("IMAGE_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        self.model = os.getenv("IMAGE_MODEL", "dall-e-3")

    def run(self, ctx: WorkflowContext, task: str) -> AgentResult:
        llm = LLMClient(LLMConfig.from_env("OPENAI", model=os.getenv("OPENAI_MODEL", "gpt-4o-mini")))
        text = llm.chat(
            [
                {"role": "system", "content": VISUAL_SYSTEM},
                {"role": "user", "content": task},
            ],
            json_mode=True,
        )
        prompts = parse_json(text)
        meta: dict[str, Any] = {}
        if self.api_key and prompts.get("prompts"):
            first = prompts["prompts"][0]
            try:
                path = self._generate_image(ctx, first.get("prompt", ""))
                meta["cover_image"] = str(path)
            except Exception as err:  # 网络/额度问题不阻断流水线
                meta["cover_error"] = str(err)
        return AgentResult(output=prompts, meta=meta)

    def _generate_image(self, ctx: WorkflowContext, prompt: str):
        url = f"{self.base_url}/images/generations"
        payload = json.dumps(
            {
                "model": self.model,
                "prompt": prompt,
                "n": 1,
                "size": "1024x1024",
                "response_format": "b64_json",
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        png = base64.b64decode(data["data"][0]["b64_json"])
        art_dir = ensure_dir(ctx.output_dir / "artifacts")
        path = art_dir / "cover_sample.png"
        path.write_bytes(png)
        return path