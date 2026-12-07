"""Payload construction, YAML loading, and guardrails gitlink resolution."""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from forseti_report import __version__

SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


def normalize_dates(value: Any) -> Any:
    """Recursively convert ``datetime.date`` and ``datetime.datetime`` to ISO strings.

    Args:
        value (Any): Parsed YAML scalar, mapping, or sequence.

    Returns:
        Any: Value with all date/datetime objects converted to ISO-8601 strings.
    """
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: normalize_dates(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_dates(v) for v in value]
    return value


def load_deviations(path: Path) -> tuple[list[dict[str, Any]], str]:
    """Load deviations from a YAML file and return normalized entries and SHA-256.

    A missing file is valid and returns an empty deviation list with the SHA-256
    of empty bytes, because reporting zero deviations is meaningful state.

    Args:
        path (Path): Path to ``docs/guardrail-deviations.yml``.

    Returns:
        tuple[list[dict[str, Any]], str]: Tuple of ``(deviations, sha256_hex)``.

    Raises:
        ValueError: If the YAML document is not a mapping or ``deviations`` is not a list.
    """
    if not path.exists():
        return [], EMPTY_SHA256

    raw_bytes = path.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    parsed = yaml.safe_load(raw_bytes.decode("utf-8"))
    if parsed is None:
        return [], digest
    if not isinstance(parsed, dict):
        msg = f"{path}: expected a YAML mapping"
        raise ValueError(msg)

    entries = parsed.get("deviations")
    if entries is None:
        return [], digest
    if not isinstance(entries, list):
        msg = f"{path}: expected 'deviations' to be a list"
        raise ValueError(msg)

    normalized = [normalize_dates(entry) for entry in entries]
    if any(not isinstance(item, dict) for item in normalized):
        msg = f"{path}: every deviation entry must be a mapping"
        raise ValueError(msg)
    return normalized, digest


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


def _run_git_ls_tree(repo_root: Path, guardrails_path: str) -> str:
    git_bin = shutil.which("git")
    if not git_bin:
        return ""
    proc = subprocess.run(
        [git_bin, "-C", str(repo_root), "ls-tree", "HEAD", "--", guardrails_path],
        capture_output=True,
        check=False,
        text=True,
    )
    return proc.stdout if proc.returncode == 0 else ""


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
    ls_runner = runner or _run_git_ls_tree
    return parse_git_ls_tree(ls_runner(repo_root, guardrails_path))


def build_payload(
    *,
    deviations: list[dict[str, Any]],
    deviations_sha256: str,
    guardrails_commit: str | None,
    guardrails_path: str,
    generator: str = f"forseti-report-action@{__version__}",
) -> dict[str, Any]:
    """Assemble the Forseti report v1 JSON payload.

    Args:
        deviations (list[dict[str, Any]]): Normalized list of deviation dictionaries.
        deviations_sha256 (str): Hex SHA-256 digest of the deviations YAML file.
        guardrails_commit (str | None): 40-character guardrails gitlink SHA, or ``None``.
        guardrails_path (str): Relative path to the guardrails submodule.
        generator (str): Generator name and version string.

    Returns:
        dict[str, Any]: Dictionary matching ``schema/report-v1.schema.json``.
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
