# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] - 2026-12-07

### Added

- Composite GitHub Action (`action.yml`) reporting `docs/guardrail-deviations.yml` to Forseti at tag time using GitHub Actions OIDC (`REL-PUB-007`, `FRA-ACTION-001`).
- Python package `src/forseti_report/` (hash-locked via `uv.lock`) with YAML date normalization, `git ls-tree HEAD` gitlink resolution, `::add-mask::` token protection, 3-retry exponential backoff on 5xx/network errors (no retry on 4xx), and `$GITHUB_STEP_SUMMARY` Markdown reporting.
- Canonical payload JSON Schema 2020-12 at `schema/report-v1.schema.json`.
- Offline test suite (`>= 95%` branch coverage) and CI `selftest` job against `tests/mock_server.py`.
- CI workflows calling `pydevops` `3.11.1`, `commondevops` `v6.19.0`, CodeQL, Dependency Review, and keyless signed releases (`common-release-sign`).
