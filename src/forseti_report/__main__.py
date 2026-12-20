"""CLI entry point for ``python -m forseti_report``."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import httpx

from forseti_report.client import (
    OidcRequest,
    PostOptions,
    ReportError,
    escape_annotation,
    fetch_oidc_token,
    post_report,
)
from forseti_report.payload import build_payload, load_deviations, resolve_gitlink
from forseti_report.summary import (
    format_failure_summary,
    format_success_summary,
    write_step_summary,
)


@dataclass(frozen=True)
class RepoTarget:
    """Repository paths resolved for the report.

    Attributes:
        repo_root (Path): Repository working directory root.
        deviations_file (Path): Path to ``docs/guardrail-deviations.yml``.
        guardrails_path (str): Relative path to the guardrails gitlink.
        guardrails_commit (str): Optional pre-resolved 40-char gitlink commit SHA.
    """

    repo_root: Path
    deviations_file: Path
    guardrails_path: str
    guardrails_commit: str


@dataclass(frozen=True)
class ActionConfig:
    """Runtime configuration parsed from environment variables.

    Attributes:
        url (str): Forseti ingest URL.
        oidc (OidcRequest): OIDC token request settings.
        target (RepoTarget): Repository file and gitlink settings.
        fail_on_error (bool): Whether failures return exit code 1.
        timeout_seconds (float): HTTP timeout in seconds.
        summary_path (Path | None): Optional ``GITHUB_STEP_SUMMARY`` file path.
    """

    url: str
    oidc: OidcRequest
    target: RepoTarget
    fail_on_error: bool
    timeout_seconds: float
    summary_path: Path | None


@dataclass(frozen=True)
class RuntimeDeps:
    """Injectable external dependencies for offline testing (PY-TEST-007).

    Attributes:
        client (httpx.Client | None): Optional preconfigured HTTP client.
        stdout (Callable[[str], None]): Line writer for workflow commands and logs.
        git_runner (Callable[[Path, str], str] | None): Optional ``git ls-tree`` runner.
        sleeper (Callable[[float], None]): Sleep callable for exponential backoff.
    """

    client: httpx.Client | None = None
    stdout: Callable[[str], None] = print
    git_runner: Callable[[Path, str], str] | None = None
    sleeper: Callable[[float], None] = time.sleep


def config_from_env(env: Mapping[str, str], repo_root: Path | None = None) -> ActionConfig:
    """Parse :class:`ActionConfig` from environment variables.

    Args:
        env (Mapping[str, str]): Mapping of environment variables.
        repo_root (Path | None): Optional repository root (defaults to current working directory).

    Returns:
        ActionConfig: Populated configuration instance.

    Raises:
        ReportError: If ``FORSETI_INPUT_URL`` is empty or ``timeout-seconds`` is invalid.
    """
    root = (repo_root or Path.cwd()).resolve()
    url = env.get("FORSETI_INPUT_URL", "").strip()
    if not url:
        msg = "FORSETI_INPUT_URL is required"
        raise ReportError(msg)

    audience = env.get("FORSETI_INPUT_AUDIENCE", "").strip() or url
    dev_raw = env.get("FORSETI_INPUT_DEVIATIONS_FILE", "docs/guardrail-deviations.yml").strip()
    dev_path = Path(dev_raw)
    if not dev_path.is_absolute():
        dev_path = root / dev_path

    timeout_raw = env.get("FORSETI_INPUT_TIMEOUT_SECONDS", "20").strip()
    try:
        timeout = float(timeout_raw)
    except ValueError as exc:
        msg = f"invalid timeout-seconds: {timeout_raw!r}"
        raise ReportError(msg) from exc
    if timeout <= 0:
        msg = f"timeout-seconds must be positive: {timeout_raw!r}"
        raise ReportError(msg)

    summary_raw = env.get("GITHUB_STEP_SUMMARY", "").strip()
    return ActionConfig(
        url=url,
        oidc=OidcRequest(
            request_url=env.get("ACTIONS_ID_TOKEN_REQUEST_URL", "").strip(),
            request_token=env.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "").strip(),
            audience=audience,
        ),
        target=RepoTarget(
            repo_root=root,
            deviations_file=dev_path,
            guardrails_path=env.get("FORSETI_INPUT_GUARDRAILS_PATH", "docs/guardrails").strip(),
            guardrails_commit=env.get("FORSETI_GUARDRAILS_COMMIT", "").strip(),
        ),
        fail_on_error=env.get("FORSETI_INPUT_FAIL_ON_ERROR", "false").strip().lower() == "true",
        timeout_seconds=timeout,
        summary_path=Path(summary_raw) if summary_raw else None,
    )


def _execute(cfg: ActionConfig, client: httpx.Client, deps: RuntimeDeps) -> int:
    if not cfg.oidc.request_url or not cfg.oidc.request_token:
        msg = "ACTIONS_ID_TOKEN_REQUEST_URL and ACTIONS_ID_TOKEN_REQUEST_TOKEN are required"
        raise ReportError(msg)

    deviations, sha256_hex = load_deviations(cfg.target.deviations_file)
    gr_commit = resolve_gitlink(
        cfg.target.repo_root,
        cfg.target.guardrails_path,
        preset_commit=cfg.target.guardrails_commit,
        runner=deps.git_runner,
    )
    payload = build_payload(
        deviations=deviations,
        deviations_sha256=sha256_hex,
        guardrails_commit=gr_commit,
        guardrails_path=cfg.target.guardrails_path,
    )

    def mint_token() -> str:
        return fetch_oidc_token(
            cfg.oidc,
            timeout_seconds=cfg.timeout_seconds,
            client=client,
            mask_writer=deps.stdout,
        )

    response = post_report(
        url=cfg.url,
        token_provider=mint_token,
        payload=payload,
        client=client,
        options=PostOptions(timeout_seconds=cfg.timeout_seconds, sleeper=deps.sleeper),
    )
    write_step_summary(cfg.summary_path, format_success_summary(response, len(deviations)))
    deps.stdout(
        escape_annotation(
            f"Forseti report submitted: status={response.status} "
            f"http={response.status_code} report_id={response.report_id}"
        )
    )
    return 0


def run_report(
    env: Mapping[str, str],
    *,
    repo_root: Path | None = None,
    deps: RuntimeDeps | None = None,
) -> int:
    """Run the full deviation report flow, applying ``fail-on-error`` semantics.

    Args:
        env (Mapping[str, str]): Mapping of environment variables.
        repo_root (Path | None): Optional repository root directory.
        deps (RuntimeDeps | None): Optional injectable external dependencies.

    Returns:
        int: Exit code (0 on success or non-blocking warning; 1 when ``fail-on-error`` is true).
    """
    runtime = deps or RuntimeDeps()
    fail_on_error = env.get("FORSETI_INPUT_FAIL_ON_ERROR", "false").strip().lower() == "true"
    summary_raw = env.get("GITHUB_STEP_SUMMARY", "").strip()
    summary_path = Path(summary_raw) if summary_raw else None

    try:
        cfg = config_from_env(env, repo_root=repo_root)
        fail_on_error = cfg.fail_on_error
        summary_path = cfg.summary_path
        if runtime.client is not None:
            return _execute(cfg, runtime.client, runtime)
        with httpx.Client() as owned_client:
            return _execute(cfg, owned_client, runtime)
    except (ReportError, ValueError, OSError) as exc:
        message = str(exc)
        write_step_summary(summary_path, format_failure_summary(message))
        annotation = escape_annotation(message)
        if fail_on_error:
            runtime.stdout(f"::error::Forseti report failed: {annotation}")
            return 1
        runtime.stdout(f"::warning::Forseti report failed (non-blocking): {annotation}")
        return 0


def main() -> int:
    """Process entry point reading ``os.environ``.

    Returns:
        int: Process exit code.
    """
    return run_report(os.environ)


if __name__ == "__main__":
    sys.exit(main())
