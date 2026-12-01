# JARVIS 2.0 — PHASE 0 SPECIFICATION (Foundation)

> **Кратко по-русски.** Phase 0 — это только фундамент: репозиторий, окружение, конфиг, логирование с redaction, тесты, CI, сканер секретов. Без базы данных, без входа в систему, без AI, без чата. Результат: проект ставится одной инструкцией из README, `/api/v1/health` отвечает, страница показывает реальный статус backend, тесты зелёные, секреты не попадают в репозиторий. Ниже — точное задание для Replit Agent (на английском).

Status: **NOT STARTED**. Nothing in this document is implemented yet.

## 1. Goal
A clean, runnable, testable foundation that all later phases build on, with no product features.

## 2. Pre-seeded files (provided by the architect, not code, not tested)
The repository already contains these files from the starter package. Verify them and keep them, extending where Phase 0 requires:
- `README.md`, `.gitignore`, `.env.example`
- `config/config.example.toml`, `config/security_policy.example.yaml`
- `docs/*` (all architecture documents), `docs/CHANGELOG_DECISIONS.md`

## 3. In scope
| # | Item | Details |
|---|------|---------|
| 0.1 | Repository layout | Exactly the tree in §6, nothing more. |
| 0.2 | Backend skeleton | Python 3.12, FastAPI app factory `create_app()`, `GET /api/v1/health` → `{"status":"ok","version":"0.0.1","env":"dev"}`. Uvicorn entry point `python -m app.main`. |
| 0.3 | Config | pydantic-settings: env vars `JARVIS_ENV`, `JARVIS_DATA_DIR`, `JARVIS_HOST`, `JARVIS_PORT`, `JARVIS_LOG_LEVEL`, plus optional `config/config.toml` (falls back to defaults if absent). Invalid config → clear startup error. |
| 0.4 | Logging | structlog JSON to stdout and a rotating file `<JARVIS_DATA_DIR>/logs/jarvis.log` (10 MB × 10). A redaction processor runs on every event. |
| 0.5 | Redaction | `app/security/redaction.py` with `redact(text: str) -> str` and `redact_obj(obj)`. Patterns: OpenAI-style `sk-…` (incl. `sk-proj-…`), Anthropic `sk-ant-…`, Google `AIza…`, `Bearer <token>`, JWT, `password`/`secret`/`api_key` key-value pairs, card numbers passing Luhn, IBAN, Uzbek passport `[A-Z]{2}\d{7}`, 14-digit PINFL, generic high-entropy strings ≥ 32 chars. Replacement: `[REDACTED:<type>]`. |
| 0.6 | Frontend skeleton | Vite + React + TypeScript (strict) + Tailwind. `src/styles/tokens.css` with the palette from PRODUCT_REQUIREMENTS §5. One page: product name and a **real** backend health indicator (fetch `/api/v1/health`; states: checking / ok / unavailable with error text). No navigation, no other screens, no placeholders. |
| 0.7 | Dev serving | Backend serves `frontend/dist` at `/` when it exists; API under `/api/v1`. One port: `0.0.0.0:8000` on Replit. Optional Vite dev server with a proxy to `/api`. |
| 0.8 | Scripts | `scripts/setup.sh`, `scripts/dev.sh`, `scripts/test.sh`, `scripts/check.sh` (lint + types + tests + secret scan). Windows equivalents: `scripts/setup.ps1`, `scripts/test.ps1` (they are written now; the owner verifies them on Windows). |
| 0.9 | Tests | Backend: pytest (health endpoint, config defaults and validation, redaction positives and negatives for each pattern, a log-file redaction test). Frontend: Vitest + Testing Library for the health indicator in all three states (mocking `fetch` is acceptable in unit tests). |
| 0.10 | Quality | ruff (lint + format), mypy (strict for `app/security`, normal elsewhere), ESLint + Prettier, `tsc --noEmit`. |
| 0.11 | Secret scanning | `detect-secrets` with a committed `.secrets.baseline`; pre-commit hook (`pre-commit` framework); the same scan in CI. |
| 0.12 | CI | `.github/workflows/ci.yml`: ubuntu job (setup, check.sh, pip-audit, npm audit --audit-level=high) and windows job (backend tests only). |
| 0.13 | Docs | README: what JARVIS is, current phase, prerequisites, exact setup/run/test commands for Replit and Windows, links to docs. `docs/CHANGELOG_DECISIONS.md` gets new entries for any decision made. `docs/phase-reports/phase-0.md` holds the report. |

## 4. Out of scope (must NOT exist after Phase 0)
Database or SQLAlchemy/Alembic code, authentication, PIN, Emergency Stop, WebSocket, navigation or any product screen, LLM SDKs or AI calls, memory, tasks, Tauri project, Windows automation, voice. Dependencies for these must not be added yet.

