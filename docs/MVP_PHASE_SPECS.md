# JARVIS 2.0 — MVP PHASE SPECIFICATIONS (Phases 1–3)

> Work orders for Replit Agent. **Do not start any phase from this file** until the owner sends "Start Phase N" (see LAUNCH_GUIDE.md). Phase 0 is specified separately in PHASE_0_SPEC.md. Shared rules: REPLIT_MASTER_PROMPT.md. Shared stack and security baseline for Phases 1–3: the section below. Accepted decisions D-01, D-02 and open Compliance Gate CG-1: MASTER_BLUEPRINT §20.
>
> D-07 (2026-12-05): Phase 1 is slimmed and phone-ready, Phase 2b is merged into Phase 2, Phase 1b is deferred. Phases 3M (mobile access), 3W (web search lite) and 3L (learning from ratings) follow Phase 3; their scope and acceptance are in DEVELOPMENT_ROADMAP.md, and a detailed work order is written before each starts.
>
> CG-1 reminder for every phase: use synthetic data only; never load real client passports, biometric or sensitive personal data.

## SHARED BASELINE FOR PHASES 1–3

**Stack additions:**
- Phase 1: SQLAlchemy 2 (async) + aiosqlite, Alembic, argon2-cffi, python-ulid, keyring, tzdata; frontend React Router, TanStack Query, i18next, @fontsource fonts, Playwright (dev) — D-09.
- Phase 2: `openai`, `anthropic`, `google-genai` (2b merged into 2, D-07); plus Zustand, react-markdown + rehype-sanitize in the frontend (React Router, TanStack Query and i18next arrived in Phase 1, D-09).
- Phase 3: `sqlite-vec`, numpy, cryptography.

**DB:** one SQLite file, PRAGMAs `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`, `synchronous=NORMAL`. ULID ids; ISO-8601 UTC times. A foreign key may reference only tables created in the same or an earlier phase (DATABASE_SCHEMA.md).

**Dev serving:**
- FastAPI serves `frontend/dist` at `/` and the API at `/api/v1` on one port.
- Desktop-only calls live in `frontend/src/platform/`, with a browser no-op implementation.
- Data dir: `JARVIS_DATA_DIR` (git-ignored).

**Security baseline (from Phase 1, extended each phase):**
- **Per-device auth (D-07; designed for the phone from Phase 1, pairing UI arrives in Phase 3M).**
  - Table `devices`: id, name, `token_hash` (SHA-256 of the device token), created_at, last_seen_at, revoked_at.
  - First device: at startup, dev mode prints a one-time launch URL `…/#launch=<code>` (single use, expires in 5 min). `POST /api/v1/auth/bootstrap` exchanges it for a device token and registers the device.
  - The device token is stored on the device; `POST /api/v1/auth/session` exchanges it plus the PIN (once a PIN is set) for a short-lived session token kept in memory only.
  - Every endpoint except `/health`, `/auth/bootstrap` and `/auth/session` requires `Authorization: Bearer <session token>`.
  - Revoking a device invalidates its sessions immediately. The client IP is never treated as proof of trust.
  - WebSocket auth goes in the first message, never in the URL.
- **PIN (argon2id).** Used for auto-lock (default 15 min), security settings, turning Emergency Stop off, restoring backups and L4 approvals.
- **Origin/Host allow-lists** from `JARVIS_ALLOWED_ORIGINS` and `JARVIS_ALLOWED_HOSTS` (config, never hardcoded). On Replit, include the dev URL. On Windows: `tauri://localhost`, `http://tauri.localhost`, `http://127.0.0.1:*`; from Phase 3M also the laptop's tailnet name `https://<name>.<tailnet>.ts.net`. A mismatch returns 403.
- **Portability (D-08).** No Windows-only import outside `app/platform/` and Windows tools; every path, host, port and origin comes from config; the backend test suite also runs on Ubuntu in CI. A new hard dependency on Windows is a review defect.
- **Network binding.** The backend binds to `127.0.0.1` only, in every phase (the only exception is `JARVIS_ALLOW_NON_LOOPBACK=1` for Replit dev). Remote access exists only through `tailscale serve` (Phase 3M).
- **Redaction.** One `redact()` from Phase 0 is reused by logging, audit and memory.
- **Audit log.**
  - Append-only: triggers block UPDATE and DELETE.
  - SHA-256 hash chain, checked by `GET /api/v1/audit/verify`.
  - Log: auth, settings, secret set/delete (name only), provider changes, Emergency Stop, memory deletions, task status changes, tool calls.
