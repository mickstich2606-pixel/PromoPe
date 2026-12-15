"""The contract agent, plus a note of how many steps are left.

The starter loop stops at the step cap and returns nothing, so every call it made
is wasted. This subclass says how many steps remain, and on the last one asks for
the answer. The contract class itself is unchanged.
"""

from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel, ValidationError

from contract.agent import FINAL_ANSWER, Agent, AgentRun, AgentStep, _Action
from contract.model import BudgetExceeded, Message, ModelError

T = TypeVar("T", bound=BaseModel)

_LAST_STEP = "\n\nThis is your last step: call final_answer now with what you know."


class NotingAgent(Agent[T]):
    """`contract.agent.Agent`, and each tool result says how many steps remain."""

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
            left = self.max_steps - step
            if left == 1:
                budget_note = _LAST_STEP
            elif left > 1:
                budget_note = f"\n\n{left} steps left, including final_answer."
            else:
                budget_note = ""
            messages.append(
                Message(
                    role="user",
                    content=f"Result of {action.tool}:\n{observation}{budget_note}",
                )
            )
        return AgentRun(None, "step_cap", transcript)
