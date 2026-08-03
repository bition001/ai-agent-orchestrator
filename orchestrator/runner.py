"""工作流执行引擎：拓扑调度、并行执行、失败重试、审查-重跑循环。"""
from __future__ import annotations

import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from .agents import AgentResult, BaseAgent
from .context import WorkflowContext
from .graph import Step, Workflow, WorkflowError
from .utils import ensure_dir, parse_json


@dataclass
class RunOptions:
    output_dir: Path = Path("output")
    parallel: bool = True
    max_workers: int = 4
    interactive: bool = False
    on_step_start: Optional[Callable[[Step], None]] = None
    on_step_end: Optional[Callable[[Step, WorkflowContext], None]] = None


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        v = value.strip().lower()
        if v in {"", "false", "0", "no", "off", "none", "null", "[]", "{}"}:
            return False
        if v in {"true", "1", "yes", "on"}:
            return True
        return bool(v)
    return bool(value)


class Runner:
    """执行一个 Workflow：按拓扑顺序调度步骤，支持并行、重试与审查循环。"""

    def __init__(
        self,
        workflow: Workflow,
        agents: dict[str, BaseAgent],
        options: Optional[RunOptions] = None,
    ):
        self.workflow = workflow
        self.agents = agents
        self.options = options or RunOptions()

    # ------------------------------------------------------------------
    def run(self, inputs: Optional[dict[str, Any]] = None) -> WorkflowContext:
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        ctx = WorkflowContext(
            run_id=run_id,
            workflow_name=self.workflow.name,
            output_dir=ensure_dir(self.options.output_dir / run_id),
            inputs=dict(inputs or {}),
        )
        missing = [s.agent for s in self.workflow.steps if s.agent not in self.agents]
        if missing:
            raise WorkflowError(f"缺少 Agent: {sorted(set(missing))}")

        order = self.workflow.topological_order()
        total = len(order)
        done: set[str] = set()
        lock = threading.Lock()

        print(f"\n▶ 工作流「{self.workflow.name}」开始，共 {total} 个步骤，run_id={run_id}")
        print(f"  输出目录: {ctx.output_dir}\n")

        try:
            while len(done) < total:
                with lock:
                    candidates = [
                        s
                        for s in self.workflow.ready_steps(done)
                        if s.id not in done
                    ]
                if not candidates:
                    break
                self._execute_batch(ctx, candidates, done, lock)
        except Exception:
            ctx.save_trace()
            raise

        skipped = [s.id for s in self.workflow.steps if s.id not in done]
        if skipped:
            print(f"\n⚠ 以下步骤未执行（条件不满足或依赖失败）: {skipped}")

        trace_path = ctx.save_trace()
        manifest_path = self._write_manifest(ctx)
        self._print_summary(ctx)
        print(f"\n✅ 工作流完成")
        print(f"   · 追踪:    {trace_path}")
        print(f"   · 总清单:  {manifest_path}")
        print(f"   · 产物:    {ctx.output_dir / 'artifacts'}")
        return ctx

    # ------------------------------------------------------------------
    def _execute_batch(
        self, ctx: WorkflowContext, steps: list[Step], done: set[str], lock: threading.Lock
    ) -> None:
        steps = sorted(steps, key=lambda s: s.id)
        parallel = self.options.parallel and len(steps) > 1
        if not parallel:
            for s in steps:
                self._run_step_wrapper(ctx, s, done, lock)
            return
        with ThreadPoolExecutor(max_workers=min(self.options.max_workers, len(steps))) as pool:
            futures = {pool.submit(self._run_step_wrapper, ctx, s, done, lock): s for s in steps}
            for fut in as_completed(futures):
                step = futures[fut]
                fut.result()  # 异常会在此处抛出，终止运行

    def _run_step_wrapper(
        self, ctx: WorkflowContext, step: Step, done: set[str], lock: threading.Lock
    ) -> None:
        try:
            self._run_step(ctx, step)
        finally:
            with lock:
                done.add(step.id)

    # ------------------------------------------------------------------
    def _condition_ok(self, ctx: WorkflowContext, step: Step) -> bool:
        cond = step.condition
        if not cond:
            return True
        rendered = ctx.render(cond)
        value: Any = cond if rendered == cond else rendered
        return _truthy(value)

    def _run_step(self, ctx: WorkflowContext, step: Step) -> None:
        start = time.monotonic()
        task = ctx.render(step.task) if step.task else f"请完成步骤：{step.description}"
        print(f"── 步骤 {step.id}（Agent: {step.agent}）", flush=True)

        # 条件跳过
        if not self._condition_ok(ctx, step):
            ctx.record_step(
                step.id, {"status": "skipped", "result": None, "duration_ms": 0}
            )
            print("   ⏭ 条件不满足，跳过")
            return

        # 执行（带重试）
        result, meta = self._execute_with_retry(ctx, step, task)

        # 审查-重跑循环
        feedback = ""
        if step.gate and step.gate in self.agents:
            for rnd in range(1, step.review_rounds + 1):
                verdict = self._review(ctx, step, result, task, rnd)
                if verdict.get("approved"):
                    break
                feedback = verdict.get("feedback") or verdict.get("comment", "")
                print(f"   🔁 审查未通过（第 {rnd} 轮），带着反馈重跑...")
                result, meta = self._execute_with_retry(ctx, step, task, feedback=feedback)
            else:
                print("   ⚠ 达到最大审查轮次，采用最后一次结果")

        duration_ms = int((time.monotonic() - start) * 1000)
        ctx.record_step(
            step.id,
            {
                "status": "ok",
                "agent": step.agent,
                "result": result,
                "meta": meta,
                "duration_ms": duration_ms,
                "feedback": feedback,
            },
        )
        print(f"   ✅ 完成（{duration_ms} ms）")
        if self.options.on_step_end:
            self.options.on_step_end(step, ctx)

    def _execute_with_retry(
        self, ctx: WorkflowContext, step: Step, task: str, feedback: str = ""
    ) -> tuple[Any, dict[str, Any]]:
        prompt = task
        if feedback:
            prompt = task + f"\n\n[上一轮评审反馈，必须据此修改]\n{feedback}"
        last_err: Optional[Exception] = None
        for attempt in range(1, max(1, step.retries) + 1):
            try:
                res: AgentResult = self.agents[step.agent].run(ctx, prompt)
                return res.output, res.meta
            except Exception as err:
                last_err = err
                if attempt < step.retries:
                    print(f"   ⚠ Agent 执行失败（第 {attempt} 次），重试中...")
                    time.sleep(1.0 * attempt)
        raise WorkflowError(
            f"步骤 {step.id} 的 Agent {step.agent} 重试 {step.retries} 次后仍失败: {last_err}"
        )

    def _review(
        self, ctx: WorkflowContext, step: Step, result: Any, task: str, rnd: int
    ) -> dict[str, Any]:
        if isinstance(result, str):
            result_text = result[:4000]
        else:
            result_text = json.dumps(result, ensure_ascii=False, indent=2)[:4000]
        review_task = (
            f"你是本工作流的质检/审查 Agent，请审查步骤「{step.id}」的产出是否合格。\n\n"
            f"原始任务：\n{task[:3000]}\n\n"
            f"产出：\n{result_text}\n\n"
            '请严格只输出 JSON：{"approved": true或false, "score": 0到100,'
            '"feedback": "不合格时给出具体修改意见；合格则为空字符串"}'
        )
        out = self.agents[step.gate].run(ctx, review_task).output
        if isinstance(out, dict):
            return out
        try:
            return parse_json(str(out))
        except ValueError:
            return {"approved": True, "feedback": ""}

    # ------------------------------------------------------------------
    def _write_manifest(self, ctx: WorkflowContext) -> Path:
        manifest = {
            "workflow": self.workflow.name,
            "run_id": ctx.run_id,
            "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "inputs": ctx.inputs,
            "summary": {
                sid: {"status": s.get("status"), "duration_ms": s.get("duration_ms")}
                for sid, s in ctx.steps.items()
            },
            "artifacts": ctx.artifacts,
        }
        path = ctx.output_dir / "manifest.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def _print_summary(self, ctx: WorkflowContext) -> None:
        print("\n── 步骤汇总 ──────────────────────────────")
        for sid in self.workflow.topological_order():
            s = ctx.steps.get(sid, {})
            status = s.get("status", "?")
            ms = s.get("duration_ms", 0)
            mark = {"ok": "✅", "skipped": "⏭", "failed": "❌"}.get(status, "•")
            print(f"  {mark} {sid:<12} {status:<8} {ms:>6} ms")