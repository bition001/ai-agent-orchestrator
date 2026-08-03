"""短剧制作流水线：多 AI Agent 协作的完整示例。

角色分工（与你的设想一一对应）：
  - planner      策划/总控          → GPT（OpenAI）
  - scriptwriter 剧本创作          → DeepSeek / Codex
  - storyboarder 分镜拆解          → DeepSeek / 任意 LLM
  - allocator    制作任务分配      → GPT
  - visual       动画/视觉生成      → 可灵/即梦/Runway/Pika（可插拔）
  - music        音乐制作          → Suno
  - dubbing      配音/TTS（可选）  → 任意 TTS（默认关闭，--input dubbing=1 开启）
  - mixer        背景音乐搭配/混音 → 任意 LLM（可换其他 AI）
  - qa           质检/审查         → GPT
  - human_review 人工审查节点      → 人（--interactive 开启）
  - package      交付打包          → 代码实现（非 LLM）

不配置任何 API Key 时，整条流水线以 Mock 模式离线跑通，输出完整交付物。
"""
from __future__ import annotations

from typing import Any, Optional

from orchestrator.agents import BaseAgent, FunctionAgent, HumanAgent, LLMAgent
from orchestrator.context import WorkflowContext
from orchestrator.graph import Step, Workflow
from orchestrator.prompts import (
    ALLOCATOR_SYSTEM,
    DUBBING_SYSTEM,
    MIXER_SYSTEM,
    PLANNER_SYSTEM,
    QA_SYSTEM,
    SCRIPTWRITER_SYSTEM,
    STORYBOARD_SYSTEM,
)
from .media_agents import SunoAgent, VisualAgent

NAME = "short_drama"
TITLE = "短剧制作流水线"
DESCRIPTION = (
    "策划(GPT) → 剧本(DeepSeek/Codex) → 分镜 → 任务分配(GPT) → "
    "动画(可插拔) → 音乐(Suno) → 配乐混音 → 质检 → 打包"
)

# provider 名称 → 环境变量前缀
PROVIDER_ENV = {
    "openai": "OPENAI",
    "deepseek": "DEEPSEEK",
    "moonshot": "MOONSHOT",
    "suno": "SUNO",
    "image": "IMAGE",
    "generic": "LLM",
}

AGENT_SPECS: dict[str, dict[str, str]] = {
    "planner": {"provider": "openai", "env_prefix": "OPENAI", "role": "策划/任务分配总控（GPT）"},
    "scriptwriter": {"provider": "deepseek", "env_prefix": "DEEPSEEK", "role": "剧本创作（DeepSeek / Codex）"},
    "storyboarder": {"provider": "deepseek", "env_prefix": "DEEPSEEK", "role": "分镜拆解"},
    "allocator": {"provider": "openai", "env_prefix": "OPENAI", "role": "制作任务分配（GPT）"},
    "visual": {"provider": "image", "env_prefix": "IMAGE", "role": "动画/视觉生成（可插拔）"},
    "music": {"provider": "suno", "env_prefix": "SUNO", "role": "音乐制作（Suno）"},
    "dubbing": {"provider": "openai", "env_prefix": "OPENAI", "role": "配音/TTS（可选）"},
    "mixer": {"provider": "openai", "env_prefix": "OPENAI", "role": "背景音乐搭配/混音"},
    "qa": {"provider": "openai", "env_prefix": "OPENAI", "role": "质检/审查"},
    "human_review": {"provider": "human", "env_prefix": "", "role": "人工审查节点"},
    "package": {"provider": "code", "env_prefix": "", "role": "交付打包（代码实现）"},
}

# ---------------------------------------------------------------------------
# Mock 实现（离线可跑，用于演示、测试与 CI）
# ---------------------------------------------------------------------------

