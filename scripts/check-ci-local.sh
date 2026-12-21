#!/bin/sh
# Local CI parity for forseti-report-action (CI-008).
# ci-jobs: python-quality docs pins secrets-sast suppressions scaffold-verify codeql dependency-review selftest required
set -eu

SCRIPT_DIR="$(dirname "$0")"
SCRIPT_DIR="$(cd "${SCRIPT_DIR}" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
USE_DOCKER=1

while [ "$#" -gt 0 ]; do
	case "$1" in
	--no-docker)
		USE_DOCKER=0
		shift
		;;
	*)
		echo "usage: sh scripts/check-ci-local.sh [--no-docker]" >&2
		exit 2
		;;
	esac
done

cd "${ROOT}"

echo "==> uv sync"
uv sync --frozen --all-groups

echo "==> pytest (95% branch floor)"
uv run pytest

echo "==> mypy --strict + any-exprs density"
rm -rf /tmp/fra-mypy-any
uv run mypy . \
	--exclude '(\.devops|\.venv|docs/guardrails|\.github/scaffold)' \
	--strict --show-error-codes \
	--any-exprs-report /tmp/fra-mypy-any
uv run python -c '
from pathlib import Path
lines = Path("/tmp/fra-mypy-any/any-exprs.txt").read_text(encoding="utf-8").splitlines()
total = [ln for ln in lines if ln.strip().startswith("Total")]
assert total, lines
parts = total[-1].split()
anys = int(parts[1])
sloc = sum(
    sum(1 for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#"))
    for folder in ("src", "tests")
    for p in Path(folder).rglob("*.py")
)
density = (anys * 1000.0) / max(sloc, 1)
print(f"mypy any-exprs density: {density:.3f} per 1K SLOC ({anys} any / {sloc} SLOC)")
assert density < 1.0, f"Any expression density >= 1.0/1K SLOC: {density:.3f}\n" + "\n".join(lines)
'

echo "==> ruff check + format"
uv run ruff check src tests scripts/lint-doc-links.py scripts/validate-yaml.py
uv run ruff format --check src tests

echo "==> pydoclint"
uv run pydoclint --style=google src tests

echo "==> interrogate"
uv run interrogate -vv -e .venv -e docs -e .github -e build -e dist .

echo "==> radon CC/MI"
uv run python -c '
import json, subprocess, sys
cc = json.loads(subprocess.check_output(["uv", "run", "radon", "cc", "-j", "src", "tests"], text=True))
bad_cc = [(p, b["name"], b["complexity"]) for p, bs in cc.items() for b in bs if b["complexity"] > 8]
mi = json.loads(subprocess.check_output(["uv", "run", "radon", "mi", "-j", "src", "tests"], text=True))
bad_mi = [(p, v["mi"]) for p, v in mi.items() if v["mi"] < 40.0]
if bad_cc or bad_mi:
    print("radon failures:", bad_cc, bad_mi, file=sys.stderr)
    sys.exit(1)
print("radon CC<=8 and MI>=40 passed for src and tests")
'

echo "==> bandit"
uv run bandit -c pyproject.toml -q -r src

echo "==> pylint"
uv run pylint src tests

echo "==> pip-audit"
uv run pip-audit

echo "==> submodule pins"
sh scripts/check-submodule-pins.sh

echo "==> shfmt"
if command -v shfmt >/dev/null 2>&1; then
	shfmt --diff scripts/*.sh
else
	echo "error: shfmt is required" >&2
	exit 1
fi

echo "==> shellcheck"
if command -v shellcheck >/dev/null 2>&1; then
	shellcheck scripts/*.sh
fi

echo "==> yaml parse"
uv run python scripts/validate-yaml.py --root "${ROOT}" \
	.syft.yaml \
	action.yml \
	docs/issues.yml \
	docs/guardrail-deviations.yml \
	docs/issues-sync-targets.yml \
	.github/config/zizmor.yml \
	.github/dependabot.yml \
	.github/workflows/ci.yml \
	.github/workflows/release.yml \
	.github/workflows/scorecard.yml

echo "==> reusable workflow callers"
uv run python .github/scaffold/scripts/check-reusable-callers.py .github/workflows/*.yml

echo "==> markdown links"
python3 scripts/lint-doc-links.py --root "${ROOT}"

echo "==> suppressions"
if git rev-parse --verify origin/main >/dev/null 2>&1; then
	PYTHONPATH=scripts uv run python scripts/check_suppressions.py --base origin/main
fi

echo "==> A1 guardrails content check"
if git grep -nl "guardrails-index" -- ':!scripts/check-ci-local.sh' 2>/dev/null; then
	echo "error: guardrails-index reference found in public repo" >&2
	exit 1
fi

if [ "${USE_DOCKER}" = "1" ]; then
	sh "${SCRIPT_DIR}/check-ci-docker.sh"
fi

echo "Local CI parity finished."
