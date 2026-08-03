"""命令行入口：python -m orchestrator list / run ..."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .utils import load_dotenv


def _force_utf8_stdio() -> None:
    """Windows 控制台默认 GBK，无法打印 emoji；统一改为 UTF-8 输出。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="orchestrator",
        description="多 AI Agent 协作工作流编排框架（零依赖，内置短剧制作流水线）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="列出可用流水线、步骤与 Agent 规格")
    p_list.add_argument("--pipeline", default=None, help="只看某个流水线")

    p_run = sub.add_parser("run", help="运行一条流水线")
    p_run.add_argument("--pipeline", default="", help="流水线名称（见 list）；与 --config 二选一）")
    p_run.add_argument("--topic", default="", help="主题/想法（短剧流水线的主输入）")
    p_run.add_argument(
        "--input", action="append", default=[], metavar="KEY=VALUE",
        help="其他输入，可多次传递，如 --input episodes=5 --input dubbing=1",
    )
    p_run.add_argument(
        "--agents", default="", metavar="A=B,...",
        help="Agent 覆盖配置，如 planner=mock,script=openai,music=suno",
    )
    p_run.add_argument("--no-mock", action="store_true", help="全部使用真实 API Agent（需配置 .env）")
    p_run.add_argument("--interactive", action="store_true", help="开启人工审查节点（剧本需人工确认）")
    p_run.add_argument("--sequential", action="store_true", help="关闭并行执行")
    p_run.add_argument("--output-dir", default="output", help="输出目录（默认 output）")
    p_run.add_argument("--config", default="", metavar="PATH", help="从 JSON 文件加载运行配置")
    return parser


def parse_agent_overrides(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if not text:
        return out
    for pair in text.split(","):
        pair = pair.strip()
        if not pair:
            continue
        if "=" not in pair:
            raise SystemExit(f"--agents 格式错误: {pair}（应为 agent=provider，如 script=deepseek）")
        name, _, provider = pair.partition("=")
        out[name.strip()] = provider.strip()
    return out


def _load_config(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"配置文件不存在: {path}")
    return json.loads(p.read_text(encoding="utf-8"))


# ----------------------------------------------------------------------
def cmd_list(args: argparse.Namespace) -> int:
    from pipelines import PIPELINES

    for name, mod in PIPELINES.items():
        if args.pipeline and name != args.pipeline:
            continue
        print(f"\n▶ {name} — {mod.TITLE}")
        print(f"  {mod.DESCRIPTION}")
        wf = mod.build_workflow()
        print("  工作流步骤（DAG）:")
        for s in wf.steps:
            deps = f"  依赖: {','.join(s.depends_on)}" if s.depends_on else "  起点"
            cond = f"  条件: {s.condition}" if s.condition else ""
            gate = f"  审查: {s.gate}" if s.gate else ""
            print(f"    - {s.id:<12} agent={s.agent:<14} {s.description}{deps}{cond}{gate}")
        print("  Agent 规格:")
        for an, spec in mod.AGENT_SPECS.items():
            print(
                f"    - {an:<14} provider={spec.get('provider', ''):<9} "
                f"env={spec.get('env_prefix', '-'):<9} {spec.get('role', '')}"
            )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from pipelines import PIPELINES

    cfg: dict = {}
    if args.config:
        cfg = _load_config(args.config)

    pipeline_name = cfg.get("pipeline") or args.pipeline
    if not pipeline_name:
        raise SystemExit("请指定 --pipeline 或使用 --config 提供流水线名称")
    if pipeline_name not in PIPELINES:
        print(f"未知流水线: {pipeline_name}。可用: {', '.join(PIPELINES)}")
        return 1
    mod = PIPELINES[pipeline_name]

    mock = cfg.get("mock", not args.no_mock)
    interactive = cfg.get("interactive", args.interactive)
    output_dir = cfg.get("output_dir", args.output_dir)
    overrides = parse_agent_overrides(args.agents)
    overrides.update({k: str(v) for k, v in (cfg.get("agents") or {}).items()})

    inputs: dict = {"topic": args.topic, "episodes": "10"}
    for kv in args.input:
        key, _, value = kv.partition("=")
        inputs[key.strip()] = value.strip()
    inputs.update(cfg.get("inputs") or {})
    inputs.setdefault("episodes", "10")

    agents = mod.build_agents(mock=mock, overrides=overrides, interactive=interactive)
    workflow = mod.build_workflow()

    print(f"\n流水线: {pipeline_name}")
    print(f"输入:   {json.dumps(inputs, ensure_ascii=False)}")
    print("Agent 配置:")
    for name in sorted(agents):
        a = agents[name]
        icon = {"real": "R", "mock": "M", "code": "C", "human": "H"}.get(a.mode, "?")
        print(f"  [{icon}] {name:<14} {getattr(a, 'description', '')}")

    from .runner import RunOptions, Runner

    options = RunOptions(
        output_dir=Path(output_dir),
        parallel=not args.sequential,
        interactive=interactive,
    )
    Runner(workflow, agents, options).run(inputs)
    return 0


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdio()
    args = build_parser().parse_args(argv)
    load_dotenv()
    if args.command == "list":
        return cmd_list(args)
    if args.command == "run":
        return cmd_run(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())