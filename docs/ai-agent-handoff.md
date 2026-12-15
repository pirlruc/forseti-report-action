# AI Agent Handoff

Living snapshot for the next agent. The authored backlog is [`docs/issues.yml`](docs/issues.yml). Do not copy it here.

**Last updated:** 2026-12-15
**Last agent focus:** Runtime `--no-dev`, URL path normalization, `json.loads` decoding, `ruff 0.17.6`, and OpenSSF Scorecard (`FRA-ACTION-002`) for `v1.0.1`.

---

## What this repo is

Public composite GitHub Action (`pirlruc/forseti-report-action`) that reports a repository's `docs/guardrail-deviations.yml` to Forseti at tag time using GitHub Actions OIDC (`REL-PUB-007`).

**Visibility rule:** This repository is **public**. NEVER commit real exported index artifacts, guardrail text, or rationale here. Only JSON schemas, guardrail IDs, and synthetic test data are allowed.

## Pins

- `docs/guardrails`: annotated tag `1.21.0` (`8dc0fe022d8a87232ed30ecd394295bd99d2864b`)
- `.github/scaffold`: annotated tag `1.20.0` (`34a6801ce1fb5a65c2ee8b1ed45fb0bdb61a89a8`)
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

- `common-scaffold-verify.yml` reads private `docs/guardrails` via `packs_token: ${{ secrets.GUARDRAILS_READ_TOKEN }}`.
- Vendored `scripts/check_suppressions.py` (and `suppression_*.py` modules) is `commondevops` `v6.19.0` (`1a22d46de18ac1d0d427c708d455329da387fada`), with a zero-`Any` CLI parser for `pydevops` `High` strictness.

## Suggested next work

- Consumer adoption via `github-scaffold` `1.20.0` `--with-report` (Wave 2).

*Last updated: 2026-12-15 — `v1.0.1` (`FRA-ACTION-002`): `--no-dev` in `action.yml`, path-prefixed URL normalization, `json.loads` decoding, `ruff 0.17.6`, and `common-scorecard.yml`.*
