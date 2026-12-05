# JARVIS 2.0 — PHASE 0 SPECIFICATION (Foundation)

Status: **IN PROGRESS**. The scope below supersedes the original Phase 0 boundary only for the minimal SQLite bootstrap and Tauri shell explicitly requested by the owner on 2026-12-02. D-01, D-02 and CG-1 remain unchanged.

## 1. Goal

Deliver a small, runnable foundation for later phases while preserving the approved local-first architecture: Python 3.12 + FastAPI backend, React/TypeScript frontend hosted in a Tauri 2 desktop shell, and a local SQLite database. No product workflows or autonomous actions are included.

## 2. Scope

1. Repository layout and safe configuration templates; no credentials or real API keys.
2. FastAPI app factory, configuration loading, structured logs and `GET /api/v1/health`.
3. SQLite bootstrap using the Python standard library, with a minimal metadata table and local health check; no product tables, ORM or migrations.
4. React/TypeScript single-page UI with a live backend health indicator.
5. Minimal Tauri 2 shell that loads the frontend. The backend is started separately in development; a packaged sidecar is not part of Phase 0.
6. Redaction of common secrets in structured logs and rotating local log output.
7. Small automated tests for backend health/config/database/redaction and frontend health states.
8. Setup and test scripts. Do not claim CI, Windows packaging or owner-device behavior without executed evidence.

## 3. Out of scope

Authentication, PIN, Emergency Stop, WebSocket, AI/LLM providers, memory, tasks, product navigation/screens, Alembic, SQLAlchemy, vector search, Tauri sidecar/tray/hotkeys/autostart, Windows automation, voice, and real client data. CG-1 remains open; use synthetic data only.

## 4. Configuration and data safety

- Read non-secret settings from environment variables and an optional TOML file. Use safe local defaults.
- Commit only example templates. `.env`, local config, SQLite databases, logs, build output and dependency caches are ignored by Git.
- Store the development database under `JARVIS_DATA_DIR`, outside source files by default.
- Never add API key values or ask for them.

## 5. Minimal acceptance criteria

| ID | Criterion | Evidence |
|---|---|---|
| P0-1 | Expected layout and documentation links resolve; no original document is lost | File inventory and link check |
| P0-2 | Backend starts and `/api/v1/health` returns status, version, environment and SQLite availability | Test output or explicit NOT VERIFIED |
| P0-3 | SQLite initializes outside the repository and is usable by the health check | Temporary-directory test |
| P0-4 | React page reports checking/ok/unavailable from a real HTTP health request | Frontend test and runtime check |
| P0-5 | Tauri 2 shell is configured to load the Vite app | Tauri build/run output or NOT VERIFIED |
| P0-6 | Basic backend and frontend automated tests pass | Test output with counts |
| P0-7 | Fake API token values are redacted in text, structured events and the log file | Redaction tests and log output |
| P0-8 | No real secrets are added; local data and build artifacts are ignored | Config review and ignore rules |

**Do not report a criterion as PASS without executed evidence.** Missing toolchains, CI or owner-device checks are NOT VERIFIED.

## 6. Planned repository tree

```text
jarvis/
├── README.md
├── .gitignore
├── .env.example
├── config/
│   ├── config.example.toml
│   └── security_policy.example.yaml
├── docs/                         # architecture documents and phase report
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── api/health.py
│   │   ├── ops/logging.py
│   │   └── security/redaction.py
│   └── tests/
├── frontend/
│   ├── package.json
│   ├── index.html
│   └── src/
├── desktop/src-tauri/
    ├── Cargo.toml
    ├── tauri.conf.json
    └── src/main.rs
└── scripts/
    ├── setup.ps1
    ├── test.ps1
    └── test.sh
```

The full future-state structure remains in `PROJECT_STRUCTURE.md`; future-phase modules are not created early.

## 7. Report

Record implemented files, exact commands and outputs, failed or unavailable checks, known issues and the recommended next phase in `docs/phase-reports/phase-0.md`. Phase 0 remains open until every available check is run and remaining NOT VERIFIED items are explicitly accepted.
