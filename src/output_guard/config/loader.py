"""Config loader: search paths → yaml → env merge → plain ``dict``.

Responsibilities (TASK_config_loader S1 + S2 + S3):

1. **Search paths** (Q1): explicit argument → CWD/output-guard.yaml →
   walk up parent directories looking for ``output-guard.yaml`` next to
   a ``pyproject.toml`` or ``.git`` anchor. First hit wins.
2. **Yaml load** (Q7): missing / empty yaml is **not** an error — emit a
   ``UserWarning`` and continue with an empty dict so that an env-only
   configuration stays viable (common in CI).
3. **Env merge** (Q2 / Q3): overlay whitelisted ``OUTPUT_GUARD_*`` env
   vars onto the yaml dict via a **shallow** merge on the dotted yaml
   path. Unknown ``OUTPUT_GUARD_*`` variables raise a warning to catch
   typos early.
4. **Merge semantics** (Q7): top-level keys from env are overlaid on top
   of yaml. Nested keys targeted by a dotted path are set in-place
   without merging siblings; list / dict payloads defined in yaml
   (``layers.rule.schema``, ``layers.judge.criteria``) are never touched
   because no env spec points at them — a design guarantee, not a
   runtime check.

CLI / Python API concerns (search triggering, explicit ``cfg`` dicts)
live at the call-site; this module only assembles and returns the dict.
"""
from __future__ import annotations

import os
import warnings
from pathlib import Path
from typing import Any

import yaml

from output_guard.config.models import (
    ENV_OVERRIDE_REGISTRY,
    env_names,
    parse_bool,
)

# ---------------------------------------------------------------------------
# File name constants
# ---------------------------------------------------------------------------

#: Canonical project-root config filename (TASK_config_loader Q5).
DEFAULT_CONFIG_FILENAME = "output-guard.yaml"

#: Legacy name kept for awareness only — **not** auto-recognised (Q8 hard cut).
#: Exposed so error messages can mention it when users might be migrating.
LEGACY_CONFIG_FILENAME = "guard.yaml"


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def load_config(
    path: str | Path | None = None,
    *,
    cwd: Path | None = None,
) -> dict[str, Any]:
    """Load a merged config dict from yaml + env.

    :param path:
        Explicit yaml path. If given, search is skipped entirely.
    :param cwd:
        Override the "current working directory" used as the search
        starting point. Primarily a test hook; leave ``None`` in app code.
    :returns:
        A plain ``dict`` ready to be fed to :meth:`Guard.from_config`.
        Empty dict is a valid result (env-only config, or nothing set).

    :raises FileNotFoundError:
        Only when ``path`` is explicitly given and points nowhere. Implicit
        search silently returns an empty dict (with a warning).
    """
    yaml_path = _resolve_yaml_path(path, cwd=cwd or Path.cwd())
    yaml_cfg = _load_yaml(yaml_path) if yaml_path is not None else {}

    env_overrides = _load_env_overrides()
    merged = _shallow_merge(yaml_cfg, env_overrides)
    return merged


# ---------------------------------------------------------------------------
# Search path resolution
# ---------------------------------------------------------------------------


def _resolve_yaml_path(
    explicit: str | Path | None,
    *,
    cwd: Path,
) -> Path | None:
    """Return the yaml file to load, or ``None`` if search came up empty.

    Search order (Q1):

    1. explicit path (error if missing)
    2. ``<cwd>/output-guard.yaml``
    3. nearest project root (``pyproject.toml`` / ``.git`` anchor, walking
       up from ``cwd``) with an ``output-guard.yaml`` sibling

    Missing explicit path raises ``FileNotFoundError`` eagerly; missing
    implicit search emits a ``UserWarning`` and returns ``None``.
    """
    if explicit is not None:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise FileNotFoundError(
                f"Explicit config path does not exist: {p}"
            )
        return p

    # 2. CWD
    cwd_candidate = cwd / DEFAULT_CONFIG_FILENAME
    if cwd_candidate.is_file():
        return cwd_candidate

    # 3. Project root via pyproject.toml / .git anchor
    root = _find_project_root(cwd)
    if root is not None and root != cwd:
        root_candidate = root / DEFAULT_CONFIG_FILENAME
        if root_candidate.is_file():
            return root_candidate

    warnings.warn(
        f"No {DEFAULT_CONFIG_FILENAME} found in {cwd} or project root; "
        "continuing with env-only / empty config. "
        f"(Previously named {LEGACY_CONFIG_FILENAME} — rename if migrating.)",
        UserWarning,
        stacklevel=3,
    )
    return None


