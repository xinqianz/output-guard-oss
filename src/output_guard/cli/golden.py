"""``output-guard golden`` subcommand group.

Two commands make up the Golden MVP workflow:

- ``record`` : evaluate one structured output with the current ``Guard``
               and append the resulting verdict snapshot to a JSONL file.
- ``verify`` : re-evaluate every stored entry and report regressions,
               improvements and drifts against the recorded snapshots.

Guard resolution order (per subcommand invocation):

1. Explicit ``--guard <path>`` on the subcommand wins.
2. Global ``--config <path>`` from the top-level app.
3. Search path fallback (``output-guard.yaml`` in CWD / project root).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import typer

from output_guard import Guard, load_config
from output_guard.golden import GoldenSet
from output_guard.golden.schema import DiffEntry, VerifyReport

golden_app = typer.Typer(
    name="golden",
    help="Regression set record / verify.",
    no_args_is_help=True,
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _get_cli_context(ctx: typer.Context) -> Any:
    """Return the CliContext stashed by the root callback, or a safe default.

    Subcommands invoked via ``typer.testing.CliRunner`` on the sub-app
    directly won't have the root callback run; we return a minimal stub
    so the subcommand still works under both invocation modes.
    """
    obj = getattr(ctx, "obj", None)
    if obj is not None:
        return obj

    class _Stub:
        config_path = None
        judge_override = None

    return _Stub()


def _resolve_guard(
    subcommand_guard: Path | None,
    ctx: typer.Context,
) -> tuple[Guard, Path | None]:
    """Build a :class:`Guard` honouring the documented resolution order.

    Returns ``(guard, resolved_yaml_path_or_None)``. The path is the
    actual yaml file that was loaded (after search), or ``None`` if the
    config came purely from env / overrides — useful for downstream
    consumers (Golden record / verify) that hash the yaml file bytes.

    Raises ``typer.BadParameter`` with a clear message when no config is
    reachable at all — this is the one place where "missing config" is
    a hard error (the loader itself treats implicit search misses as a
    warning, because the library is also consumable env-only).
    """
    from output_guard.config.loader import _resolve_yaml_path

    cli_ctx = _get_cli_context(ctx)
    explicit = subcommand_guard or cli_ctx.config_path

    try:
        cfg = load_config(explicit)
    except FileNotFoundError as exc:
        raise typer.BadParameter(str(exc), param_hint="--guard/--config") from exc

    # Re-resolve the path silently so we know which file (if any) was loaded.
    # _resolve_yaml_path is the source of truth used by load_config itself,
    # so this stays consistent without re-implementing search.
    import warnings as _warnings

    with _warnings.catch_warnings():
        _warnings.simplefilter("ignore")
        resolved_path = _resolve_yaml_path(explicit, cwd=Path.cwd())

    if cli_ctx.judge_override is not None:
        _force_judge_enabled(cfg, cli_ctx.judge_override)

    if not cfg:
        raise typer.BadParameter(
            "No config found. Provide --guard <yaml> (subcommand), "
            "--config <yaml> (global), or place output-guard.yaml in "
            "CWD / project root.",
            param_hint="--guard/--config",
        )
    return Guard.from_config(cfg), resolved_path


def _force_judge_enabled(cfg: dict[str, Any], enabled: bool) -> None:
    """Mutate ``cfg`` so ``layers.judge.enabled`` == ``enabled``.

    Creates the nested mapping if missing. When ``enabled=False`` and
    the ``layers.judge`` section is absent, we still set it so the
    intent is explicit in the dict (downstream :meth:`Guard.from_config`
    will then *not* build the JudgeLayer). The empty section is only
    meaningful if the user also supplies ``model`` + ``criteria`` —
    which ``--disable-judge`` does not require, so we skip the key
    entirely when turning off and judge was never configured.
    """
    layers = cfg.setdefault("layers", {})
    if not enabled and "judge" not in layers:
        return  # nothing to disable; keep cfg clean
    judge = layers.setdefault("judge", {})
    judge["enabled"] = enabled


# ---------------------------------------------------------------------------
# record
# ---------------------------------------------------------------------------


@golden_app.command("record")
def record_cmd(
    ctx: typer.Context,
    jsonl: Path = typer.Argument(
        ...,
        help="Path to the JSONL regression set (created if missing).",
    ),
    guard: Path | None = typer.Option(
        None,
        "--guard",
        "-g",
        exists=False,
        dir_okay=False,
        readable=True,
        help="Path to output-guard.yaml. If omitted, falls back to --config / search path.",
    ),
    input_file: Path = typer.Option(
        ...,
        "--input",
        "-i",
        exists=True,
        dir_okay=False,
        readable=True,
        help="JSON file containing the structured output to record.",
    ),
) -> None:
    """Record one output's verdict into the JSONL regression set."""
    payload = json.loads(input_file.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        typer.secho(
            f"error: --input must contain a JSON object, got {type(payload).__name__}",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=2)

    guard_obj, resolved_path = _resolve_guard(guard, ctx)
    if resolved_path is None:
        raise typer.BadParameter(
            "Golden record requires a yaml file on disk for sha256 anchoring; "
            "got an env-only / empty config. Provide --guard or --config.",
            param_hint="--guard/--config",
        )
    gs = GoldenSet(jsonl)
    entry = gs.record(
        guard_obj,
        payload,
        guard_yaml_path=resolved_path,
    )

    typer.echo(
        f"recorded: id={entry.id} passed={entry.snapshot.passed} "
        f"layers={len(entry.snapshot.layers)} jsonl={jsonl}"
    )


# ---------------------------------------------------------------------------
# verify
# ---------------------------------------------------------------------------


def _render_diff(diff: DiffEntry) -> str:
    colors = {
        "regression": typer.colors.RED,
        "improvement": typer.colors.GREEN,
        "drift": typer.colors.YELLOW,
    }
    colored = typer.style(
        f"[{diff.severity}/{diff.category}]",
        fg=colors.get(diff.severity, typer.colors.WHITE),
        bold=True,
    )
    return f"{colored} id={diff.id} :: {diff.summary}"


def _print_report(report: VerifyReport) -> None:
    typer.echo(
        f"total={report.total} matched={report.matched} "
        f"regressions={len(report.regressions)} "
        f"improvements={len(report.improvements)} "
        f"drifts={len(report.drifts)}"
    )
    if report.config_drift:
        typer.secho(
            f"warning: {report.config_drift_detail}",
            fg=typer.colors.YELLOW,
            err=True,
        )
    for diff in report.regressions:
        typer.echo(_render_diff(diff))
    for diff in report.improvements:
        typer.echo(_render_diff(diff))
    for diff in report.drifts:
        typer.echo(_render_diff(diff))


@golden_app.command("verify")
def verify_cmd(
    ctx: typer.Context,
    jsonl: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Path to the JSONL regression set to verify.",
    ),
    guard: Path | None = typer.Option(
        None,
        "--guard",
        "-g",
        exists=False,
        dir_okay=False,
        readable=True,
        help="Path to output-guard.yaml. If omitted, falls back to --config / search path.",
    ),
) -> None:
    """Verify the regression set against the current guard / code.

    Exit code is non-zero iff at least one entry regressed (GO→BLOCK).
    Improvements and drifts are reported but do not change the exit code.
    """
    guard_obj, resolved_path = _resolve_guard(guard, ctx)
    if resolved_path is None:
        raise typer.BadParameter(
            "Golden verify requires a yaml file on disk for drift detection; "
            "got an env-only / empty config. Provide --guard or --config.",
            param_hint="--guard/--config",
        )
    gs = GoldenSet(jsonl)
    report = gs.verify(
        guard_obj,
        guard_yaml_path=resolved_path,
    )
    _print_report(report)
    raise typer.Exit(code=1 if report.has_regression() else 0)
