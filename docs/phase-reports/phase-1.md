# Phase 1 report — JARVIS 2.0 (Core application, slimmed and phone-ready)

Date: 2026-12-05 · Branch: `phase-1/core` · Implemented by Claude on the owner's Zenbook (Windows 11)
Status: **automated acceptance complete — waiting for the owner's manual checks R1-1…R1-13**

## 1. Summary

Phase 1 per MVP_PHASE_SPECS with D-07/D-08, plus the implementation choices recorded as D-09.

- **Backend:** Alembic schema, per-device authentication with a PIN and auto-lock, Origin/Host allow-lists, refusal to bind off loopback, hash-chained append-only audit log, Emergency Stop, workspace isolation, manual tasks with validated transitions and dashboard views, SecretStore behind `app/platform`, WebSocket `/api/v1/ws`.
- **Frontend:** responsive React UI with five Phase 1 sections, an always-visible status indicator, workspace switcher and Emergency Stop, and the ru/en/uz languages.
- **Tests:** backend pytest, frontend vitest, Playwright e2e at desktop and phone sizes.

## 2. Files created

- **Backend packages:**
  - `app/core/` (clock, errors, runs), `app/db/` (engine, models, migrations, `versions/0001_phase1_core.py`)
  - `app/platform/` (`PlatformAdapter`, `secrets.py`)
  - `app/repositories/scoped.py`, `app/runtime.py`
  - `app/security/` (`auth.py`, `deps.py`, `origin.py`), `app/services/` (audit, settings, system, tasks), `app/ws/hub.py`
- **Backend routers:** `app/api/` (auth, devices, system, settings, workspaces, projects, tasks, audit, secrets, ws).
- **Backend tests:** test_migrations, test_network, test_auth, test_audit, test_kill_switch, test_tasks, test_workspace_isolation, test_settings_and_workspaces, test_secrets_and_errors.
- **Frontend sources:**
  - `src/api/` (client, hooks, types), `src/auth/` (AuthProvider, AuthScreens), `src/platform/index.ts`, `src/workspace/`, `src/ws/useLiveEvents.ts`, `src/lib/format.ts`, `src/styles/app.css`
  - `src/components/` (AppShell, EmergencyStop, StatusIndicator, Modal, Toasts, ErrorBoundary), `src/i18n/` (ru, en, uz)
  - `src/pages/` (Dashboard, Tasks, TaskForm, Projects, Activity, Settings)
- **Frontend tests:** 4 vitest files; `e2e/phase1.spec.ts`, `e2e/helpers.ts`, `e2e/server.py` (a launcher used only by the tests); `playwright.config.ts`.
- **Docs:** this report.

## 3. Files modified

- **Backend:** `backend/pyproject.toml` (Phase 1 dependencies), `app/config.py`, `app/main.py`, `app/api/health.py`, `tests/conftest.py`, `tests/test_health.py`. Removed `app/database.py` and `tests/test_database.py` (replaced by Alembic).
- **Frontend:** `package.json`, `package-lock.json`, `vite.config.ts` (API/WS proxy), `index.html`, `src/main.tsx`, `src/App.tsx`, `src/styles/tokens.css`. Removed the Phase 0 `HealthIndicator`.
- **Scripts and CI:** `scripts/setup.ps1` (installs Playwright Chromium), `scripts/test.ps1`, `scripts/test.sh` (run e2e), `scripts/dev.ps1` (launch link points at :1420), `.github/workflows/ci.yml` (Ubuntu e2e job), `.gitignore`.
- **Docs:** CHANGELOG_DECISIONS (D-09), DATABASE_SCHEMA (`devices`), API_SPECIFICATION (auth/devices endpoints, error codes), TASK_ENGINE (§3b manual transitions), MVP_PHASE_SPECS (stack additions).

## 4. Architecture changes

- **D-09** in CHANGELOG_DECISIONS:
  - Router, Query and i18n moved from Phase 2 to Phase 1.
  - Playwright added.
  - The PIN is mandatory after pairing.
  - Manual-task transition rules.
  - Fonts are bundled locally.
  - `keyring` and `tzdata` added.
  - Sessions live in memory only.
  - The launch link is printed to the console only.
- **Fixed a Phase 0 defect:** environment variables did not override `config/config.toml` with the installed pydantic-settings 2.16. As a result, `JARVIS_HOST=0.0.0.0` was silently ignored. `load_settings()` now drops overridden keys explicitly, and `test_config` covers it again.
- **No silent changes:** `task_dependencies` is not created (moved to Phase 9 by D-07). The Phase 0 placeholder table `app_meta` is dropped by migration 0001.

