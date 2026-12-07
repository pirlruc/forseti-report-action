"""Payload construction, YAML loading, and guardrails gitlink resolution."""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from collections.abc import Callable
from pathlib import Path

import yaml

from forseti_report import __version__

SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


def normalize_dates(value: object) -> object:
    """Recursively convert ``datetime.date`` and ``datetime.datetime`` to ISO strings.

    Args:
        value (object): Parsed YAML scalar, mapping, or sequence.

    Returns:
        object: Value with all date/datetime objects converted to ISO-8601 strings.
    """
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): normalize_dates(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_dates(v) for v in value]
    return value


def _extract_deviation_entries(parsed: object, path: Path) -> list[dict[str, object]]:
    if parsed is None:
        return []
    if not isinstance(parsed, dict):
        msg = f"{path}: expected a YAML mapping"
        raise ValueError(msg)

    entries = parsed.get("deviations")
    if entries is None:
        return []
    if not isinstance(entries, list):
        msg = f"{path}: expected 'deviations' to be a list"
        raise ValueError(msg)

    normalized: list[dict[str, object]] = []
    for entry in entries:
        item = normalize_dates(entry)
        if not isinstance(item, dict):
            msg = f"{path}: every deviation entry must be a mapping"
            raise ValueError(msg)
        normalized.append({str(k): v for k, v in item.items()})
    return normalized


def load_deviations(path: Path) -> tuple[list[dict[str, object]], str]:
    """Load deviations from a YAML file and return normalized entries and SHA-256.

    A missing file is valid and returns an empty deviation list with the SHA-256
    of empty bytes, because reporting zero deviations is meaningful state.

    Args:
        path (Path): Path to ``docs/guardrail-deviations.yml``.

    Returns:
        tuple[list[dict[str, object]], str]: Tuple of ``(deviations, sha256_hex)``.
    """
    if not path.exists():
        return [], EMPTY_SHA256

    raw_bytes = path.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    parsed: object = yaml.safe_load(raw_bytes.decode("utf-8"))
    return _extract_deviation_entries(parsed, path), digest


def parse_git_ls_tree(output: str) -> str | None:
    """Extract a 40-character gitlink commit SHA from ``git ls-tree`` output.

    Args:
        output (str): Raw stdout from ``git ls-tree HEAD -- <path>``.

    Returns:
        str | None: Lowercase 40-character commit SHA if a gitlink entry was found, else ``None``.
    """
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "commit" and SHA40_RE.match(parts[2]):
            return parts[2]
    return None


def _read_submodule_head(repo_root: Path, guardrails_path: str) -> str | None:
    head_path = repo_root / ".git" / "modules" / guardrails_path / "HEAD"
    if not head_path.is_file():
        return None
    sha = head_path.read_text(encoding="utf-8").strip().lower()
    return sha if SHA40_RE.match(sha) else None


def resolve_gitlink(
    repo_root: Path,
    guardrails_path: str,
    *,
    preset_commit: str = "",
    runner: Callable[[Path, str], str] | None = None,
) -> str | None:
    """Resolve the guardrails submodule commit SHA without checking out the submodule.

    Args:
        repo_root (Path): Repository working tree root.
        guardrails_path (str): Relative path to the guardrails gitlink (e.g. ``docs/guardrails``).
        preset_commit (str): Optional pre-resolved commit SHA (e.g. from ``action.yml``).
        runner (Callable[[Path, str], str] | None): Optional injectable function
            returning ``git ls-tree`` stdout.

    Returns:
        str | None: 40-character commit SHA, or ``None`` if no gitlink exists.
    """
    candidate = preset_commit.strip().lower()
    if SHA40_RE.match(candidate):
        return candidate
    if runner is not None:
        return parse_git_ls_tree(runner(repo_root, guardrails_path))
    return _read_submodule_head(repo_root, guardrails_path)


def build_payload(
    *,
    deviations: list[dict[str, object]],
    deviations_sha256: str,
    guardrails_commit: str | None,
    guardrails_path: str,
    generator: str = f"forseti-report-action@{__version__}",
) -> dict[str, object]:
    """Assemble the Forseti report v1 JSON payload.

    Args:
        deviations (list[dict[str, object]]): Normalized list of deviation dictionaries.
        deviations_sha256 (str): Hex SHA-256 digest of the deviations YAML file.
        guardrails_commit (str | None): 40-character guardrails gitlink SHA, or ``None``.
        guardrails_path (str): Relative path to the guardrails submodule.
        generator (str): Generator name and version string.

    Returns:
        dict[str, object]: Dictionary matching ``schema/report-v1.schema.json``.
    """
    return {
        "schema_version": 1,
        "generator": generator,
        "guardrails": {
            "commit": guardrails_commit,
            "path": guardrails_path,
        },
        "deviations": deviations,
        "deviations_file_sha256": deviations_sha256,
    }