def mock_planner(ctx: WorkflowContext, task: str) -> dict:
    topic = ctx.get("topic") or "校园恋爱反转短剧"
    episodes = int(ctx.get("episodes", 10))
    return {
        "title": f"《{topic}》",
        "logline": f"围绕「{topic}」展开的高能反转故事，节奏快、情绪强，共 {episodes} 集，单集 60-90 秒。",
        "style": "甜宠 + 反转 + 快节奏竖屏",
        "audience": "18-30 岁短视频用户",
        "episodes": episodes,
        "episode_duration_s": 90,
        "characters": [
            {"name": "林晚", "role": "女主", "personality": "表面高冷、内心柔软的程序员"},
            {"name": "陆沉", "role": "男主", "personality": "毒舌学霸、隐藏马甲身份"},
        ],
        "key_tasks": ["剧本创作", "分镜拆解", "任务分配", "动画生成", "音乐制作", "配音", "混音", "质检"],
    }


def mock_scriptwriter(ctx: WorkflowContext, task: str) -> dict:
    topic = ctx.get("topic") or "校园恋爱反转短剧"
    return {
        "title": f"《{topic}》第 1 集：图书馆的秘密",
        "logline": "女主在图书馆发现男主日记里的秘密，身份随之反转。",
        "scenes": [
            {
                "scene_id": 1, "location": "图书馆", "time": "白天", "mood": "轻松暧昧",
                "narration": "午后的图书馆，阳光斜洒在书架上。",
                "dialogue": [
                    {"character": "林晚", "line": "这本《算法导论》的借阅记录……怎么只有你一个人？"},
                    {"character": "陆沉", "line": "因为别人都看电子版了，只有我还执着于纸质书。"},
                ],
                "visual": "窗边书架、暖光、两人隔着书架的近距离镜头",
            },
            {
                "scene_id": 2, "location": "天台", "time": "黄昏", "mood": "紧张反转",
                "narration": "天台的风把日记本吹开，秘密浮现。",
                "dialogue": [
                    {"character": "陆沉", "line": "你猜得没错，我就是当年那个匿名举报的人。"},
                    {"character": "林晚", "line": "……原来你一直都知道。"},
                ],
                "visual": "逆光剪影、风吹纸张特写、情绪拉满的慢镜头",
            },
            {
                "scene_id": 3, "location": "校园小径", "time": "夜晚", "mood": "和解温暖",
                "narration": "路灯下，两个人第一次认真对视。",
                "dialogue": [
                    {"character": "林晚", "line": "那本日记的最后一页，是写给我的吗？"},
                    {"character": "陆沉", "line": "现在它是你的了。"},
                ],
                "visual": "暖黄路灯、樱花飘落、中远景双人构图",
            },
        ],
    }


def mock_storyboarder(ctx: WorkflowContext, task: str) -> dict:
    script = ctx.step_result("script") or {}
    shots = []
    for scene in script.get("scenes", []):
        for idx in (1, 2):
            shots.append({
                "shot_id": f"{scene['scene_id']}-{idx}",
                "scene_id": scene["scene_id"],
                "duration_s": 4.5,
                "camera": "中景跟拍" if idx == 1 else "特写推近",
                "emotion": scene["mood"],
                "visual_prompt": (
                    f"{scene['visual']}，{scene['mood']}氛围，竖屏 9:16，电影感打光，"
                    f"{'人物互动中景' if idx == 1 else '情绪大特写'}"
                ),
            })
    return {"shots": shots, "total_duration_s": sum(s["duration_s"] for s in shots)}


def mock_allocator(ctx: WorkflowContext, task: str) -> dict:
    shots = (ctx.step_result("storyboard") or {}).get("shots", [])
    assignees = ["动画生成", "配音TTS", "音效库"]
    tasks = []
    for i, shot in enumerate(shots):
        tasks.append({
            "task_id": f"T-{shot['shot_id']}",
            "assignee": assignees[i % len(assignees)],
            "shot_ids": [shot["shot_id"]],
            "deliverable": f"{shot['shot_id']}.mp4",
            "priority": "高",
        })
    return {
        "tasks": tasks,
        "strategy": "画面由动画生成负责，配音与音效并行铺底，音乐单独走 Suno。",
    }