## 5. Tests run (exact commands, Windows 11, Python 3.12.10, Node 26.14.0)

```
backend:  .venv\Scripts\python.exe -m pytest tests
frontend: npx vitest run
          npx tsc --noEmit
          npx vite build
          npx playwright test            (projects: desktop 1280×800, phone 390×844)
runtime:  python -m app.main  (JARVIS_HOST=0.0.0.0, then default host on port 8799)
```

## 6. Test results

| Suite | Passed | Failed | Skipped |
|-------|--------|--------|---------|
| Backend pytest | 154 | 0 | 0 |
| Frontend vitest | 10 | 0 | 0 |
| TypeScript / Vite build | ok | — | — |
| Playwright e2e | 40 (20 desktop + 20 phone) | 0 | 0 |

Runtime check of the real entry point:

- `JARVIS_HOST=0.0.0.0` → `JARVIS could not start: refusing to bind to '0.0.0.0' …`
- Default start → listens on `127.0.0.1:8799` only (netstat).
- `/health` → 200. Foreign Origin → 403. `/settings` without a token → 401. `/` serves the UI.
- The launch link is printed in the console; `launch=` appears 0 times in `logs/jarvis.log`.

The e2e suite found and drove fixes for three real defects:

1. A launch link pasted into an already open tab did nothing, because only the hash changed. Fixed with a `hashchange` handler.
2. On a phone, a long task title made the page wider than the screen. Fixed with shrinkable grid columns. The fix was re-verified with no clipping workaround in place.
3. The dashboard's recent activity was stale after changes. Fixed: the audit queries are now refreshed after every mutation.

## 7. Known limitations

- **No real phone yet.** Phone access arrives in Phase 3M via Tailscale; criterion 11 is verified at a 390×844 viewport in Chromium.
- **CI e2e job** is configured but runs for the first time on this PR.
- **Real Credential Manager:** automated tests use the in-memory SecretStore; the Windows `keyring` backend is checked manually in R1-12.
- **Audit chain:** detects edits and deletions in the middle of the log, but not deletion of the *newest* rows (there is no external anchor yet). Planned: anchor the head hash in the Phase 3 backup manifest.
- **PIN throttle state:** 5 wrong attempts → 60 s pause. The counter lives in memory, so a backend restart resets it.
- **Linux SecretStore:** the encrypted-file backend arrives with `cryptography` in Phase 3. Until then a Linux host uses keyring or read-only env vars.
- **Deadline input:** uses the browser's timezone; dates are displayed in the owner's timezone from Settings. These are the same on the Zenbook (Asia/Tashkent).
- **Lint:** no ruff/mypy/ESLint in CI yet (Phase 0 recommendation still open).
- **Test warning:** Starlette deprecation warning about `httpx` in TestClient (test-only).

## 8. Security considerations

- **Tokens:**
  - Device tokens and launch codes are stored only as SHA-256; session tokens live only in memory.
  - A test dumps the whole DB and asserts the tokens are absent.
  - Nothing travels in a URL: the launch code is in the `#fragment` and is removed from the address bar immediately; WS auth is the first message.
- **IP is not trusted:** a 127.0.0.1 client without a token gets 401 (test).
- **Origin/Host allow-lists** come from config. Lookalike origins (`127.0.0.1.evil.com`, `null`) get 403; WebSockets from a foreign origin are refused.
- **Revocation:** in-memory sessions are dropped first, then WebSockets are closed with code 4401 in under 1 s (test).
- **Audit:** append-only triggers; redaction runs before writing (a test with a synthetic API key).
- **Secrets:** only names come out of the API. A test greps the API, audit, DB dump and log file for a synthetic value.
- **CG-1:** synthetic data only. `contains_client_pii` can be set per workspace; enforcement is Phase 2 scope.

## 9. Manual Windows tests required (owner, Zenbook)

