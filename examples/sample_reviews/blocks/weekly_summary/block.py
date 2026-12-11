"""weekly_summary: write the weekly report as markdown to the outbox.

In a dry run the file is not written; the planned write is recorded and the
markdown is returned in the output (the runner prints it).
"""

from __future__ import annotations

from pydantic import BaseModel

from contract.block import Block, BlockContext, BlockResult
from contract.scoring import Evidence


class FindingIn(BaseModel):
    product_id: str
    product_name: str
    supplier_id: str
    verdict: str
    reason: str
    evidence: list[Evidence]
    shared_supplier_with: list[str]


class WeeklySummaryInput(BaseModel):
    findings: list[FindingIn]
    theme_counts: dict[str, int]


class WeeklySummaryOutput(BaseModel):
    summary: str
    path: str | None
    written: bool


class WeeklySummarySettings(BaseModel):
    title: str = "Weekly product problem report"
    filename: str = "weekly_summary.md"


def render(inputs: WeeklySummaryInput, title: str) -> str:
    confirmed = [f for f in inputs.findings if f.verdict == "confirmed"]
    dropped = [f for f in inputs.findings if f.verdict != "confirmed"]
    lines = [f"# {title}", ""]
    if not confirmed:
        lines.append("No product problems confirmed this week.")
    for f in confirmed:
        lines.append(f"## {f.product_name} ({f.product_id}), supplier {f.supplier_id}")
        lines.append(f"- Why: {f.reason}")
        if f.shared_supplier_with:
            others = ", ".join(f.shared_supplier_with)
            lines.append(f"- Same supplier as confirmed product(s): {others}")
        lines.extend(f'- "{e.quote}" ({e.id})' for e in f.evidence if e.quote)
        lines.append("")
    if dropped:
        lines.append("## Checked and dropped")
        lines.extend(
            f"- {f.product_name} ({f.product_id}): {f.reason}" for f in dropped
        )
        lines.append("")
    total = sum(inputs.theme_counts.values())
    counts = ", ".join(f"{k} {v}" for k, v in inputs.theme_counts.items())
    lines.append(f"Reviews this period: {total} ({counts}).")
    return "\n".join(lines) + "\n"


class WeeklySummary(Block[WeeklySummaryInput, WeeklySummaryOutput]):
    name = "weekly_summary"
    input_model = WeeklySummaryInput
    output_model = WeeklySummaryOutput
    settings_model = WeeklySummarySettings

    def run(
        self, inputs: WeeklySummaryInput, ctx: BlockContext
    ) -> BlockResult[WeeklySummaryOutput]:
        settings = WeeklySummarySettings.model_validate(ctx.settings)
        markdown = render(inputs, settings.title)
        path = None
        if ctx.outbox is None:
            ctx.note("no outbox configured: the summary is only returned")
        else:
            path = ctx.outbox.write(settings.filename, markdown)
            if path is None:
                ctx.note(f"dry run: would write outbox/{settings.filename}")
        return ctx.result(
            WeeklySummaryOutput(
                summary=markdown,
                path=str(path) if path else None,
                written=path is not None,
            )
        )
