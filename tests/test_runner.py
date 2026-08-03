from pathlib import Path

from orchestrator.agents import AgentResult, BaseAgent, FunctionAgent
from orchestrator.graph import Step, Workflow
from orchestrator.runner import Runner, RunOptions
from pipelines.short_drama import build_agents, build_workflow


def test_end_to_end_mock(tmp_path: Path):
    wf = build_workflow()
    agents = build_agents(mock=True)
    ctx = Runner(wf, agents, RunOptions(output_dir=tmp_path, parallel=False)).run(
        {"topic": "测试主题", "episodes": "3"}
    )
    assert set(ctx.steps) == {s.id for s in wf.steps}
    for sid, s in ctx.steps.items():
        if sid == "dubbing":
            assert s["status"] == "skipped"
        else:
            assert s["status"] == "ok", f"{sid} 未成功: {s}"
    assert (ctx.output_dir / "trace.json").exists()
    assert (ctx.output_dir / "manifest.json").exists()
    assert len(ctx.steps["script"]["result"]["scenes"]) >= 1


def test_end_to_end_mock_parallel(tmp_path: Path):
    wf = build_workflow()
    agents = build_agents(mock=True)
    ctx = Runner(wf, agents, RunOptions(output_dir=tmp_path, parallel=True)).run(
        {"topic": "x"}
    )
    ok = [sid for sid, s in ctx.steps.items() if s["status"] == "ok"]
    assert len(ok) == len(wf.steps) - 1  # dubbing 默认跳过


def test_optional_dubbing_runs(tmp_path: Path):
    wf = build_workflow()
    agents = build_agents(mock=True)
    ctx = Runner(wf, agents, RunOptions(output_dir=tmp_path)).run(
        {"topic": "x", "dubbing": "1"}
    )
    assert ctx.steps["dubbing"]["status"] == "ok"
    assert ctx.step_result("dubbing")["lines"]


def test_review_loop_reruns_with_feedback(tmp_path: Path):
    wf = Workflow(
        name="review-demo",
        steps=[
            Step(
                id="work", agent="worker", task="做 {inputs.topic}",
                gate="reviewer", review_rounds=3,
            )
        ],
    )
    calls = {"worker": 0, "reviewer": 0}

    def worker(ctx, task):
        calls["worker"] += 1
        return {"attempt": calls["worker"]}

    class Reviewer(BaseAgent):
        name = "reviewer"

        def run(self, ctx, task):
            calls["reviewer"] += 1
            if calls["reviewer"] < 3:
                return AgentResult(output={"approved": False, "feedback": "请继续修改"})
            return AgentResult(output={"approved": True, "feedback": ""})

    agents = {"worker": FunctionAgent(worker, name="worker"), "reviewer": Reviewer()}
    ctx = Runner(wf, agents, RunOptions(output_dir=tmp_path)).run({"topic": "t"})
    assert calls["reviewer"] == 3
    assert calls["worker"] == 3  # 初跑 + 2 次带反馈重跑
    assert ctx.steps["work"]["status"] == "ok"
    assert "请继续修改" in ctx.steps["work"]["feedback"]


def test_retry_on_failure(tmp_path: Path):
    wf = Workflow(
        name="retry-demo",
        steps=[Step(id="s", agent="a", retries=3)],
    )
    calls = {"n": 0}

    def flaky(ctx, task):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("boom")
        return "ok"

    agents = {"a": FunctionAgent(flaky, name="a")}
    ctx = Runner(wf, agents, RunOptions(output_dir=tmp_path)).run({})
    assert ctx.steps["s"]["result"] == "ok"
    assert calls["n"] == 3