def _find_project_root(start: Path) -> Path | None:
    """Walk up from ``start`` looking for ``pyproject.toml`` or ``.git``.

    Returns the first directory containing either marker, or ``None`` if
    we hit the filesystem root without finding one. ``pyproject.toml``
    is checked first on purpose — it is a stronger signal of a Python
    project than a stray ``.git`` (which might belong to a parent repo
    enclosing unrelated code).
    """
    current = start.resolve()
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").is_file():
            return candidate
        if (candidate / ".git").exists():
            return candidate
    return None


# ---------------------------------------------------------------------------
# YAML load
# ---------------------------------------------------------------------------


def _load_yaml(path: Path) -> dict[str, Any]:
    """Load a yaml file, tolerating empty files as an empty dict.

    Non-dict top-level content (a bare list, scalar, etc.) is rejected
    with a clear error — guard configs are always mappings, and silently
    coercing would hide malformed files.
    """
    raw = path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw) if raw.strip() else None
    if parsed is None:
        return {}
    if not isinstance(parsed, dict):
        raise TypeError(
            f"Top-level of {path} must be a YAML mapping, got {type(parsed).__name__}"
        )
    return parsed


# ---------------------------------------------------------------------------
# Env override load
# ---------------------------------------------------------------------------


def _load_env_overrides() -> dict[str, Any]:
    """Build a nested dict from whitelisted ``OUTPUT_GUARD_*`` env vars.

    Only variables present in the registry are consulted; all others
    starting with ``OUTPUT_GUARD_`` trigger a warning (catches typos).
    Values are cast per the registry's ``cast`` field.
    """
    recognised = env_names()
    overrides: dict[str, Any] = {}

    # Pass 1 — whitelist lookups.
    for spec in ENV_OVERRIDE_REGISTRY:
        raw = os.environ.get(spec.env_name)
        if raw is None:
            continue
        if spec.cast == "bool":
            value: Any = parse_bool(raw, env_name=spec.env_name)
        else:
            value = raw
        _set_dotted(overrides, spec.yaml_path, value)

    # Pass 2 — warn about unrecognised OUTPUT_GUARD_* vars.
    for key in os.environ:
        if key.startswith("OUTPUT_GUARD_") and key not in recognised:
            warnings.warn(
                f"Unrecognised environment variable {key} — "
                "output-guard will ignore it. "
                f"Known names: {sorted(recognised)}",
                UserWarning,
                stacklevel=3,
            )

    return overrides


# ---------------------------------------------------------------------------
# Shallow dotted-path merge
# ---------------------------------------------------------------------------


def _set_dotted(target: dict[str, Any], dotted: str, value: Any) -> None:
    """Assign ``value`` into ``target`` at the nested key path ``dotted``.

    Intermediate dicts are created as needed; if a non-dict sits on the
    path it is replaced (env overrides are authoritative). No list-index
    syntax is supported — by design, env cannot touch list-shaped yaml
    like ``layers.judge.criteria[0]``.
    """
    parts = dotted.split(".")
    cursor = target
    for part in parts[:-1]:
        existing = cursor.get(part)
        if not isinstance(existing, dict):
            cursor[part] = {}
        cursor = cursor[part]
    cursor[parts[-1]] = value


def _shallow_merge(
    base: dict[str, Any],
    overlay: dict[str, Any],
) -> dict[str, Any]:
    """Overlay ``overlay`` onto ``base`` merging **one level deep**.

    Top-level keys present in both: if both values are dicts, perform a
    one-level dict update (so ``layers.judge.enabled`` from env can land
    next to ``layers.judge.model`` from yaml without clobbering the whole
    ``layers`` sub-tree). Otherwise the overlay value wins wholesale.

    This is deliberately *not* recursive: deeper nested dicts (list
    items, individual criterion configs, etc.) are atomic from the
    merger's point of view — preserving the Q2 / Q7 contract that env
    only touches flat runtime switches.
    """
    merged: dict[str, Any] = {**base}
    for key, overlay_value in overlay.items():
        base_value = merged.get(key)
        if isinstance(base_value, dict) and isinstance(overlay_value, dict):
            combined = {**base_value}
            for sub_key, sub_val in overlay_value.items():
                if (
                    isinstance(combined.get(sub_key), dict)
                    and isinstance(sub_val, dict)
                ):
                    # One more level — enough to reach e.g. layers.judge.enabled
                    # without touching layers.judge.criteria.
                    combined[sub_key] = {**combined[sub_key], **sub_val}
                else:
                    combined[sub_key] = sub_val
            merged[key] = combined
        else:
            merged[key] = overlay_value
    return merged
