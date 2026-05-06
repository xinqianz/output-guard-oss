"""typer CLI entry point for output-guard.

Subcommand groups (see also ``[project.scripts] output-guard``):

    output-guard golden record <jsonl> [--guard <yaml>] --input <json>
    output-guard golden verify <jsonl> [--guard <yaml>]

Global options (apply to every subcommand):

    --config <yaml>     explicit config path (wins over search paths)
    --disable-judge     force layers.judge.enabled=false
    --enable-judge      force layers.judge.enabled=true (override env/yaml)

Future groups (not wired in MVP):

    output-guard rule validate <yaml> --input <json>
    output-guard judge check    <yaml> --input <json>
"""
from __future__ import annotations

from pathlib import Path

import typer

from output_guard.cli.golden import golden_app

app = typer.Typer(
    name="output-guard",
    help="Production governance gate for LLM / agent structured outputs.",
    no_args_is_help=True,
)

app.add_typer(
    golden_app,
    name="golden",
    help="Regression set: record verdicts and verify them across guard changes.",
)

# TODO(post-MVP): app.add_typer(rule_app,  name="rule")
# TODO(post-MVP): app.add_typer(judge_app, name="judge")


# ---------------------------------------------------------------------------
# Global options — threaded to subcommands via ctx.obj
# ---------------------------------------------------------------------------


class CliContext:
    """Container for global options resolved by the top-level callback.

    Stored on ``typer.Context.obj`` so subcommands can read the merged
    intent without re-parsing. Keeping it a plain class (rather than
    a pydantic model) avoids pulling validation into the CLI shell.
    """

    __slots__ = ("config_path", "judge_override")

    def __init__(
        self,
        config_path: Path | None,
        judge_override: bool | None,
    ) -> None:
        self.config_path = config_path
        #: ``True`` → force enabled, ``False`` → force disabled, ``None`` → no CLI intent.
        self.judge_override = judge_override


@app.callback()
def _root(
    ctx: typer.Context,
    config: Path | None = typer.Option(
        None,
        "--config",
        "-c",
        exists=False,  # loader emits its own diagnostic on miss
        dir_okay=False,
        readable=True,
        help=(
            "Explicit path to output-guard.yaml. "
            "If omitted, search CWD then project root."
        ),
    ),
    disable_judge: bool = typer.Option(
        False,
        "--disable-judge",
        help="Force layers.judge.enabled=false (wins over env and yaml).",
    ),
    enable_judge: bool = typer.Option(
        False,
        "--enable-judge",
        help="Force layers.judge.enabled=true (wins over env and yaml).",
    ),
) -> None:
    """Resolve global options and stash them on the typer context."""
    if disable_judge and enable_judge:
        raise typer.BadParameter(
            "--disable-judge and --enable-judge are mutually exclusive."
        )
    judge_override: bool | None = None
    if disable_judge:
        judge_override = False
    elif enable_judge:
        judge_override = True

    ctx.obj = CliContext(config_path=config, judge_override=judge_override)


if __name__ == "__main__":  # pragma: no cover - manual entry
    app()
