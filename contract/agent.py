"""A small agent loop: the model picks a tool, we run it, until it answers.

It works with any `Model` (including `FakeModel` in tests) because it asks for
each step as structured output instead of relying on a provider's tool-call API:

    {"thought": "...", "tool": "<tool name or final_answer>", "args": {...}}

The loop stops on the first of: a valid final answer, the step cap, the budget.
You may write your own loop instead; keep it inside a block and use ctx.model.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, Field, ValidationError

from contract.model import BudgetExceeded, Message, Model, ModelError

T = TypeVar("T", bound=BaseModel)

FINAL_ANSWER = "final_answer"


@dataclass
class Tool:
    """A python function the agent may call. `fn` gets a validated `args_model`."""

    name: str
    description: str
    args_model: type[BaseModel]
    fn: Callable[[Any], object]

    def describe(self) -> str:
        schema = json.dumps(self.args_model.model_json_schema().get("properties", {}))
        return f"- {self.name}: {self.description}\n  args: {schema}"


class AgentStep(BaseModel):
    step: int
    thought: str
    tool: str
    args: dict[str, Any]
    observation: str


class _Action(BaseModel):
    thought: str = ""
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)


@dataclass
class AgentRun(Generic[T]):
    """What the loop returns: the answer (or None), how it stopped, the transcript."""

    answer: T | None
    stop_reason: Literal["answer", "step_cap", "budget", "model_error"]
    transcript: list[AgentStep] = field(default_factory=list)
    error: str = ""


def _as_text(value: object, limit: int) -> str:
    if isinstance(value, BaseModel):
        text = value.model_dump_json()
    elif isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, default=str)
    return text if len(text) <= limit else text[:limit] + " ...(truncated)"


class Agent(Generic[T]):
    """Create once, call `run()` many times."""

    def __init__(
        self,
        model: Model,
        *,
        system: str,
        tools: Sequence[Tool],
        answer_model: type[T],
        max_steps: int = 8,
        max_tokens: int = 4000,
        observation_chars: int = 3000,
    ) -> None:
        names = [t.name for t in tools]
        if FINAL_ANSWER in names or len(set(names)) != len(names):
            raise ValueError("tool names must be unique and not 'final_answer'")
        self.model = model
        self.tools = {t.name: t for t in tools}
        self.answer_model = answer_model
        self.max_steps = max_steps
        self.max_tokens = max_tokens
        self.observation_chars = observation_chars
        answer_schema = json.dumps(answer_model.model_json_schema())
        self.system = (
            f"{system}\n\n"
            "You work in steps. In each step call exactly one tool.\n"
            "Tools:\n"
            + "\n".join(t.describe() for t in tools)
            + f"\n- {FINAL_ANSWER}: give your answer and stop.\n"
            f"  args must validate against: {answer_schema}\n\n"
            'Reply each step as {"thought": "...", "tool": "<name>", "args": {...}}.'
        )

    def run(self, task: str) -> AgentRun[T]:
        messages: list[Message] = [Message(role="user", content=task)]
        transcript: list[AgentStep] = []
        for step in range(1, self.max_steps + 1):
            try:
                response = self.model.complete(
                    [Message(role="system", content=self.system), *messages],
                    schema=_Action,
                    max_tokens=self.max_tokens,
                    purpose=f"agent step {step}",
                )
            except BudgetExceeded as exc:
                return AgentRun(None, "budget", transcript, str(exc))
            except ModelError as exc:
                return AgentRun(None, "model_error", transcript, str(exc))

            action = response.parsed
            messages.append(Message(role="assistant", content=response.text))
            if action.tool == FINAL_ANSWER:
                try:
                    answer = self.answer_model.model_validate(action.args)
                except ValidationError as exc:
                    observation = f"final_answer args did not validate: {exc}"
                else:
                    transcript.append(
                        AgentStep(
                            step=step,
                            thought=action.thought,
                            tool=FINAL_ANSWER,
                            args=action.args,
                            observation="",
                        )
                    )
                    return AgentRun(answer, "answer", transcript)
            else:
                observation = self._run_tool(action)

            transcript.append(
                AgentStep(
                    step=step,
                    thought=action.thought,
                    tool=action.tool,
                    args=action.args,
                    observation=observation,
                )
            )
            messages.append(
                Message(role="user", content=f"Result of {action.tool}:\n{observation}")
            )
        return AgentRun(None, "step_cap", transcript)

    def _run_tool(self, action: _Action) -> str:
        tool = self.tools.get(action.tool)
        if tool is None:
            return f"unknown tool {action.tool!r}; choose one of {sorted(self.tools)}"
        try:
            args = tool.args_model.model_validate(action.args)
        except ValidationError as exc:
            return f"args did not validate: {exc}"
        try:
            return _as_text(tool.fn(args), self.observation_chars)
        except Exception as exc:  # a tool error is shown to the model, not raised
            return f"tool error: {type(exc).__name__}: {exc}"
