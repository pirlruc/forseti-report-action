# AI Agent Handoff

Living snapshot for the next agent. The authored backlog is [`docs/issues.yml`](docs/issues.yml). Do not copy it here.

**Last updated:** 2026-12-07
**Last agent focus:** Released `v1.0.0` (`be83406ed996a7279776faa8d359a884fbe90ef7`) with signed release assets and SLSA provenance attestation (`FRA-ACTION-001`).

---

## What this repo is

Public composite GitHub Action (`pirlruc/forseti-report-action`) that reports a repository's `docs/guardrail-deviations.yml` to Forseti at tag time using GitHub Actions OIDC (`REL-PUB-007`).

**Visibility rule:** This repository is **public**. NEVER commit real exported index artifacts, guardrail text, or rationale here. Only JSON schemas, guardrail IDs, and synthetic test data are allowed.

## Pins

- `docs/guardrails`: annotated tag `1.21.0` (`8dc0fe022d8a87232ed30ecd394295bd99d2864b`)
- `.github/scaffold`: annotated tag `1.19.0` (`129389463cf529e07c137514683cee495f8107c5`) — will re-sync to `1.20.0` once released.
- `pydevops`: `3.11.1` (`efef9824f9c61698334a5926b79017babaf1add7`)
- `commondevops`: `v6.19.0` (`1a22d46de18ac1d0d427c708d455329da387fada`)

## Delivery status

| Item | Status |
|------|--------|
| Initial scaffold seed (`main`) | done (`c968072`) |
| `FRA-ACTION-001` (`v1.0.0`) | done (PR #1, tag `v1.0.0` @ `be83406ed996a7279776faa8d359a884fbe90ef7`, signed release verified) |

## Verification

```sh
sh scripts/check-ci-local.sh
```

## Known pitfalls

- `github-scaffold` 1.19.0 seeded `scripts/check-submodule-pins.sh` assuming `scripts/setup-library-submodules.sh` exists. Guarded locally until re-sync to `github-scaffold` 1.20.0.
- `common-scaffold-verify.yml` reads private `docs/guardrails` via `packs_token: ${{ secrets.GUARDRAILS_READ_TOKEN }}`.
- Vendored `scripts/check_suppressions.py` (and `suppression_*.py` modules) is `commondevops` `v6.19.0` (`1a22d46de18ac1d0d427c708d455329da387fada`).

## Suggested next work

- Re-sync `.github/scaffold` to `1.20.0` once released.

*Last updated: 2026-12-07 — recorded `v1.0.0` tag SHA (`be83406ed996a7279776faa8d359a884fbe90ef7`).*
