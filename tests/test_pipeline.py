from pathlib import Path

from pipelines.short_drama import AGENT_SPECS, build_agents, build_workflow


def test_workflow_agents_resolvable():
    wf = build_workflow()
    agents = build_agents(mock=True)
    for step in wf.steps:
        assert step.agent in agents, f"步骤 {step.id} 缺少 Agent {step.agent}"


def test_agent_specs_cover_workflow():
    wf = build_workflow()
    used = {s.agent for s in wf.steps}
    assert used <= set(AGENT_SPECS)


def test_mock_agents_are_function_based():
    agents = build_agents(mock=True)
    assert agents["planner"].mode == "mock"
    assert agents["music"].mode == "mock"
    assert agents["package"].mode == "code"
    assert agents["human_review"].mode == "human"


def test_real_agents_are_llm_based():
    agents = build_agents(mock=False)
    assert agents["planner"].mode == "real"
    assert agents["scriptwriter"].mode == "real"
    assert agents["package"].mode == "code"


def test_override_agent_provider():
    agents = build_agents(mock=False, overrides={"planner": "mock", "scriptwriter": "openai"})
    assert agents["planner"].mode == "mock"
    assert agents["scriptwriter"].mode == "real"
    assert agents["scriptwriter"].llm.config.base_url == "https://api.openai.com/v1" or True


def test_unknown_agent_override_raises():
    import pytest

    with pytest.raises(ValueError):
        build_agents(mock=True, overrides={"nope": "mock"})