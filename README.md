# 🤖 AI Agent Orchestrator · 多 AI 协作工作流

> 把「一个 AI 打天下」变成「一群 AI 协作流水线」：**DeepSeek/Codex 写剧本、GPT 分配任务、Suno 做音乐、可灵/即梦/Runway 生成动画、其他 AI 做配乐混音**，由一个轻量级引擎统一编排、审查、重跑，产出可直接交付的短剧制作包。

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![CI](https://img.shields.io/github/actions/workflow/status/your-name/ai-agent-orchestrator/ci.yml?label=CI)
![Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)

---

## 目录

- [这个项目解决什么问题](#这个项目解决什么问题)
- [架构总览](#架构总览)
- [快速开始（零配置 Mock 演示）](#快速开始零配置-mock-演示)
- [接入真实 AI（GPT / DeepSeek / Suno / 动画）](#接入真实-aigpt--deepseek--suno--动画)
- [工作流细节](#工作流细节)
- [输出物说明](#输出物说明)
- [如何扩展（新增 Agent / 新流水线）](#如何扩展新增-agent--新流水线)
- [项目结构](#项目结构)
- [开发与测试](#开发与测试)
- [发布到 GitHub](#发布到-github)
- [Roadmap](#roadmap)
- [免责声明](#免责声明)
- [License](#license)

---

## 这个项目解决什么问题

单个 AI 的能力是有限的，但**短剧、短视频、动画、音乐**这类内容生产恰恰是“多工种流水线”：

| 工种 | 适合的 AI |
| --- | --- |
| 剧本创作 | DeepSeek / Codex / Claude |
| 任务分配 / 总控 | GPT |
| 动画 / 视觉生成 | 可灵、即梦、Runway、Pika（可插拔） |
| 音乐制作 | Suno |
| 背景音乐搭配 / 混音 | 任意 LLM（可换其他 AI） |
| 质检 / 审查 | GPT |

本项目提供的不是“又一个 AI 对话壳”，而是一个**面向多 Agent 协作的编排框架**：

1. **Agent 抽象**：任何“能干活的东西”——大模型 API、本地脚本、人工、Suno 网关——只要实现 `run(ctx, task)` 就能接入；
2. **DAG 工作流**：用声明式配置描述步骤之间的依赖，引擎自动拓扑排序、并行执行；
3. **审查-重跑循环**：每个步骤可挂 `gate` 审查 Agent，不通过就带着反馈重跑，模拟真实团队的“改稿”流程；
4. **零依赖**：核心只用 Python 标准库，克隆即可跑；
5. **离线 Mock**：不填任何 API Key 也能完整跑通流水线，方便演示、测试、CI。

---

## 架构总览

```
                        ┌────────────────────────────────────────────┐
   用户输入              │            ai-agent-orchestrator           │
  (topic/想法)          │                                            │
      │                 │   ┌─────────┐    ┌──────────────┐          │
      ▼                 │   │ planner │───▶│ scriptwriter │          │
  ┌────────┐            │   │ 策划 GPT │    │ 剧本 DS/Codex│          │
  │  Runner │ 调度/并行  │   └─────────┘    └──────┬───────┘          │
  │ (引擎)  │ 重试/审查  │                          │                 │
  └───┬────┘            │            ┌─────────────┼─────────────┐   │
      │ 共享 Context     │            ▼             ▼             │   │
      ▼                 │   ┌────────────┐  ┌────────────┐        │   │
  ┌─────────────┐       │   │storyboarder│  │ music(Suno)│        │   │
  │ 步骤结果/产物 │◀──────│   │   分镜     │  │  音乐制作   │        │   │
  │ (JSON/文件)  │       │   └─────┬──────┘  └─────┬──────┘        │   │
  └─────────────┘       │         ▼                │               │   │
                        │   ┌───────────┐          │               │   │
                        │   │ allocator │ 任务分配  │               │   │
                        │   │  (GPT)    │          │               │   │
                        │   └─────┬─────┘          │               │   │
                        │         ▼                │               │   │
                        │   ┌────────────┐  ┌──────▼──────┐        │   │
                        │   │ visual     │  │ dubbing     │        │   │
                        │   │ 动画/视觉   │  │ 配音(可选)   │        │   │
                        │   └─────┬──────┘  └──────┬──────┘        │   │
                        │         └────────┬───────┘               │   │
                        │                   ▼                       │   │
                        │   ┌────────────┐    ┌─────────┐          │   │
                        │   │ mixer 混音  │───▶│ qa 质检  │──▶package│   │
                        │   │ (配乐搭配)  │    │ (审查)   │   打包    │   │
                        │   └────────────┘    └─────────┘          │   │
                        └────────────────────────────────────────────┘
                                    │
                                    ▼
                      output/<run_id>/ 剧本/分镜/任务单/动画提示词/音乐单/混音时间线/质检报告
```

### 核心概念

| 概念 | 说明 | 代码位置 |
| --- | --- | --- |
| `Agent` | 统一接口 `run(ctx, task) -> AgentResult` | `orchestrator/agents.py` |
| `Workflow` / `Step` | 声明式 DAG：步骤、依赖、条件、审查、重试 | `orchestrator/graph.py` |
| `WorkflowContext` | 步骤间共享状态、产物、模板渲染 | `orchestrator/context.py` |
| `Runner` | 调度引擎：拓扑排序、并行、重试、审查循环 | `orchestrator/runner.py` |
| `LLMClient` | OpenAI 兼容客户端（GPT/DeepSeek/通义/豆包…） | `orchestrator/llm.py` |

---

## 快速开始（零配置 Mock 演示）

环境要求：**Python 3.10+**，**零第三方依赖**（测试可选装 pytest）。

```bash
# 1. 进入项目目录
cd ai-agent-orchestrator

# 2. 查看流水线与 Agent 规格
python -m orchestrator list

# 3. 跑一条短剧流水线（Mock 模式，离线可跑）
python -m orchestrator run --pipeline short_drama --topic "校园恋爱反转短剧"

# 4. 带参数运行（集数、开启可选配音步骤）
python -m orchestrator run --pipeline short_drama \
    --topic "重生之我在职场复仇" \
    --input episodes=12 --input dubbing=1

# 5. 运行结束后查看交付物
# output/<run_id>/manifest.json          ← 运行总清单
# output/<run_id>/trace.json             ← 全流程追踪
# output/<run_id>/artifacts/*.json       ← 剧本/分镜/任务单/音乐单/混音时间线...
```

输出预览（步骤级日志）：

```
▶ 工作流「short_drama」开始，共 10 个步骤，run_id=20260803-193954-3998c1
── 步骤 plan（Agent: planner）          ✅ 完成
── 步骤 script（Agent: scriptwriter）   ✅ 完成（人工审查自动通过）
── 步骤 dubbing（Agent: dubbing）       ⏭ 条件不满足，跳过
── 步骤 music（Agent: music）           ✅ 完成
── 步骤 storyboard（Agent: storyboarder）✅ 完成   ← 与 music 并行执行
── 步骤 tasks（Agent: allocator）       ✅ 完成
── 步骤 visual（Agent: visual）         ✅ 完成
── 步骤 mix（Agent: mixer）             ✅ 完成
── 步骤 qa（Agent: qa）                 ✅ 完成
── 步骤 package（Agent: package）       ✅ 完成
```

---

## 接入真实 AI（GPT / DeepSeek / Suno / 动画）

### 1. 配置 `.env`

```bash
cp .env.example .env   # Windows: copy .env.example .env
```

按需填写（**不填的服务自动退回 Mock / 提示词清单模式**）：

| 变量 | 作用 |
| --- | --- |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL` | 策划、任务分配、质检、混音（GPT） |
| `DEEPSEEK_API_KEY` / `DEEPSEEK_BASE_URL` / `DEEPSEEK_MODEL` | 剧本、分镜（DeepSeek，OpenAI 兼容接口） |
| `SUNO_API_KEY` / `SUNO_API_URL` | Suno 音乐生成（第三方网关；不填则输出“音乐制作单”手动使用） |
| `IMAGE_API_KEY` / `IMAGE_BASE_URL` / `IMAGE_MODEL` | 视觉 Agent 的可选封面示例图 |

### 2. 三种运行方式

```bash
# 方式 A：全部真实 API
python -m orchestrator run --pipeline short_drama --topic "悬疑反转短剧" --no-mock

# 方式 B：混合模式（推荐：按角色指定提供商）
# planner=mock 表示策划仍用 Mock，剧本指向 OpenAI，音乐走 Suno，其余默认
python -m orchestrator run --pipeline short_drama \
    --topic "我的AI同事不对劲" \
    --agents planner=mock,scriptwriter=openai,music=suno,mixer=deepseek

# 方式 C：从 JSON 配置文件加载（适合团队共享参数）
python -m orchestrator run --config examples/short_drama.json
```

### 3. 角色 ↔ 提供商对照表

| 步骤 | Agent | 默认提供商 | 说明 |
| --- | --- | --- | --- |
| plan | `planner` | OpenAI (GPT) | 生成制作方案 |
| script | `scriptwriter` | DeepSeek / Codex | 剧本创作 |
| storyboard | `storyboarder` | DeepSeek | 分镜拆解 |
| tasks | `allocator` | OpenAI (GPT) | 制作任务分配 |
| visual | `visual` | 可插拔 | 生成动画提示词；可选调图像 API |
| music | `music` | Suno | 音乐制作单 / 网关生成 |
| dubbing | `dubbing` | 任意 TTS | 配音（默认关闭，`--input dubbing=1`） |
| mix | `mixer` | OpenAI / 其他 | 背景音乐搭配、混音时间线 |
| qa | `qa` | OpenAI (GPT) | 质检与审查 |
| human_review | `human_review` | 人工 | `--interactive` 开启人工确认 |
| package | `package` | 代码 | 交付打包（非 LLM） |

> 💡 **关于 Suno**：Suno 官方暂无公开 API。本项目支持两种用法：
> 1. 配置第三方 Suno 网关（`SUNO_API_URL` + `SUNO_API_KEY`），`SunoAgent` 会自动提交生成；
> 2. 不配置时，输出“音乐制作单”，其中每条 `suno_prompt` 都是为 Suno 优化过的提示词，复制到 Suno 即可出曲。

---

## 工作流细节

### DAG 与并行

```
plan ──▶ script ──┬──▶ storyboard ──▶ tasks ──▶ visual ──┐
                  │                                       ├──▶ mix ──▶ qa ──▶ package
                  └──▶ music ──────────────────────────────┘
                       （storyboard 与 music 互不依赖，自动并行执行）
```

### 审查-重跑循环

- `script` 步骤挂了 `gate: human_review`：`--interactive` 时人工确认剧本，输入修改意见会带着意见重跑；
- `mix` 步骤挂了 `gate: qa`：质检不通过会自动带着反馈重跑（最多 `review_rounds` 次）；
- 任何 Agent 抛异常都会按 `retries` 重试。

### 条件步骤

`dubbing` 步骤的 `condition: {inputs.dubbing}` 为假时自动跳过，且**不影响下游**（mix 依赖它也能正常执行）。

---

## 输出物说明

每次运行产生一个独立目录 `output/<run_id>/`：

```
output/<run_id>/
├── manifest.json          # 总清单（输入、各步骤状态与耗时、产物路径）
├── trace.json             # 全流程追踪（含每步完整结果，可审计）
└── artifacts/
    ├── plan.json          # 制作方案
    ├── script.json        # 剧本
    ├── storyboard.json    # 分镜清单
    ├── tasks.json         # 任务派发单
    ├── visual_prompts.json# 动画提示词清单
    ├── music_sheet.json   # 音乐制作单（Suno 提示词）
    ├── mix_timeline.json  # 配乐混音时间线
    └── qa_report.json     # 质检报告
```

这些 JSON 就是下游工具的“交接单”——例如把 `visual_prompts.json` 喂给动画工具、把 `music_sheet.json` 的提示词贴进 Suno、把 `mix_timeline.json` 交给剪辑软件做音画对齐。

---

## 如何扩展（新增 Agent / 新流水线）

### 新增一个 Agent

任何对象实现 `run(ctx, task)` 即可：

```python
# my_agents.py
from orchestrator.agents import BaseAgent, AgentResult
from orchestrator.context import WorkflowContext

class MyTTSAgent(BaseAgent):
    name = "tts"

    def run(self, ctx: WorkflowContext, task: str) -> AgentResult:
        # 调用你的 TTS 服务，返回结果（dict/str/文件路径均可）
        return AgentResult(output={"audio": "output/voice.mp3"})
```

把它注册到流水线的 `build_agents()` 里即可被 Runner 调度。

### 新增一条流水线

```python
# pipelines/my_pipeline.py
from orchestrator.graph import Step, Workflow

NAME = "my_pipeline"
TITLE = "我的流水线"

def build_workflow() -> Workflow:
    return Workflow(
        name=NAME,
        steps=[
            Step(id="a", agent="planner", task="做 {inputs.topic}"),
            Step(id="b", agent="worker", task="基于 A 的结果加工：\n{steps.a.result}",
                 depends_on=["a"], gate="qa", review_rounds=2),
        ],
    )

def build_agents(mock=True, overrides=None, interactive=False):
    # 参考 pipelines/short_drama.py 的实现
    ...

# pipelines/__init__.py 里注册：
from . import my_pipeline
PIPELINES[my_pipeline.NAME] = my_pipeline
```

然后 `python -m orchestrator list` 就能看到它，`python -m orchestrator run --pipeline my_pipeline ...` 即可运行。

### 接入新的 AI 服务

- **OpenAI 兼容服务**（DeepSeek/通义/豆包/Moonshot/本地 vLLM）：直接改 `.env` 的 `*_BASE_URL` / `*_API_KEY` / `*_MODEL`，无需改代码；
- **非 OpenAI 兼容服务**：写一个 `BaseAgent` 子类，在 `run()` 里调用它的 SDK/HTTP 接口即可（参考 `SunoAgent` / `VisualAgent` 的优雅降级写法）。

---

## 项目结构

```
ai-agent-orchestrator/
├── orchestrator/            # 核心框架（零依赖）
│   ├── agents.py            #   Agent 抽象：LLM / Function / Human
│   ├── context.py           #   共享上下文 + 产物 + 模板渲染
│   ├── graph.py             #   Workflow / Step（DAG 定义）
│   ├── runner.py            #   调度引擎：并行 / 重试 / 审查循环
│   ├── llm.py               #   OpenAI 兼容客户端（标准库实现）
│   ├── prompts.py           #   内置角色 System Prompt
│   ├── cli.py               #   命令行入口
│   └── utils.py             #   .env / JSON 解析 / 工具函数
├── pipelines/
│   ├── short_drama.py       # 短剧制作流水线（示例）
│   └── media_agents.py      # Suno / Visual 真实媒体 Agent
├── examples/
│   └── short_drama.json     # 示例运行配置
├── tests/                   # pytest 测试（17 个用例）
├── .github/workflows/ci.yml # GitHub Actions CI
├── .env.example
├── pyproject.toml
└── README.md
```

---

## 开发与测试

```bash
python -m pip install -e ".[dev]"   # 安装 pytest
python -m pytest -q                 # 运行全部测试
```

CI（`.github/workflows/ci.yml`）会在 Python 3.10 / 3.11 / 3.12 上自动跑测试，无需任何 API Key。

---

## 发布到 GitHub

```bash
# 1. 初始化仓库（本项目已初始化）
git init -b main
git add .
git commit -m "feat: 多 AI Agent 协作工作流框架（短剧流水线示例）"

# 2. 在 GitHub 网页新建空仓库（例如 ai-agent-orchestrator）

# 3. 关联并推送
git remote add origin https://github.com/<你的用户名>/ai-agent-orchestrator.git
git branch -M main
git push -u origin main

# 或安装 GitHub CLI 后一键创建并推送
# gh repo create ai-agent-orchestrator --public --source . --push
```

> ⚠️ 注意：`.env` 已被 `.gitignore` 忽略，**不要把 API Key 提交到仓库**。

---

## Roadmap

- [ ] 断点续跑：从上次失败的步骤继续
- [ ] 步骤级人工审核 UI（Web 面板）
- [ ] 视频/音频真实合成（FFmpeg 对接）
- [ ] 多集批量生产（循环执行流水线）
- [ ] 成本统计与模型路由（按任务自动选最省模型）

---

## 免责声明

- 本项目是**编排框架**，本身不提供任何 AI 模型能力；生成内容的质量取决于所接入的模型与服务。
- Suno 等第三方服务的 API 接入请遵守其服务条款；本项目不内置、不推广任何非官方接口。
- 使用本项目生成的内容，其版权与合规责任由使用者自行承担。
- API Key 属于敏感信息，请妥善保管，切勿提交到公开仓库。

---

## License

[MIT](./LICENSE)