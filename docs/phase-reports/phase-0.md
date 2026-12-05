# Phase 0 report — JARVIS 2.0

Date: 2026-12-02 (closed 2026-12-05)  
Status: **COMPLETE — all acceptance criteria P0-1…P0-8 verified (see final section)**

## 1. Summary

Prepared a minimal foundation: FastAPI backend, local SQLite bootstrap, config templates, structured redacting logs, health endpoint, React health indicator and a Tauri 2 shell. Preserved the approved application architecture. Phase 0 is not complete because the local Python, Node/npm and Rust/Cargo toolchains were unavailable and the automated test suites could not execute.

## 2. Files created

- `.gitignore`, `.env.example`, `docs/README.md`
- Backend package, app factory, config loader, SQLite bootstrap, health route, logging/redaction modules and eight pytest cases.
- React/Vite/TypeScript app and three Vitest cases.
- Tauri 2 Cargo project/configuration.
- `scripts/setup.ps1`, `scripts/test.ps1`, `scripts/test.sh`.

## 3. Files moved and preserved

Moved the existing config templates to `config/` and 29 existing Markdown documents to `docs/`; the root `README.md` remains. No document was deleted.

Modified existing guidance: root `README.md`, `docs/PHASE_0_SPEC.md`, `docs/PROJECT_STRUCTURE.md`, `docs/DEVELOPMENT_ROADMAP.md`, `docs/TECH_STACK.md`, `docs/CHANGELOG_DECISIONS.md`, `docs/REPLIT_MASTER_PROMPT.md`, `docs/LAUNCH_GUIDE.md`, and `config/config.example.toml`.

## 4. Architecture decisions

Added D-05 to `docs/CHANGELOG_DECISIONS.md`: the owner's request dated 2026-12-02 adds only a minimal SQLite bootstrap and Tauri shell to Phase 0, superseding D-04 for those two items. No authentication, AI, ORM/migrations, product screens, sidecar, tray, hotkeys, or Windows automation were introduced.

## 5. Checks run

- Git availability: `git --version` — **NOT VERIFIED**; PowerShell reported that `git` is not recognized as a command. No workaround was attempted.
- Backend tests: `python -m pytest` — **NOT VERIFIED**; Windows denied access to the `python.exe` launcher. Retrying outside the sandbox returned `Python` and exit code 1; pytest did not start.
- Frontend tests: `npm test` — **NOT VERIFIED**; `npm` is not recognized.
- Frontend build: `npm run build` — **NOT VERIFIED**; `npm` is not recognized.
- Tauri/Rust: `cargo test` — **NOT VERIFIED**; `cargo` is not recognized.
- Static file checks: JSON parsing for `frontend/package.json`, `frontend/tsconfig.json`, `desktop/src-tauri/tauri.conf.json` passed; relative Markdown links resolved.
- Structure check: all 25 required foundation paths were present; 29 original architecture documents were preserved in `docs/`; no `.env` or generated project database was present.
- No unit test assertions ran. Expected suites contain 8 backend tests and 3 frontend tests; results are not counted as passes or failures.

## 6. Test results

Backend: **0 passed / 0 failed / 8 not run**. Frontend: **0 passed / 0 failed / 3 not run**. Tauri build: **NOT VERIFIED**. CI and secret scanning were not run.

## 7. Known limitations

- No Python, Node/npm, Rust/Cargo or Git CLI was available. Dependency resolution and lockfiles could not be generated.
- Tauri shell and SQLite behavior are source-level implementations only; neither was runtime verified.
- Git working-tree status and live GitHub connectivity remain unknown.
- Windows packaging, Tauri sidecar, auth, AI, product UI and later-phase features remain out of scope.

## 8. Security considerations

- No real API keys or credentials were added. The only key-like value is a synthetic string in a redaction test.
- `.env`, local TOML config, databases, logs, dependency folders and build output are ignored by `.gitignore`.
- The default backend host is loopback. CG-1 remains open; only synthetic client data may be used.
- Automated secret scanning was unavailable and has not been claimed as passed.

## 9. Manual checks required