def mock_visual(ctx: WorkflowContext, task: str) -> dict:
    shots = (ctx.step_result("storyboard") or {}).get("shots", [])
    prompts = []
    for shot in shots:
        prompts.append({
            "shot_id": shot["shot_id"],
            "tool": "可灵/即梦/Runway/Pika（可插拔）",
            "prompt": shot["visual_prompt"],
            "style": "2.5D 动漫 + 电影感",
            "negative_prompt": "低清晰度、崩坏、文字水印",
        })
    return {"prompts": prompts, "note": "将提示词喂给所选动画工具，产出镜头素材。"}


def mock_music(ctx: WorkflowContext, task: str) -> dict:
    moods = ["轻松暧昧", "紧张反转", "和解温暖"]
    tracks = [{
        "track_id": "M-theme", "purpose": "主题曲/片头", "style": "流行电子",
        "tempo_bpm": 110, "key": "G大调", "mood": "青春能量", "duration_s": 30,
        "lyrics_hint": "关于暗恋与秘密的短句",
        "suno_prompt": "[Genre: pop, electronic] 轻快、青春、心跳感，女声，[Keys: G major]，[BPM: 110]",
    }]
    for i, mood in enumerate(moods, start=1):
        tracks.append({
            "track_id": f"M-{i}", "purpose": f"场景配乐（{mood}）", "style": "轻音乐/氛围",
            "tempo_bpm": 80, "key": "C大调", "mood": mood, "duration_s": 20,
            "lyrics_hint": "",
            "suno_prompt": f"[Genre: ambient, cinematic] {mood}氛围背景乐，[BPM: 80]，纯音乐",
        })
    return {
        "tracks": tracks,
        "note": "把 suno_prompt 粘贴到 Suno 生成，或用 SunoAgent 自动调用网关。",
    }


def mock_dubbing(ctx: WorkflowContext, task: str) -> dict:
    script = ctx.step_result("script") or {}
    lines = []
    for scene in script.get("scenes", []):
        for d in scene.get("dialogue", []):
            lines.append({
                "line_id": f"L-{scene['scene_id']}",
                "character": d["character"],
                "text": d["line"],
                "emotion": scene["mood"],
                "tts_provider": "火山/微软/ElevenLabs（可插拔）",
            })
    return {"lines": lines}


def mock_mixer(ctx: WorkflowContext, task: str) -> dict:
    shots = (ctx.step_result("storyboard") or {}).get("shots", [])
    tracks = (ctx.step_result("music") or {}).get("tracks", [])
    timeline = []
    cursor = 0.0
    for i, shot in enumerate(shots):
        track = tracks[((i % (len(tracks) - 1)) + 1)] if len(tracks) > 1 else tracks[0]
        timeline.append({
            "shot_id": shot["shot_id"],
            "track_id": track["track_id"],
            "start_s": round(cursor, 1),
            "end_s": round(cursor + shot["duration_s"], 1),
            "volume": 0.35,
            "fade_in_s": 0.4,
            "fade_out_s": 0.6,
            "sfx": "翻书声" if i == 0 else "",
        })
        cursor += shot["duration_s"]
    return {"timeline": timeline, "note": "情绪变化处自动切换配乐，音量避免盖过人声。"}


def mock_qa(ctx: WorkflowContext, task: str) -> dict:
    return {
        "approved": True,
        "score": 92,
        "issues": [],
        "feedback": "整体完整，节奏与情绪闭环，可直接进入制作。",
    }


