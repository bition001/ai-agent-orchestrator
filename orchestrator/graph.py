"""工作流（DAG）定义：Step 与 Workflow。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


class WorkflowError(RuntimeError):
    pass


@dataclass
class Step:
    """工作流中的一个步骤。

    - agent:       执行该步骤的 Agent 名称（必须在 Runner 的 agents 字典中）
    - task:        任务模板，支持 {inputs.xxx} / {steps.xxx.result} 占位符
    - depends_on:  依赖的步骤 id 列表（DAG 边）
    - gate:        审查 Agent 名称；为空表示不审查。审查不通过时会带着反馈重跑
    - review_rounds: 审查-重跑 的最大迭代次数
    - retries:     Agent 抛异常时的最大尝试次数
    - condition:   条件模板（如 {inputs.dubbing}），求值为假时跳过该步骤
    - parallel:    是否允许与其他就绪步骤并行执行
    """

    id: str
    agent: str
    task: str = ""
    depends_on: list[str] = field(default_factory=list)
    description: str = ""
    gate: str = ""
    review_rounds: int = 2
    retries: int = 2
    condition: Optional[str] = None
    parallel: bool = True


@dataclass
class Workflow:
    name: str
    steps: list[Step]
    description: str = ""
    version: str = "0.1.0"

    def __post_init__(self) -> None:
        ids = [s.id for s in self.steps]
        if len(ids) != len(set(ids)):
            raise WorkflowError(f"工作流 {self.name} 的步骤 id 存在重复")
        for s in self.steps:
            for dep in s.depends_on:
                if dep not in ids:
                    raise WorkflowError(f"步骤 {s.id} 依赖了不存在的步骤 {dep}")

    def get_step(self, step_id: str) -> Step:
        for s in self.steps:
            if s.id == step_id:
                return s
        raise WorkflowError(f"步骤不存在: {step_id}")

    def dependencies(self) -> dict[str, set[str]]:
        return {s.id: set(s.depends_on) for s in self.steps}

    def topological_order(self) -> list[str]:
        """Kahn 算法拓扑排序；存在环时抛 WorkflowError。"""
        deps = {sid: set(ds) for sid, ds in self.dependencies().items()}
        order: list[str] = []
        ready = sorted(sid for sid, ds in deps.items() if not ds)
        done_set: set[str] = set()
        while ready:
            sid = ready.pop(0)
            order.append(sid)
            done_set.add(sid)
            for other, ds in deps.items():
                if sid in ds:
                    ds.discard(sid)
            ready = sorted(
                sid for sid, ds in deps.items() if not ds and sid not in done_set
            )
        if len(order) != len(self.steps):
            raise WorkflowError(f"工作流 {self.name} 存在循环依赖")
        return order

    def ready_steps(self, done: set[str]) -> list[Step]:
        """返回所有依赖已满足且尚未执行的步骤（不含条件过滤，由 Runner 处理）。"""
        deps = self.dependencies()
        return [
            s
            for s in self.steps
            if s.id not in done and deps[s.id] <= done
        ]