- **Emergency Stop.**
  - `POST /api/v1/system/kill` plus an always-visible red button.
  - Effects: cancel in-flight runs, broadcast over WS, block new runs until `POST /system/resume` with PIN.
  - Must take effect in ≤ 1 s.
- **Workspace isolation.**
  - `workspace_id NOT NULL` on every scoped table.
  - `ScopedRepository` requires `workspace_id` on every query; there is no default.
  - `X-Workspace-Id` header on scoped endpoints.
  - A parametrized cross-workspace leak test covers every repository.
- **Secrets.**
  - Only through `SecretStore`: env vars on Replit, `keyring` on Windows, env/encrypted file on a Linux host (D-08).
  - Never returned by the API, logged, sent to the frontend or put in prompts.
- **Untrusted data.** File, attachment and web content in prompts is wrapped in `<untrusted_data source=… id=…>`; the system prompt treats it as data, never instructions.
- **D-02 groundwork.**
  - A `Level` enum (L0, L1, L2, L4) and a tool registry exist from Phase 2; autonomy mode is a separate field.
  - The MVP has only L0–L1 tools: `time.now`, `context.expand`, `memory.search`, `memory.propose`, `tasks.create` (only when the owner asks).
- **CG-1.** Synthetic data only. Enforcement is specified in Phase 2.

**Report format:** the 10-field format from REPLIT_MASTER_PROMPT.md, saved to `docs/phase-reports/phase-N.md`. Then STOP.

## PHASE 1 — CORE APPLICATION (slimmed and phone-ready, D-07)
**Build:**
- **Alembic tables:** `app_user`, `settings`, `devices`, `audit_log` (+ triggers), `permission_grants` (table only), `workspaces` (with `contains_client_pii`), `projects`, `tasks` (manual list: statuses `inbox, planned, in_progress, waiting, needs_approval, blocked, completed, failed, cancelled`; priority, deadline, description, project, `status_reason`, follow_up). Validate status transitions in the service layer per `docs/TASK_ENGINE.md` §3. `task_dependencies` moves to Phase 9 (D-07).
- **Responsive UI from the start:** every Phase 1 screen works from a 360 px wide viewport (phone) up to desktop; touch targets ≥ 44 px; navigation collapses into a bottom bar or menu on narrow screens. The UI and the API are served from one origin, so the phone needs a single URL.
- **Seed:** only the `Personal` workspace and default settings. The owner creates company workspaces in the UI.
- **Endpoints:** health, auth (bootstrap/session/unlock/pin), devices (list/rename/revoke), system (status/kill/resume), settings, workspaces, projects, tasks (CRUD + views `today`, `overdue`, `waiting`, `blocked`), audit + verify, secrets (names only), and WebSocket `/ws`.
- **Error handling:** a single error format and UI toasts. A failing request never crashes the UI.
- **UI theme:** dark navy/charcoal with subtle blue accents and sparing champagne-gold. Tokens:
  `--bg-0:#0A0E14; --bg-1:#0F1521; --bg-2:#161E2C; --navy:#0E1A2F; --line:#223047; --text:#E7ECF3; --muted:#8C99AD; --accent:#5B8DEF; --accent-dim:#2F5BB7; --gold:#D6BE8A; --warn:#E0A43A; --danger:#E5484D; --ok:#3FB68B`.
  Fonts: Inter and JetBrains Mono. Animations are restrained (≤ 200 ms) and respect `prefers-reduced-motion`. Usability over decoration.
