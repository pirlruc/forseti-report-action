# AI Agent Handoff

Living snapshot for the next agent. The authored backlog is [`docs/issues.yml`](docs/issues.yml). Do not copy it here.

**Last updated:** 2026-12-07
**Last agent focus:** Initial scaffold seed from `github-scaffold` 1.19.0 (`1293894`), pinning `guardrails` 1.21.0 (`8dc0fe0`). Ready for `FRA-ACTION-001` implementation on `feature-report-action`.

---

## What this repo is

Public composite GitHub Action (`pirlruc/forseti-report-action`) that reports a repository's `docs/guardrail-deviations.yml` to Forseti at tag time using GitHub Actions OIDC (`REL-PUB-007`).

**Visibility rule:** This repository is **public**. NEVER commit real `guardrails-index.json`, guardrail text, or rationale here. Only JSON schemas, guardrail IDs, and synthetic test data are allowed.

## Pins

- `docs/guardrails`: annotated tag `1.21.0` (`8dc0fe022d8a87232ed30ecd394295bd99d2864b`)
- `.github/scaffold`: annotated tag `1.19.0` (`129389463cf529e07c137514683cee495f8107c5`) — will re-sync to `1.20.0` once released.

## Delivery status

| Item | Status |
|------|--------|
| Initial scaffold seed (`main`) | done |
| `FRA-ACTION-001` (`v1.0.0`) | in progress |

## Verification

```sh
sh scripts/check-ci-local.sh
```

## Known pitfalls

- `github-scaffold` 1.19.0 seeded `scripts/check-submodule-pins.sh` assuming `scripts/setup-library-submodules.sh` exists. Guarded locally until re-sync to `github-scaffold` 1.20.0.
- `common-scaffold-verify.yml` reads private `docs/guardrails` via `packs_token: ${{ secrets.GUARDRAILS_READ_TOKEN }}`.

## Suggested next work

- Complete `FRA-ACTION-001` and release `v1.0.0`.
- Re-sync `.github/scaffold` to `1.20.0` once released.

*Last updated: 2026-12-07 — initial scaffold seed.*
