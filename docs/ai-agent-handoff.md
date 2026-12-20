# AI Agent Handoff

Living snapshot for the next agent. The authored backlog is [`docs/issues.yml`](docs/issues.yml). Do not copy it here.

**Last updated:** 2026-12-20
**Last agent focus:** Retry and annotation fixes (`FRA-ACTION-003`) for `v1.0.2`.

---

## What this repo is

Public composite GitHub Action (`pirlruc/forseti-report-action`) that reports a repository's `docs/guardrail-deviations.yml` to Forseti at tag time using GitHub Actions OIDC (`REL-PUB-007`).

**Visibility rule:** This repository is **public**. NEVER commit real exported index artifacts, guardrail text, or rationale here. Only JSON schemas, guardrail IDs, and synthetic test data are allowed.

## Pins

- `docs/guardrails`: annotated tag `1.21.0` (`8dc0fe022d8a87232ed30ecd394295bd99d2864b`)
- `.github/scaffold`: annotated tag `1.20.0` (`34a6801ce1fb5a65c2ee8b1ed45fb0bdb61a89a8`)
- `pydevops`: `3.11.4` (`7fa606a1fea58cd82dd221a0befe37925bac22a5`)
- `commondevops`: `v6.20.1` (`b42163fe5b4b922f545fb1811d0397ac1d70af08`)

## Delivery status

| Item | Status |
|------|--------|
| Initial scaffold seed (`main`) | done (`c968072`) |
| `FRA-ACTION-001` (`v1.0.0`) | done (PR #1, tag `v1.0.0` @ `be83406ed996a7279776faa8d359a884fbe90ef7`, signed release verified) |
| `FRA-ACTION-002` (`v1.0.1`) | code done (PR #10, `7958039`); release run 49632480712 failed, so the release has no signed assets |
| `FRA-ACTION-003` (`v1.0.2`) | code done; tag pushed after merge |

## Verification

```sh
sh scripts/check-ci-local.sh
```

## Known pitfalls

- `common-scaffold-verify.yml` reads private `docs/guardrails` via `packs_token: ${{ secrets.GUARDRAILS_READ_TOKEN }}`.
- Vendored `scripts/check_suppressions.py` (and `suppression_*.py` modules) is `commondevops` `v6.20.1` (`b42163fe5b4b922f545fb1811d0397ac1d70af08`), with a zero-`Any` CLI parser for `pydevops` `High` strictness.

- Release by pushing an annotated tag only. `common-release-sign.yml` creates the GitHub Release and fails if one exists.
- The tracker accepts each OIDC token once. Mint a new token for every attempt.
- `json.loads` is typed through `Callable[[str], object]` to stay under the `pydevops` Any-density gate.

## Suggested next work

- Consumer adoption via `github-scaffold` `1.20.0` `--with-report` after the tracker has a public ingest address.

*Last updated: 2026-12-20 — `v1.0.2` (`FRA-ACTION-003`): new OIDC token per attempt, 429 retry, annotation escaping, step-output skip flag.*