- **Navigation:** Dashboard, AI Chat, Tasks, Projects, Research, Memory, Files, Agents, Activity, Settings. Phase 1 shows only **Dashboard, Tasks, Projects, Activity, Settings**.
- **Always visible:** status indicator, current workspace and the red **Emergency Stop**.
- **Dashboard (real data only):** greeting, system status, active projects, today's priorities, overdue items, upcoming deadlines, recent activity. The other Blueprint widgets appear in later phases.
- **Settings:** language, timezone, PIN, Security (Emergency Stop, audit verify), Devices (list, rename, revoke; "Add device" appears in Phase 3M).
- **Auto-lock** screen.
- **Phase 1b is deferred (D-07)** until after Phase 3L: Tauri sidecar, tray, global Emergency Stop hotkey, autostart by consent. It is not needed for chat, memory or phone access, and it must exist before Phase 4 (Windows Agent).

**Acceptance:**
1. The app launches, the backend responds and the DB initializes via migrations.
2. Settings persist across restarts.
3. Errors are handled and displayed.
4. No token → 401; foreign Origin → 403.
5. `audit/verify` detects tampering.
6. Emergency Stop works end to end; resume requires the PIN.
7. Task status transitions are validated, and the Dashboard shows real today/overdue data.
8. An e2e test clicks every visible button and each one has a working effect.
9. Migrations go up and down.
10. Device auth: a revoked device token gets 401 within 1 s, including on an open WebSocket; a launch code works once and expires after 5 min; a request from 127.0.0.1 without a token gets 401 (IP is not trusted).
11. Responsive: the e2e suite also runs at a 390×844 viewport and every visible button stays reachable and working.
12. The backend refuses to start bound to anything other than 127.0.0.1 unless `JARVIS_ALLOW_NON_LOOPBACK=1` is set explicitly (Replit dev only; logged as a warning).

## PHASE 2 — AI CHAT (three providers; 2b merged in, D-07)
**LLM gateway (`app/llm/`):**
- Internal types: `ChatRequest`, `ChatMessage`, `ToolSpec`, `ToolCall`, `ToolResult`, `ChatChunk`, `ChatResponse`, `Usage`.
- `LLMProvider` protocol: `chat`, `stream`, `embed`, `list_models`, `capabilities`.
- Adapters, all in Phase 2: `OpenAIProvider` (GPT), `AnthropicProvider` (Claude), `GoogleProvider` (Gemini), `OpenAICompatibleProvider` and `FakeLLMProvider` (scripted, deterministic, for tests). Provider-specific formats (tool calling, streaming, errors) stay inside the adapters.

**Model roles** (table `model_roles`, Blueprint §6): `main` (Main Assistant), `reasoning` (Complex Reasoning), `coding`, `research`, `fast` (Fast Tasks), `summarization`, `voice_stt`, `voice_tts`, `embedding`, `vision`.
- **Never hardcode model IDs in code.** They live in the DB, are chosen in the UI, and the list is fetched from the provider API.
- Never assume a model is available: check on startup and hourly, and show the status on the Dashboard.

**Fallback (no silent switching):**
- Each role has a fallback provider/model and a policy:
  - `never` → show the error with a Retry button;
  - `ask` → emit WS `chat.fallback_request`; the user answers via `POST /runs/{id}/fallback` (`once | session | no`);
  - `auto` → switch with a visible label.
- Defaults: `ask` for main/reasoning/coding/research/voice/vision, `auto` for fast/summarization, `never` for embedding.
- Hard overrides:
  - a PII workspace may use only allowed providers;
  - a switch that raises cost more than 3× always asks.
- Triggers: timeout, connection error, 429, 5xx. Never on 400 or content refusals.

**Provider management UI (Settings → AI Providers):** add/remove API keys (stored via `SecretStore`: env on Replit, `keyring` on Windows; never returned, logged, sent to the frontend or put in prompts), enable/disable, set default, select models, assign roles, set fallback and policy, view status, test connection, provider-specific settings, monthly budget (warn at 80%, block at 100%).

**Usage:** write `llm_usage` for every call.