## 5. Dependencies (Phase 0 only)
- **Backend runtime:** fastapi, uvicorn[standard], pydantic, pydantic-settings, structlog.
- **Backend dev:** pytest, pytest-asyncio, httpx (test client), ruff, mypy, pre-commit, detect-secrets, pip-audit.
- **Frontend:** react, react-dom, vite, typescript, tailwindcss (+ its PostCSS/Vite integration), vitest, @testing-library/react, @testing-library/jest-dom, jsdom, eslint, prettier.

Use the latest stable versions at implementation time and pin them in lock files (`uv.lock` or `requirements*.txt` with hashes, and `package-lock.json`).

## 6. Repository tree after Phase 0
```
jarvis/
├── README.md
├── .gitignore
├── .env.example
├── .pre-commit-config.yaml
├── .secrets.baseline
├── .github/workflows/ci.yml
├── config/
│   ├── config.example.toml
│   └── security_policy.example.yaml
├── docs/                         # architecture package (+ CHANGELOG_DECISIONS.md, phase-reports/phase-0.md)
├── backend/
│   ├── pyproject.toml            # + uv.lock (or requirements.txt / requirements-dev.txt)
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py               # create_app(), static serving, entry point
│   │   ├── config.py
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   └── health.py
│   │   ├── ops/
│   │   │   ├── __init__.py
│   │   │   └── logging.py
│   │   └── security/
│   │       ├── __init__.py
│   │       └── redaction.py
│   └── tests/
│       ├── conftest.py
│       ├── test_health.py
│       ├── test_config.py
│       ├── test_redaction.py
│       └── test_logging_redaction.py
├── frontend/
│   ├── package.json, package-lock.json
│   ├── index.html
│   ├── vite.config.ts, tsconfig.json, tailwind config, eslint/prettier config
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── components/HealthIndicator.tsx
│       ├── components/HealthIndicator.test.tsx
│       └── styles/tokens.css
└── scripts/
    ├── setup.sh, dev.sh, test.sh, check.sh
    └── setup.ps1, test.ps1
```
The full target structure for later phases is in PROJECT_STRUCTURE.md; its folders are created only in the phase that fills them.

## 7. Acceptance criteria (each needs evidence in the phase report)
| ID | Criterion | Evidence |
|----|-----------|----------|
| P0-1 | A fresh clone installs with the README commands | Command transcript from a clean environment |
| P0-2 | The dev environment runs: `GET /api/v1/health` → 200 with the documented JSON; the UI shows "ok" from a real request, and "unavailable" when the backend is stopped | curl output + description/screenshot of both UI states |
| P0-3 | Architecture is documented: docs present; README links them; current phase stated | File list + README excerpt |
| P0-4 | No secrets committed: the detect-secrets scan is clean; a test commit containing a fake key (e.g. `sk-proj-` + 40 random chars) is **blocked** by pre-commit; `.env` is git-ignored | Command outputs; the test commit must not remain in history |
| P0-5 | Basic tests pass: pytest and vitest green | Real output with pass/fail counts |
| P0-6 | Lint and type checks pass (ruff, mypy, eslint, tsc) | `scripts/check.sh` output |
| P0-7 | Log redaction: logging a fake key and a synthetic passport number writes `[REDACTED:…]` to the log file, never the raw value | Test name + output |
| P0-8 | Scope discipline: no out-of-scope items from §4 exist (no DB, auth, AI, extra screens or dependencies) | Dependency list + tree |
| P0-9 | CI | Workflow file present. Results are reported as **PASS** only if CI actually ran (repo pushed to GitHub); otherwise **NOT VERIFIED** |
| P0-10 | Windows | `setup.ps1` / `test.ps1` exist. Marked **NOT VERIFIED** until the owner runs them on the Zenbook (manual test W0-1) |

## 8. Manual tests for the owner after Phase 0
- **R0-1 (Replit):** open the app URL → health shows "ok"; stop the backend → "unavailable".
- **W0-1 (Windows, optional now, required before Phase 1b):** install Python 3.12 + Node LTS + Git, clone, run `scripts\setup.ps1`, then `scripts\test.ps1` → all tests pass.

## 9. Risks
| Risk | Mitigation |
|------|------------|
| `uv` unavailable on Replit | pip + pinned requirements files; record the decision |
| pre-commit hooks not active in the Replit shell | run `pre-commit install`; prove blocking with the fake-key test |
| Public Replit URL | Phase 0 exposes only `/health` and static UI; no personal data, no keys needed |
| Agent adds "helpful" extras | §4 is enforced by review (P0-8) |

## 10. Phase report
Use the 10-field format from REPLIT_MASTER_PROMPT.md, save it to `docs/phase-reports/phase-0.md`, then STOP.