| # | Check | Expected |
|---|-------|----------|
| R1-1 | `scripts\setup.ps1`, then `scripts\dev.ps1` | The "JARVIS backend" window prints a launch link to `http://127.0.0.1:1420/#launch=…`; `.jarvis-data\jarvis.db` is created |
| R1-2 | Open the link, create a PIN | The dashboard opens; opening the same link again → "invalid, used or expired" |
| R1-3 | Restart the backend, wait 5+ minutes, open the new link in another browser | Link expired |
| R1-4 | Create a workspace, a project and two tasks (deadline today; deadline yesterday) | The dashboard shows them under "Today" and "Overdue" |
| R1-5 | Change language/timezone, close the backend window, run `dev.ps1` again, sign in with the PIN | Settings kept |
| R1-6 | Press Emergency Stop, then Resume with a wrong PIN and with the right PIN | Red banner; it clears only with the right PIN |
| R1-7 | Pair a second browser (Edge) with a new launch link (restart the backend for a fresh one), then revoke it from the first browser | The second browser shows "Подключите это устройство" within ~1–2 s |
| R1-8 | Set auto-lock to 1 minute, leave it idle | Lock screen; unlock with the PIN |
| R1-9 | Open DevTools → device toolbar at 360 px and 390 px | Bottom navigation; everything reachable; no sideways scrolling |
| R1-10 | `netstat -ano \| findstr :8000` | Only `127.0.0.1:8000` |
| R1-11 | `$env:JARVIS_HOST='0.0.0.0'; .\backend\.venv\Scripts\python.exe -m app.main` | Refuses to start with a clear message |
| R1-12 | `PUT /api/v1/secrets/test.key` (or wait for Phase 2's UI), then Windows Credential Manager | Entry `jarvis` / `test.key` present; no `.env` with keys |
| R1-13 | Close the backend window while the UI is open, then press a button (e.g. create a task) | Toast "Ошибка сети: backend недоступен"; the UI keeps working; within 30 s the status shows "Нет связи" |

### Results (recorded as reported)

| # | Result | Date | Evidence |
|---|--------|------|----------|
| R1-1 | PASS | 2026-12-06 | `.jarvis-data\jarvis.db` exists; backend running (checked by Claude) |
| R1-2 | PASS | 2026-12-06 | Fresh link opened → device paired 18:19:30Z (audit `auth.bootstrap` allow). Same link again 18:20:16Z → `auth.bootstrap` deny `invalid_launch_code`; the already paired tab silently stays signed in with its own device (by design), an incognito window shows "Подключите это устройство — Ссылка запуска недействительна, использована или устарела" (owner's screenshot). Finding fixed: the dashboard's "Последние события" listed the denied attempt as "Устройство подключено" without the "отказано" tag the Журнал page shows; `DashboardPage.tsx` now adds it |
| R1-3 | PASS | 2026-12-06 | Backend restarted 19:13Z (new link printed, never used); the link opened in Edge at 19:19:07Z, ~6 min later → audit `auth.bootstrap` deny `invalid_launch_code`; Edge shows "Подключите это устройство — Ссылка запуска недействительна, использована или устарела" (owner's screenshot) |
| R1-4 | PASS | 2026-12-07 | Workspace "Тест-R1", project "Ремонт склада", tasks "Отправить отчёт" (due 06.12 12:00) and "Позвонить поставщику" (due 07.12 23:00). Dashboard (owner's screenshot): Просрочено 1 — Отправить отчёт; Ближайшие сроки 1 — Позвонить поставщику; Приоритеты на сегодня 2 (overdue + today); Активные проекты 1 — Ремонт склада, 2 открытых задачи. The "отказано" tag now shows on denied events |
| R1-5 | PASS | 2026-12-07 | Language → English, timezone → Europe/Moscow; both JARVIS windows closed (backend and frontend down at 19:35Z), `app_user` held `ui_language` en / `timezone` Europe/Moscow while stopped; after `scripts\dev.ps1` and F5 the UI is in English and Settings shows Europe/Moscow (owner's screenshot) |
| R1-6 | PASS | 2026-12-07 | Owner: red banner on Stop, wrong PIN keeps it, right PIN clears it. Audit: `kill_switch.on` 19:38:32Z; `kill_switch.off` **deny** 19:38:41Z (`/system/resume` 401, wrong PIN); `kill_switch.off` 19:38:56Z (200, right PIN). A first on/off pair at 19:38:00–19:38:24Z was a rehearsal with the right PIN |
| R1-7 | PASS | 2026-12-07 | Fresh link → Edge paired (audit `auth.bootstrap` allow 19:41:01Z, device …VWPSV). Revoked from Chrome Settings → Devices; Edge after F5 shows "Connect this device — This device was revoked or its link expired" (owner's screenshot). Note: all devices are named "Windows", so telling Chrome from Edge in the list relies on "Last seen" and the "this device" tag; naming by browser would help |
| R1-8 | PASS | 2026-12-07 | Auto-lock set to 1 min at 19:45:52Z (`settings.update`); "JARVIS is locked" PIN screen appeared after idling (owner's screenshot); `auth.unlock` allow 19:47:10Z; auto-lock set back to 15 min at 19:47:17Z |
| R1-9 | PASS | 2026-12-07 | DevTools Responsive: 390×740 Settings (owner's screenshots) — bottom navigation with all 6 items, fields and Save fit; 360 px on Dashboard/Tasks/Projects/Settings checked by the owner: "Все четко", no sideways scrolling. 390 px chat and AI-провайдеры also in R2-13 |
| R1-10 | PASS | 2026-12-06 | `netstat`: only `127.0.0.1:8000` listening (checked by Claude) |
| R1-11 | PASS | 2026-12-07 | Checked by Claude: `JARVIS_HOST=0.0.0.0 python -m app.main` exits with code 1 and "JARVIS could not start: refusing to bind to '0.0.0.0': JARVIS binds to 127.0.0.1 only. Set JARVIS_ALLOW_NON_LOOPBACK=1 only for Replit development."; the running backend was not affected |
| R1-12 | PASS | 2026-12-07 | Checked by Claude (`cmdkey /list`, names only): Windows Credential Manager holds `provider.k1ko-claude.api_key@jarvis` and `provider.open-ai.api_key@jarvis` (saved through the UI in R2-2) plus the `jarvis` index entries; the only `.env*` file in the repo is `.env.example` with no keys |
| R1-13 | PASS (after fix) | 2026-12-07 | Backend window closed with the UI open: status turns "Offline", the page keeps working (task list still shown with Retry). First run: Create showed "Internal error" — with the backend down the Vite dev proxy answers a bare 502, which the client mapped to `internal_error`. Fix: `src/api/client.ts` treats a 502/503/504 without the backend's JSON error envelope as a network error; test in `client.test.ts`. Retest: Create → "Network error: backend unreachable" (owner's screenshot). Reloading the page while the backend is down shows the start screen "Backend недоступен" with Retry, as intended |

## 10. Next phase recommendation

1. The owner runs R1-1…R1-13 and records the results here.
2. CI must be green on the PR (backend on Ubuntu and Windows, frontend, e2e, gitleaks).
3. Then "Start Phase 2".

Before or with Phase 2: add ruff + mypy + ESLint to CI, and anchor the audit head hash (with backups in Phase 3).

## Acceptance criteria (Phase 1)

| # | Criterion | Evidence | Result |
|---|-----------|----------|--------|
| 1 | App launches, backend responds, DB via migrations | `test_migrations.py`, `test_health.py`; runtime check §6 | PASS |
| 2 | Settings persist across restarts | `test_settings_persist_across_restart`; `test_kill_switch_survives_restart` | PASS (owner R1-5 pending) |
| 3 | Errors handled and displayed | `test_secrets_and_errors.py` (format, 500 without details); e2e toast on invalid transition and on project delete conflict; `ErrorBoundary.test.tsx` | PASS |
| 4 | No token → 401; foreign Origin → 403 | `test_network.py` (10 endpoints, origin/host/lookalikes, WS) | PASS |
| 5 | `audit/verify` detects tampering | `test_verify_detects_edited_row`, `test_verify_detects_deleted_row`, triggers test | PASS (limitation §7: tail truncation) |
| 6 | Emergency Stop end to end; resume needs the PIN | `test_kill_switch.py` (WS broadcast < 1 s, runs cancelled and blocked); e2e from top bar and Settings | PASS |
| 7 | Task transitions validated; Dashboard shows real today/overdue | `test_tasks.py` (transition table, views, sorting); e2e dashboard test | PASS |
| 8 | e2e clicks every visible button with a working effect | `e2e/phase1.spec.ts` — each control's effect asserted; the final sweep fails on any unexercised visible button, link or select on the five screens | PASS |
| 9 | Migrations up and down | `test_migrations_go_up_down_and_up_again` | PASS |
| 10 | Revoked token → 401 within 1 s incl. open WS; launch code once / 5 min; 127.0.0.1 without token → 401 | `test_auth.py` (revoke, WS close 4401 < 1 s, single use, expiry at 5 min with a fake clock), `test_loopback_client_without_token_is_not_trusted`; e2e real-time sign-out of a second device | PASS |
| 11 | e2e also at 390×844, every visible button reachable | Playwright `phone` project (20/20), plus 44 px touch-target and no-horizontal-scroll checks on every screen | PASS (real phone: Phase 3M) |
| 12 | Refuses non-127.0.0.1 bind unless `JARVIS_ALLOW_NON_LOOPBACK=1` (warning) | `test_network.py` (4 hosts, flag, `main()` exits); runtime check | PASS |

**Scope check:**
- No chat, LLM, memory, `task_dependencies`, Tauri sidecar, tray or hotkeys.
- "Add device" UI is absent (Phase 3M).
- Navigation shows only Dashboard, Tasks, Projects, Activity, Settings.