**Chat:**
- Tables `conversations` and `messages`. `messages.client_msg_id` (ULID from the client, unique per conversation): `POST` of a message with an already known `client_msg_id` returns the existing message instead of creating a new one — groundwork for the phone outbox (D-08). WS events `chat.delta`, `chat.tool`, `chat.done`, `assistant.status`, `notification`.
- Cancel, language detection (reply in ru / uz-Latin / en), rolling summary when the window exceeds 40% of the context.
- Attachments: txt, md, pdf, docx, xlsx/csv, images (via the `vision` role), wrapped as untrusted data.
- **CG-1 enforcement:** while setting `compliance.cg1` ≠ `resolved` (default `open`), in workspaces with `contains_client_pii=1`: reject image and PDF attachments with a clear message; detect Uzbek passport numbers and 14-digit PINFL in text → warn, mask before any provider call, never write to memory. Tests use synthetic data only. These are defensive measures, not compliance approval.
- 👍/👎 with an optional comment, plus "edit/correct the answer"; each is written to `feedback_events` (table moved from Phase 3 to Phase 2, D-07) together with the agent, provider, model and role used. Nothing is learned from them yet — this is the data for Phase 3L.
- A collapsible "what I used" block (agent, model, tools).
- Seed the 11 `agent_profiles` from `docs/MASTER_ARCHITECTURE.md` §5.1, with `available_from_phase`. Only **Personal Assistant** is active now.
- The chat lets the user pick the agent (among available ones) and override the model for the conversation.
- Honesty rule in system prompts: never claim an action was performed unless a tool result confirms it. Always distinguish facts, assumptions, suggestions and actions (Blueprint §2.12).

**AI Chat screen** goes live, and the Dashboard gains a provider-status widget.

**Acceptance (Phase 2):**
0. CG-1 enforcement test passes (synthetic passport/PINFL never reach a provider request body; attachment blocked).
1. Messages are sent and received with streaming.
2. Conversations persist.
3. Errors are displayed clearly.
4. A provider connection is verified by the Test button.
5. No secret leakage anywhere (grep test over API responses, logs, WS frames and the DB).
6. Policy `ask`: no reply is sent via another provider without consent (test with a failing main).
7. A role change applies without restart.
8. Budget at 100% → `budget_exceeded`.
9. Emergency Stop cancels a streaming run within 1 s.
10. Contract tests (respx) for the OpenAI, Anthropic and Google adapters cover chat, streaming, tool-call round-trip and error→fallback behavior. Plus one live test per provider key the owner has supplied; report which were run.
11. A rating or correction is stored in `feedback_events` with message, provider, model and role, and survives a restart.

## PHASE 3 — MEMORY
Follow `docs/MEMORY_ARCHITECTURE.md` exactly.
- **Tables:** `memory_items` (with `type` and Blueprint `category`: personal, business, project, operational, knowledge), `memory_fts` (FTS5, `unicode61 remove_diacritics 2`) and `memory_vec` (sqlite-vec). `feedback_events` already exists from Phase 2.
- **`VectorStore`** with `SqliteVecStore` and an automatic `NumpyVectorStore` fallback. Show the active store in `/health`. Re-index when the embedding model changes.
- **Pipeline:** identify → classify → temporary vs persistent → duplicates → contradictions → confidence/usefulness → policy → persist (one transaction) → audit → owner review.
  - Secret scan drops secrets and warns the user.
  - Data from web or documents always goes to `pending_review`.
  - Cap of 20 automatic active writes per day per workspace.
  - Runs asynchronously; never blocks the chat.
- **Retrieval:** hybrid FTS ∪ vector, `workspace_id` required, active and valid only; scoring and MMR per the doc; 1500-token budget; a `<memory>` block whose lines show type, category, date, source and confidence.
- **Commands** in ru/uz/en: remember / forget (show candidates, confirm) / what do you remember.
- **Memory screen:** search; filters by category, type, status, source, project and date; status badges; edit with version history; soft delete plus "delete forever"; review queue; export JSON/MD. The Dashboard gains a memory-status widget.
- **Backups:**
  - Daily, and before every migration; SQLite online backup.
  - Zip with a manifest, encrypted with AES-256-GCM using an Argon2id key derived from a backup password stored in SecretStore.
  - Rotation: 7 daily and 4 weekly.
  - Verify with `integrity_check` plus manifest counts.
  - Restore (PIN) starts in safe mode.
  - UI under Settings → Backup.

