"""
Cortex Goal Planner
---
Breaks complex user goals into ordered sub-tasks, persists them across sessions,
and tracks execution progress for long-horizon autonomous tasks.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cortex.agent.runtime import AgentRuntime


@dataclass
class SubTask:
    id: str
    title: str
    status: str = "pending"       # pending | running | done | failed
    tool_hint: str = ""           # suggested tool (optional)
    result: str = ""              # output/result when done
    created_at: float = field(default_factory=time.time)
    completed_at: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Goal:
    id: str
    title: str
    description: str
    tasks: list[SubTask] = field(default_factory=list)
    status: str = "active"        # active | done | abandoned
    created_at: float = field(default_factory=time.time)
    conversation_id: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "status": self.status,
            "created_at": self.created_at,
            "conversation_id": self.conversation_id,
            "tasks": [t.to_dict() for t in self.tasks],
        }

    @staticmethod
    def from_dict(d: dict) -> "Goal":
        tasks = [SubTask(**t) for t in d.get("tasks", [])]
        return Goal(
            id=d["id"],
            title=d["title"],
            description=d["description"],
            tasks=tasks,
            status=d.get("status", "active"),
            created_at=d.get("created_at", time.time()),
            conversation_id=d.get("conversation_id", ""),
        )

    @property
    def next_task(self) -> SubTask | None:
        for t in self.tasks:
            if t.status == "pending":
                return t
        return None

    @property
    def progress(self) -> str:
        total = len(self.tasks)
        if total == 0:
            return "0/0"
        done = sum(1 for t in self.tasks if t.status == "done")
        return f"{done}/{total}"

    @property
    def is_complete(self) -> bool:
        return all(t.status in ("done", "failed") for t in self.tasks)


class GoalPlanner:
    """
    Persistent goal tracker. Stores goals as JSON in the user's cortex data dir.
    """

    def __init__(self, data_dir: str = "~/.cortex"):
        self._path = Path(data_dir).expanduser() / "goals.json"
        self._goals: dict[str, Goal] = {}
        self._loaded = False

    # ─── Persistence ────────────────────────────────────────────────────────────

    def _load(self):
        if self._loaded:
            return
        self._loaded = True
        if self._path.exists():
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                self._goals = {gid: Goal.from_dict(g) for gid, g in raw.items()}
            except Exception:
                self._goals = {}

    def _save(self):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps({gid: g.to_dict() for gid, g in self._goals.items()}, indent=2),
            encoding="utf-8",
        )

    # ─── CRUD ───────────────────────────────────────────────────────────────────

    def create_goal(self, title: str, description: str,
                    task_titles: list[str], conversation_id: str = "") -> Goal:
        """Create a new goal with a list of sub-tasks."""
        self._load()
        goal = Goal(
            id=str(uuid.uuid4())[:8],
            title=title,
            description=description,
            conversation_id=conversation_id,
            tasks=[
                SubTask(id=str(uuid.uuid4())[:6], title=t)
                for t in task_titles
            ],
        )
        self._goals[goal.id] = goal
        self._save()
        return goal

    def get_goal(self, goal_id: str) -> Goal | None:
        self._load()
        return self._goals.get(goal_id)

    def list_goals(self, status: str | None = None) -> list[Goal]:
        self._load()
        goals = list(self._goals.values())
        if status:
            goals = [g for g in goals if g.status == status]
        return sorted(goals, key=lambda g: g.created_at, reverse=True)

    def mark_task_done(self, goal_id: str, task_id: str, result: str = "") -> bool:
        self._load()
        goal = self._goals.get(goal_id)
        if not goal:
            return False
        for task in goal.tasks:
            if task.id == task_id:
                task.status = "done"
                task.result = result
                task.completed_at = time.time()
                break
        if goal.is_complete:
            goal.status = "done"
        self._save()
        return True

    def mark_task_failed(self, goal_id: str, task_id: str, error: str = "") -> bool:
        self._load()
        goal = self._goals.get(goal_id)
        if not goal:
            return False
        for task in goal.tasks:
            if task.id == task_id:
                task.status = "failed"
                task.result = error
                break
        self._save()
        return True

    def abandon_goal(self, goal_id: str) -> bool:
        self._load()
        if goal_id in self._goals:
            self._goals[goal_id].status = "abandoned"
            self._save()
            return True
        return False

    def summary_text(self, goal: Goal) -> str:
        """Render a goal as a text block for injecting into the agent system prompt."""
        lines = [f"## Active Goal: {goal.title}", f"Description: {goal.description}", ""]
        for i, task in enumerate(goal.tasks, 1):
            icon = {"done": "✓", "failed": "✗", "running": "▶", "pending": "○"}.get(task.status, "?")
            lines.append(f"  {icon} Step {i}: {task.title}  [{task.status}]")
            if task.result:
                lines.append(f"     Result: {task.result[:120]}")
        lines.append(f"\nProgress: {goal.progress}")
        nxt = goal.next_task
        if nxt:
            lines.append(f"Next step: {nxt.title} (id={nxt.id})")
        return "\n".join(lines)


# ─── Standalone tool functions (for agent tool registration) ─────────────────

_planner: GoalPlanner | None = None


def _get_planner() -> GoalPlanner:
    global _planner
    if _planner is None:
        _planner = GoalPlanner()
    return _planner


async def plan_goal(title: str, steps: list) -> str:
    """
    Create a named goal with an ordered list of steps.

    Args:
        title: Short title for the goal
        steps: List of step descriptions (strings) in order
    """
    gp = _get_planner()
    goal = gp.create_goal(title=title, description=title, task_titles=steps)
    return (
        f"[Goal created: {goal.id}]\n"
        f"Title: {goal.title}\n"
        f"Steps ({len(goal.tasks)}):\n" +
        "\n".join(f"  {i+1}. {t.title} (id={t.id})" for i, t in enumerate(goal.tasks))
    )


async def complete_step(goal_id: str, step_id: str, result: str = "") -> str:
    """
    Mark a goal step as complete.

    Args:
        goal_id: The goal ID returned by plan_goal
        step_id: The step/task ID to mark done
        result: Optional summary of what was accomplished
    """
    gp = _get_planner()
    ok = gp.mark_task_done(goal_id, step_id, result)
    if not ok:
        return f"[ERROR] Goal {goal_id} or step {step_id} not found."
    goal = gp.get_goal(goal_id)
    if goal and goal.is_complete:
        return f"[Goal {goal_id} COMPLETE] All {len(goal.tasks)} steps done! 🎉"
    nxt = goal.next_task if goal else None
    return f"[Step done] Next: {nxt.title} (id={nxt.id})" if nxt else "[All steps done]"


async def list_goals_tool() -> str:
    """List all active goals and their progress."""
    gp = _get_planner()
    goals = gp.list_goals(status="active")
    if not goals:
        return "No active goals."
    lines = []
    for g in goals:
        lines.append(f"  [{g.id}] {g.title}  {g.progress}")
        nxt = g.next_task
        if nxt:
            lines.append(f"    Next: {nxt.title}")
    return "Active Goals:\n" + "\n".join(lines)


def get_planner_tools() -> list:
    """Return planner tools for agent registration."""
    from cortex.agent.tools import Tool

    return [
        Tool(
            name="plan_goal",
            description=(
                "Create a named multi-step goal with an ordered list of steps. "
                "Call this at the START of any complex task to break it into steps, "
                "then execute each step in order using other tools."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short name for this goal"},
                    "steps": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Ordered list of step descriptions",
                    },
                },
                "required": ["title", "steps"],
            },
            func=plan_goal,
        ),
        Tool(
            name="complete_step",
            description="Mark a goal step as complete and get the next step to work on.",
            parameters={
                "type": "object",
                "properties": {
                    "goal_id": {"type": "string", "description": "Goal ID from plan_goal"},
                    "step_id": {"type": "string", "description": "Step ID to mark done"},
                    "result": {"type": "string", "description": "Summary of what was done"},
                },
                "required": ["goal_id", "step_id"],
            },
            func=complete_step,
        ),
        Tool(
            name="list_goals",
            description="List all active goals and their current progress.",
            parameters={"type": "object", "properties": {}, "required": []},
            func=list_goals_tool,
        ),
    ]
