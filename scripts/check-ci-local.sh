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

echo "==> mypy --strict"
uv run mypy src tests

echo "==> ruff check + format"
uv run ruff check src tests scripts/lint-doc-links.py scripts/validate-yaml.py
uv run ruff format --check src tests

echo "==> pydoclint"
uv run pydoclint --style=google src

echo "==> interrogate"
uv run interrogate

echo "==> radon CC/MI"
uv run radon cc -n C -s src
uv run radon mi -n B -s src

echo "==> bandit"
uv run bandit -c pyproject.toml -ll -r src

echo "==> pylint"
uv run pylint src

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
	action.yml \
	docs/issues.yml \
	docs/guardrail-deviations.yml \
	docs/issues-sync-targets.yml \
	.github/config/zizmor.yml \
	.github/dependabot.yml \
	.github/workflows/ci.yml \
	.github/workflows/release.yml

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