**Acceptance:**
1. Useful information persists across sessions.
2. It is not visible from another workspace.
3. Retrieval is relevant: a 30-question fixture set reaches top-5 accuracy ≥ 80%; report the number.
4. Memory can be edited (versioned) and removed (found by neither FTS nor vector search).
5. No uncontrolled growth: a 100-message casual dialogue produces ≤ 5 active items, and repeated facts create no duplicates.
6. Secrets are never stored.
7. A backup→restore round-trip preserves all counts, and a wrong password gives a clear error.

## PHASE 3M — MOBILE ACCESS (work order, D-07, D-08)

Scope and acceptance are in DEVELOPMENT_ROADMAP.md (Phase 3M) and SECURITY_ARCHITECTURE.md §2a–2c. This is the work order. Owner choices still open are marked **[owner]**; until the owner answers, the safest default shown is used.

**Already there (Phases 1–3), reused as is:** per-device tokens, sessions, PIN with throttling and auto-lock; device list, rename and revoke (sessions and WebSockets dropped at once); Origin/Host allow-lists from config; backend bound to 127.0.0.1; `client_msg_id` de-duplication for chat messages; live updates over one WebSocket per tab; Emergency Stop; phone layout 390×844 checked by Playwright.

### Part 1 — pairing and access over Tailscale
- **Pairing code:** `POST /api/v1/devices/pairing` (unlocked session + PIN) issues a code: single use, 5 minutes, at most one live code (a new one cancels the old). It is exchanged by the existing `POST /auth/bootstrap`; launch codes keep working. Audit `device.pairing_issued`, `auth.bootstrap`.
- **Settings → Devices → «Добавить устройство»:** QR with the link `https://<laptop>.<tailnet>.ts.net/#pair=<code>`, «Скопировать ссылку», a 5-minute countdown; the dialog closes by itself when the new device connects, and closing it cancels the code. QR is drawn in the browser by one new frontend dependency (MIT licence, works without network). The new device is named after its system («iPhone») and asks for the PIN; it can be renamed in Settings. The Home Screen app on iPhone keeps its own storage, separate from Safari, so a `#pair=` link opened in a Safari tab on iPhone is **not** used up there: the page offers to copy the link, install the app and paste the link into it (any unpaired screen has a «Ссылка подключения» field); «Подключить здесь, в Safari» pairs the tab instead.
- **Tailnet address in config:** one setting `JARVIS_TAILNET_HOST` (e.g. `zenbook.tail1234.ts.net`) adds `https://<host>` to the allowed origins and `<host>` to the allowed hosts. Never hardcoded; empty = phone access off.
- **Exposure guard:** `scripts\tailscale-check.ps1` reads `tailscale serve status --json` and `tailscale funnel status`; it fails on Funnel, on any target other than `http://127.0.0.1:<port>`, and on a backend not bound to loopback. `/health` gains `remote_access: off | tailnet`. A config test keeps `0.0.0.0` impossible without `JARVIS_ALLOW_NON_LOOPBACK`.
- **Revoke ≤ 1 s:** already true for sessions; a test measures it, and the phone shows «Устройство отключено» and goes to the pairing screen.
- **PWA:** web manifest (name, icons, standalone, theme), service worker that caches only the app shell (HTML, JS, CSS, fonts, icons), never API responses. «Установить на экран» hint for iPhone and Android.
- **The owner's phone is an iPhone (17 Pro Max, answered 2026-12-07).** The PWA is installed from Safari (Поделиться → «На экран „Домой“»); its storage is kept as long as the icon stays (Safari tabs alone may lose site data after 7 days without use, so the offline cache is offered only in the installed app). Tailscale for iOS with «VPN On Demand». Checks run in Playwright WebKit at the iPhone 17 Pro Max viewport besides Chromium 390×844.
- **Live sync check:** a message sent from one device appears on another without reload (two-client test).