def mock_package(ctx: WorkflowContext, task: str) -> dict:
    """交付打包：把各步骤产物落盘成文件，返回交付清单（代码实现，非 LLM）。"""
    deliverables: dict[str, str] = {}
    for key, filename in [
        ("plan", "plan.json"),
        ("script", "script.json"),
        ("storyboard", "storyboard.json"),
        ("tasks", "tasks.json"),
        ("visual", "visual_prompts.json"),
        ("music", "music_sheet.json"),
        ("mix", "mix_timeline.json"),
        ("qa", "qa_report.json"),
    ]:
        result = ctx.step_result(key)
        if result is not None:
            path = ctx.save_json_artifact(key, filename, result)
            deliverables[key] = str(path)
    return {
        "workflow": ctx.workflow_name,
        "title": (ctx.step_result("plan") or {}).get("title", ""),
        "deliverables": deliverables,
        "artifacts_dir": str(ctx.output_dir / "artifacts"),
    }


MOCK_IMPLS = {
    "planner": mock_planner,
    "scriptwriter": mock_scriptwriter,
    "storyboarder": mock_storyboarder,
    "allocator": mock_allocator,
    "visual": mock_visual,
    "music": mock_music,
    "dubbing": mock_dubbing,
    "mixer": mock_mixer,
    "qa": mock_qa,
}

_SYSTEM_PROMPTS = {
    "planner": PLANNER_SYSTEM,
    "scriptwriter": SCRIPTWRITER_SYSTEM,
    "storyboarder": STORYBOARD_SYSTEM,
    "allocator": ALLOCATOR_SYSTEM,
    "mixer": MIXER_SYSTEM,
    "qa": QA_SYSTEM,
    "dubbing": DUBBING_SYSTEM,
}

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Agent 构建
# ---------------------------------------------------------------------------

def build_real_agent(name: str, spec: dict[str, str]) -> BaseAgent:
    if name == "music":
        return SunoAgent()
    if name == "visual":
        return VisualAgent()
    env_prefix = spec.get("env_prefix") or PROVIDER_ENV.get(spec.get("provider", "openai"), "OPENAI")
    return LLMAgent(
        name=name,
        description=spec.get("role", ""),
        system_prompt=_SYSTEM_PROMPTS.get(name),
        env_prefix=env_prefix,
        json_mode=True,
    )


def build_agent(
    name: str, spec: dict[str, str], mode: str, *, interactive: bool = False
) -> BaseAgent:
    """按模式构建单个 Agent：human / code / mock / real。"""
    if name == "human_review":
        return HumanAgent(
            name=name,
            description=spec.get("role", ""),
            input_fn=input if interactive else None,
        )
    if name == "package":
        agent = FunctionAgent(mock_package, name=name, description=spec.get("role", ""))
        agent.mode = "code"
        return agent
    if mode == "human":
        return HumanAgent(
            name=name,
            description=spec.get("role", ""),
            input_fn=input if interactive else None,
        )
    if mode == "mock":
        agent = FunctionAgent(MOCK_IMPLS[name], name=name, description=spec.get("role", ""))
        agent.mode = "mock"
        return agent
    return build_real_agent(name, spec)


def build_agents(
    mock: bool = True,
    overrides: Optional[dict[str, str]] = None,
    interactive: bool = False,
) -> dict[str, BaseAgent]:
    """构建流水线的全部 Agent。

    overrides: agent 名 -> mock / human / 提供商名(openai|deepseek|moonshot|suno|image)
    例如 {"scriptwriter": "openai"} 表示把剧本 Agent 指向 OpenAI。
    """
    overrides = overrides or {}
    agents: dict[str, BaseAgent] = {}
    for name, spec in AGENT_SPECS.items():
        mode = overrides.get(name, "mock" if mock else "real")
        if mode not in {"mock", "real", "human"}:
            mode = "real"
        agents[name] = build_agent(name, spec, mode, interactive=interactive)
    # 覆盖：provider 重定向（作用于真实模式）
    for name, provider in overrides.items():
        if name not in AGENT_SPECS:
            raise ValueError(f"未知 Agent: {name}，可用: {', '.join(AGENT_SPECS)}")
        if provider in {"mock", "human"}:
            agents[name] = build_agent(name, AGENT_SPECS[name], provider, interactive=interactive)
            continue
        if name == "human_review":
            continue
        spec = dict(AGENT_SPECS[name])
        spec["env_prefix"] = PROVIDER_ENV.get(provider, spec.get("env_prefix", "OPENAI"))
        agents[name] = build_agent(name, spec, "real", interactive=interactive)
    return agents