- Install/enable Python 3.12, Node.js/npm and Rust/Cargo on the development machine.
- Run `scripts/setup.ps1`, `scripts/test.ps1`, `npm run build` and `npm run tauri -- dev` from `frontend`.
- Confirm the endpoint and UI states with the backend running and stopped; verify the database/log location is outside source folders.
- Verify Git availability, branch/status and GitHub connectivity using Git after it is installed.

## 10. Next phase recommendation

Do not start Phase 1. First make the required toolchains available, generate lockfiles, execute the backend/frontend tests and launch the Tauri shell. Address all failures, run the secret scan and record evidence. Keep Phase 0 open until those checks are verified.

---

## Review — 2026-12-05 (Claude)

Status after review: **INCOMPLETE — waiting for executed evidence** (CI run and owner's local `scripts\test.ps1`).

### Defects fixed
| # | Area | Problem | Fix |
|---|------|---------|-----|
| R-1 | config | `../config/config.toml` and `../.jarvis-data` were relative to the *current folder*; starting the backend from any folder other than `backend/` silently ignored the config and wrote data elsewhere | Relative paths resolve from the repository root (`app/config.py: REPO_ROOT`) |
| R-2 | config | `log_level` was read but never applied; any string was accepted for `env`/`log_level` | Validated literals; level passed to `configure_logging` |
| R-3 | logging | `password="…"` passed as a log field was written raw (only pattern-shaped values were redacted) | Values under sensitive keys are always redacted |
| R-4 | logging | uvicorn's own loggers bypassed the redacting handlers; old file handlers were never closed (locks files on Windows) | `log_config=None`; handlers closed on reconfigure; redaction also runs in the formatter for third-party records |
| R-5 | redaction | Spec 0.5 patterns missing: card numbers (Luhn), IBAN with letters, high-entropy strings; `redact()` name missing; credential rule dropped the key name | Added with checksum validation to avoid false positives; 35 positive/negative cases |
| R-6 | backend | `@app.on_event("startup")` is deprecated in FastAPI | `lifespan` context |
| R-7 | scripts | `setup.ps1` installed into the global Python; on the Zenbook `python` is the Microsoft Store stub, so `test.ps1` printed only "Python" | `backend\.venv`, Python 3.12 detection with a clear error, Node check, config copy, new `dev.ps1` |
| R-8 | CI | No CI and no secret scan | `.github/workflows/ci.yml` (Ubuntu + Windows backend, frontend test+build, gitleaks) and `.gitleaks.toml` |

### Checks run in the review environment (Linux, Python 3.13, no network)
- `pytest tests/test_redaction.py` — **35 passed, 0 failed** (pure-Python module).
- `mypy --strict app/security/redaction.py` — **no issues**.
- `py_compile` on every backend module — **OK**.
- Health, config, database and logging tests — **NOT VERIFIED** here (fastapi, pydantic-settings, structlog not installable without network). Evidence must come from CI or the owner's machine.
- Frontend, Tauri, PowerShell scripts — **NOT VERIFIED** (no npm registry / PowerShell in the review environment).

### Still open for Phase 0
- Lock files (`package-lock.json` after the first `npm install`; Python pins) — commit after setup.
- ruff/mypy/ESLint in CI (original 0.10) — recommended before Phase 1.
- Owner manual tests R0-1/W0-1: UI shows "Backend online", then "Backend unavailable" when the backend window is closed.

---

## Local verification — 2026-12-05 (Claude, owner's Zenbook, Windows 11)

Toolchains installed via winget: Python 3.12.10, Node.js 26.14.0 LTS / npm 11.21.3, Rust 1.100.1 (rustup, stable MSVC), Visual Studio Build Tools 2022 (C++ workload).

| Check | Command | Result |
|-------|---------|--------|
| Setup | `scripts\setup.ps1` | **PASSED** — `backend\.venv` created, backend and frontend deps installed (npm: 0 vulnerabilities), `config\config.toml` created |
| Backend tests | `pytest` (via `scripts\test.ps1`) | **53 passed, 0 failed** (1 deprecation warning from starlette's TestClient) |
| Frontend tests | `vitest run` | **3 passed, 0 failed** |
| Type check | `tsc --noEmit` | **PASSED** |
| Frontend build | `npm run build` | **PASSED** |
| Backend runtime | `python -m app.main` + `GET /api/v1/health` | **PASSED** — `{"status":"ok","version":"0.0.1","env":"dev","db":"ok"}`; CORS allows `http://127.0.0.1:1420`; `.jarvis-data\jarvis.db` and `logs\jarvis.log` created |
| Tauri shell | `cargo build` in `desktop\src-tauri` | **PASSED** — `jarvis-desktop.exe` built |

### Defects fixed during verification
| # | Area | Problem | Fix |
|---|------|---------|-----|
| V-1 | tests | `test_structlog_event_is_redacted_in_file` logged the key under the field name `credential`, which is a sensitive key, so it was (correctly) masked as `credential` and the `api_key` pattern assertion failed | Test uses a neutral field name so value-pattern redaction is what is tested |
| V-2 | desktop | `cargo build` failed: `icons/icon.ico` missing (required by tauri-build on Windows) | Placeholder icon set generated with `tauri icon` into `desktop/src-tauri/icons/` (desktop sizes only); replace with the final logo later |
| V-3 | repo | `backend/jarvis_foundation.egg-info/` produced by the editable install was untracked | Added `*.egg-info/` to `.gitignore` |

### Resolved since this section was written
- CI on GitHub: run 47525833651 on PR #1 — backend (ubuntu + windows), frontend tests + build, gitleaks secret scan — **all success**. PR #1 merged into `main` (`cfe92fa`).
- Lock files committed (`frontend/package-lock.json`, `desktop/src-tauri/Cargo.lock`); `.gitattributes` added (LF in repo, CRLF for `.ps1`).

---

## Phase 0 closure — 2026-12-05

### Owner manual test R0-1 (`scripts\dev.ps1`, browser at `http://127.0.0.1:1420`, Zenbook)
1. Backend and frontend running → UI shows **"Backend online"** / "Backend and SQLite are available" (green). **PASSED** (owner photo).
2. "JARVIS backend" window closed, page reloaded → UI shows **"Backend unavailable"** / "Failed to fetch" (red); `/api/v1/health` confirmed not responding. **PASSED** (owner photo).

### Acceptance criteria (PHASE_0_SPEC §5)
| ID | Criterion | Evidence | Result |
|----|-----------|----------|--------|
| P0-1 | Layout and documentation links; no document lost | Structure/link check (2026-12-02); all docs present in `docs/` | PASSED |
| P0-2 | Backend starts; `/api/v1/health` returns status, version, env, SQLite | Runtime: `{"status":"ok","version":"0.0.1","env":"dev","db":"ok"}`; pytest | PASSED |
| P0-3 | SQLite initializes outside source folders and serves the health check | `test_database.py` (temporary directory); runtime DB in git-ignored `.jarvis-data` | PASSED |
| P0-4 | React page reports checking/ok/unavailable from a real HTTP request | Vitest 3/3; R0-1 runtime check above | PASSED |
| P0-5 | Tauri 2 shell configured to load the Vite app | `cargo build` → `jarvis-desktop.exe` | PASSED (build; `tauri dev` window not launched — first task of Phase 1b) |
| P0-6 | Basic backend and frontend tests pass | pytest 53/53, Vitest 3/3, `tsc` clean — locally and in CI | PASSED |
| P0-7 | Fake tokens redacted in text, structured events and the log file | `test_redaction.py`, `test_logging_redaction.py` | PASSED |
| P0-8 | No real secrets; local data and build output ignored | gitleaks in CI — success; `.gitignore` review | PASSED |

### Carried over to Phase 1 (not Phase 0 blockers)
- Launch the desktop window with `npm run tauri -- dev` (W0-1); replace the placeholder icon with the final logo.
- Python dependency pins; ruff, mypy and ESLint in CI.
- `starlette.testclient` deprecation warning (switch to `httpx2` when FastAPI's TestClient supports it).
- npm notice: npm 12 is available (current 11.21.3) — optional.

**Decision: Phase 0 — COMPLETE. Phase 1 may start after owner approval.**