### Part 2 — offline mode on the phone
- **Encrypted cache** in IndexedDB (AES-256-GCM via WebCrypto). The key is derived from the PIN and a random per-device salt with PBKDF2-SHA-256 (600 000 iterations) and kept only in memory while unlocked. Contents: the last 20 conversations of workspaces **without** `contains_client_pii`, tasks, the memory list read-only. Never: PII workspaces, secrets, attachments, audit log.
- **[owner] PIN length for the offline cache.** A 4-digit PIN has 10 000 values: a stolen phone's cache can be opened by trying them all in minutes, whatever the iteration count. Default: the offline cache is on only with a PIN of **6 digits or more**; with a shorter PIN the phone works online only and Settings says why.
- **Outbox:** only new chat messages and new tasks, each with a ULID `client_msg_id` made on the phone; sent in order once the laptop is reachable; statuses «в очереди» → «отправлено» → «ответ получен». Tasks gain `client_task_id` (migration `0004_phase3m_mobile`, unique; a repeat returns the stored task).
- **Never queued:** approvals, Emergency Stop, settings, PIN, devices, memory edits, anything above L1. Offline these buttons say «нужна связь с ноутбуком».
- **Banner** «Ноутбук недоступен — работаю офлайн» when `/health` fails; automatic retry with back-off.
- **Wipe:** after 5 wrong PINs in a row, on 401 `device_revoked` at the next contact, after 30 days without contact, and by «Выйти и стереть данные».
- *Done (D-21):* `GET /api/v1/offline/snapshot` gives the phone one read-only copy with client-data workspaces left out on the laptop (and dropped again on the phone); the phone seals it with the PIN key in IndexedDB (`src/offline`). Offline mode is switched on per device in Settings (PIN asked) and works only in the Home Screen app on iPhone. Offline the app opens with the PIN checked against the copy; outbox items show «в очереди» → «отправлено» → «ответ получен». A revoked device answers `401 unauthorized` (no separate code): that wipes the copy.

### Part 3 — autostart, power, portability
- **`scripts\install-autostart.ps1`:** a Task Scheduler task "At startup" under the owner's account, restart every minute up to 3 times, no admin rights for JARVIS itself; `scripts\uninstall-autostart.ps1` removes it. The backend serves the built frontend, so one process is enough. *Done (D-20):* Task Scheduler's own restart setting covers only a task that fails to start, not a backend that stops later (checked on the laptop), so the task runs `python -m app.ops.supervise`, which restarts the backend after a minute, at most 3 times in 10 minutes; the laptop browser uses `http://127.0.0.1:8000` once autostart is on.
- **[owner] Start before Windows sign-in.** Running "whether the user is logged on or not" needs the owner's Windows password stored in the task by Windows, and the API keys in Windows Credential Manager may not be readable before sign-in (D-08 fallback). Default: try "at startup" first; if keys are not readable then, fall back to "at sign-in" and record it in the report.
- **Power:** `scripts\power-settings.ps1` shows the current values and, only when the owner runs it, sets: no sleep on AC power, closing the lid on AC does nothing. Nothing is changed silently. *Done (D-20):* `-Apply` also sets "never hibernate" on AC, keeps battery values, and saves the old values for `-Undo`.
- **Owner checklist** `docs/phase-reports/phase-3m-owner-steps.md`: Tailscale on the laptop (unattended mode) and on the phone, `tailscale serve`, `JARVIS_TAILNET_HOST`, pairing, PWA install, autostart, power.
- **Portability (acceptance 10):** a CI job on Ubuntu creates data, makes a backup, restores it into a fresh data folder, starts the backend and compares `/health`, row counts and the device list. *Done (D-20):* `python -m app.ops.portability_check`, job «Portability» in CI; it also compares tasks and memory and runs on Windows.

**Order of work:** Part 1 → owner checks on the real phone → Part 2 → owner checks → Part 3 → owner checks → report `docs/phase-reports/phase-3m.md`, PR `phase-3m/mobile` → `main` (the owner merges).

**Tests:** backend pytest for pairing (single use, 5 min, one live code), tailnet allow-list, revoke timing, `client_task_id` idempotency, exposure guard; vitest for the crypto cache (wrong PIN cannot read, wipe rules, PII never cached) and the outbox (order, exactly once, never-queued actions); Playwright phone project for pairing, offline banner, queued messages delivered after reconnect; CI job for the Linux restore. Acceptance 1, 2 and 9 need the real phone and the laptop and are owner checks.
