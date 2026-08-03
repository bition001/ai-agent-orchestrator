from pathlib import Path

import pytest

from orchestrator.context import WorkflowContext
from orchestrator.graph import Step, Workflow, WorkflowError


def _diamond() -> Workflow:
    return Workflow(
        name="diamond",
        steps=[
            Step(id="a", agent="x"),
            Step(id="b", agent="x", depends_on=["a"]),
            Step(id="c", agent="x", depends_on=["a"]),
            Step(id="d", agent="x", depends_on=["b", "c"]),
        ],
    )


def test_topological_order_respects_dependencies():
    order = _diamond().topological_order()
    assert order.index("a") < order.index("b")
    assert order.index("a") < order.index("c")
    assert order.index("b") < order.index("d")
    assert order.index("c") < order.index("d")


def test_cycle_detection():
    wf = Workflow(
        name="cycle",
        steps=[
            Step(id="a", agent="x", depends_on=["b"]),
            Step(id="b", agent="x", depends_on=["a"]),
        ],
    )
    with pytest.raises(WorkflowError):
        wf.topological_order()


def test_duplicate_step_ids():
    with pytest.raises(WorkflowError):
        Workflow(name="dup", steps=[Step(id="a", agent="x"), Step(id="a", agent="y")])


def test_unknown_dependency():
    with pytest.raises(WorkflowError):
        Workflow(name="bad", steps=[Step(id="a", agent="x", depends_on=["nope"])])


def test_ready_steps():
    wf = _diamond()
    assert {s.id for s in wf.ready_steps(set())} == {"a"}
    assert {s.id for s in wf.ready_steps({"a"})} == {"b", "c"}
    assert {s.id for s in wf.ready_steps({"a", "b", "c"})} == {"d"}


def test_render_placeholders(tmp_path: Path):
    ctx = WorkflowContext(
        run_id="r1",
        workflow_name="w",
        output_dir=tmp_path,
        inputs={"topic": "校园"},
        steps={"plan": {"result": {"title": "T", "n": 3}}},
    )
    assert ctx.render("主题：{inputs.topic}") == "主题：校园"
    assert ctx.render("标题：{steps.plan.result.title}") == "标题：T"
    assert ctx.render("缺失：{inputs.nope}") == "缺失："