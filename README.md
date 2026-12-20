# forseti-report-action

GitHub composite action that reports a repository's `docs/guardrail-deviations.yml` to the Forseti guardrails tracker on tagged releases ([REL-PUB-007](https://github.com/pirlruc/guardrails/blob/1.21.0/release/guardrails.md#publish)).

## Features

- Authenticates using GitHub Actions OIDC (`id-token: write`) with no long-lived secrets ([CI-038](https://github.com/pirlruc/guardrails/blob/1.21.0/ci/guardrails.md)).
- Reads the `docs/guardrails` gitlink via `git ls-tree HEAD` without checking out private submodules.
- Retries HTTP 429, 5xx, and network errors with a new OIDC token per attempt.
- Non-blocking by default (`fail-on-error: 'false'`): tracker outages emit a warning and do not fail a release.
- Masks the OIDC token with `::add-mask::` and writes a summary table to `$GITHUB_STEP_SUMMARY`.

## Usage

Pin by commit SHA ([CI-001](https://github.com/pirlruc/guardrails/blob/1.21.0/ci/guardrails.md)):

```yaml
permissions: {}

jobs:
  report:
    if: vars.FORSETI_URL != ''
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    permissions:
      contents: read
      id-token: write
    steps:
      - uses: actions/checkout@<sha>
        with:
          persist-credentials: false
      - uses: pirlruc/forseti-report-action@<sha> # v1.0.2
        with:
          url: ${{ vars.FORSETI_URL }}
```

## Inputs

| Input | Required | Default | Description |
|-------|----------|---------|-------------|
| `url` | yes | — | Forseti ingest URL (e.g. `https://forseti.example/api/v1/reports`) |
| `audience` | no | `url` | OIDC token audience (`aud` claim) |
| `deviations-file` | no | `docs/guardrail-deviations.yml` | Path to the deviations YAML file |
| `guardrails-path` | no | `docs/guardrails` | Path to the guardrails submodule gitlink |
| `fail-on-error` | no | `false` | Fail the step on error instead of warning and exiting 0 |
| `timeout-seconds` | no | `20` | HTTP request timeout in seconds |

## Payload contract

Canonical JSON Schema (2020-12): [`schema/report-v1.schema.json`](schema/report-v1.schema.json).

## Local verification

```sh
sh scripts/check-ci-local.sh
```