# 工作流定义
# ---------------------------------------------------------------------------

TASKS = {
    "plan": (
        "请根据用户想法生成一部短剧的制作方案。\n"
        "用户想法：{inputs.topic}\n集数：{inputs.episodes}"
    ),
    "script": "请根据以下制作方案创作第 1 集完整剧本（含场景、旁白、对白、画面提示）。\n{steps.plan.result}",
    "storyboard": "请为以下剧本做分镜拆解，输出镜头清单（镜头号、时长、机位、情绪、画面提示词）。\n{steps.script.result}",
    "music": "请为剧本制作背景音乐制作单（片头曲 + 各场景配乐），包含可直接用于 Suno 的提示词。\n{steps.script.result}",
    "tasks": "请把以下分镜拆解成制作任务单，分配给不同执行方（动画生成/配音/音乐/音效）。\n{steps.storyboard.result}",
    "dubbing": "请根据剧本生成配音/TTS 台词单（角色、台词、情绪、音色建议）。\n{steps.script.result}",
    "visual": "请为任务单中的每个镜头生成可直接交给 AI 动画工具（可灵/即梦/Runway/Pika）的提示词。\n{steps.tasks.result}",
    "mix": (
        "请为每个镜头搭配背景音乐与音效，输出时间线（镜头、曲目、入点、出点、音量、淡入淡出）。\n"
        "镜头清单：\n{steps.storyboard.result}\n音乐单：\n{steps.music.result}"
    ),
    "qa": "请对整包产出做终审质检，输出 {\"approved\": bool, \"score\": 0-100, \"issues\": [], \"feedback\": \"\"}。\n{steps.mix.result}",
    "package": "汇总整包产出为交付清单。",
}


def build_workflow() -> Workflow:
    return Workflow(
        name=NAME,
        description=DESCRIPTION,
        steps=[
            Step(id="plan", agent="planner", task=TASKS["plan"],
                 description="策划：生成制作方案", retries=2),

            Step(id="script", agent="scriptwriter", task=TASKS["script"],
                 description="剧本创作", depends_on=["plan"],
                 gate="human_review", review_rounds=2),

            Step(id="storyboard", agent="storyboarder", task=TASKS["storyboard"],
                 description="分镜拆解", depends_on=["script"]),

            Step(id="music", agent="music", task=TASKS["music"],
                 description="音乐制作（Suno）", depends_on=["script"]),

            Step(id="tasks", agent="allocator", task=TASKS["tasks"],
                 description="制作任务分配（GPT）", depends_on=["storyboard"]),

            Step(id="dubbing", agent="dubbing", task=TASKS["dubbing"],
                 description="配音/TTS（可选）", depends_on=["script"],
                 condition="{inputs.dubbing}"),

            Step(id="visual", agent="visual", task=TASKS["visual"],
                 description="动画/视觉提示词", depends_on=["tasks"]),

            Step(id="mix", agent="mixer", task=TASKS["mix"],
                 description="配乐混音时间线",
                 depends_on=["visual", "music", "storyboard", "dubbing"],
                 gate="qa", review_rounds=2),

            Step(id="qa", agent="qa", task=TASKS["qa"],
                 description="终审质检", depends_on=["mix", "script"]),

            Step(id="package", agent="package", task=TASKS["package"],
                 description="交付打包",
                 depends_on=["qa", "plan", "script", "storyboard",
                             "tasks", "visual", "music", "mix"]),
        ],
    )