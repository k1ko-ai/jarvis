# JARVIS 2.0 — MVP PHASE SPECIFICATIONS (Phases 1–3)

> Work orders for Replit Agent. **Do not start any phase from this file** until the owner sends "Start Phase N" (see LAUNCH_GUIDE.md). Phase 0 is specified separately in PHASE_0_SPEC.md. Shared rules: REPLIT_MASTER_PROMPT.md. Shared stack and security baseline for Phases 1–3: the section below. Accepted decisions D-01, D-02 and open Compliance Gate CG-1: MASTER_BLUEPRINT §20.
>
> CG-1 reminder for every phase: use synthetic data only; never load real client passports, biometric or sensitive personal data.

## SHARED BASELINE FOR PHASES 1–3

**Stack additions:**
- Phase 1: SQLAlchemy 2 (async) + aiosqlite, Alembic, argon2-cffi, python-ulid.
- Phase 2: `openai`; Phase 2b: `anthropic`, `google-genai`; plus TanStack Query, Zustand, React Router, react-markdown + rehype-sanitize, i18next (ru default, en, uz) in the frontend.
- Phase 3: `sqlite-vec`, numpy, cryptography.

**DB:** one SQLite file, PRAGMAs `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`, `synchronous=NORMAL`. ULID ids; ISO-8601 UTC times. A foreign key may reference only tables created in the same or an earlier phase (DATABASE_SCHEMA.md).

**Dev serving:**
- FastAPI serves `frontend/dist` at `/` and the API at `/api/v1` on one port.
- Desktop-only calls live in `frontend/src/platform/`, with a browser no-op implementation.
- Data dir: `JARVIS_DATA_DIR` (git-ignored).

**Security baseline (from Phase 1, extended each phase):**
- **Session token auth.**
  - At startup, generate a random token. Dev mode prints a one-time launch URL `…/#launch=<code>`.
  - The frontend exchanges the code via `POST /api/v1/auth/bootstrap` and keeps the token in memory only.
  - Every endpoint except `/health` and `/auth/bootstrap` requires `Authorization: Bearer`.
  - WebSocket auth goes in the first message, never in the URL.
- **PIN (argon2id).** Used for auto-lock (default 15 min), security settings, turning Emergency Stop off, restoring backups and L4 approvals.
- **Origin/Host allow-lists** from `JARVIS_ALLOWED_ORIGINS` and `JARVIS_ALLOWED_HOSTS`. On Replit, include the dev URL. On Windows: `tauri://localhost`, `http://tauri.localhost`, `http://127.0.0.1:*`. A mismatch returns 403.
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
  - Only through `SecretStore`: env vars on Replit, `keyring` on Windows.
  - Never returned by the API, logged, sent to the frontend or put in prompts.
- **Untrusted data.** File, attachment and web content in prompts is wrapped in `<untrusted_data source=… id=…>`; the system prompt treats it as data, never instructions.
- **D-02 groundwork.**
  - A `Level` enum (L0, L1, L2, L4) and a tool registry exist from Phase 2; autonomy mode is a separate field.
  - The MVP has only L0–L1 tools: `time.now`, `context.expand`, `memory.search`, `memory.propose`, `tasks.create` (only when the owner asks).
- **CG-1.** Synthetic data only. Enforcement is specified in Phase 2.

**Report format:** the 10-field format from REPLIT_MASTER_PROMPT.md, saved to `docs/phase-reports/phase-N.md`. Then STOP.

## PHASE 1 — CORE APPLICATION
**Build:**
- **Alembic tables:** `app_user`, `settings`, `audit_log` (+ triggers), `permission_grants` (table only), `workspaces` (with `contains_client_pii`), `projects`, `tasks` (manual list: statuses `inbox, planned, in_progress, waiting, needs_approval, blocked, completed, failed, cancelled`; priority, deadline, description, project, `status_reason`, follow_up) and `task_dependencies`. Validate status transitions in the service layer per `docs/TASK_ENGINE.md` §3.
- **Seed:** only the `Personal` workspace and default settings. The owner creates company workspaces in the UI.
- **Endpoints:** health, auth (bootstrap/unlock/pin), system (status/kill/resume), settings, workspaces, projects, tasks (CRUD + views `today`, `overdue`, `waiting`, `blocked`), audit + verify, secrets (names only), and WebSocket `/ws`.
- **Error handling:** a single error format and UI toasts. A failing request never crashes the UI.
- **UI theme:** dark navy/charcoal with subtle blue accents and sparing champagne-gold. Tokens:
  `--bg-0:#0A0E14; --bg-1:#0F1521; --bg-2:#161E2C; --navy:#0E1A2F; --line:#223047; --text:#E7ECF3; --muted:#8C99AD; --accent:#5B8DEF; --accent-dim:#2F5BB7; --gold:#D6BE8A; --warn:#E0A43A; --danger:#E5484D; --ok:#3FB68B`.
  Fonts: Inter and JetBrains Mono. Animations are restrained (≤ 200 ms) and respect `prefers-reduced-motion`. Usability over decoration.
- **Navigation:** Dashboard, AI Chat, Tasks, Projects, Research, Memory, Files, Agents, Activity, Settings. Phase 1 shows only **Dashboard, Tasks, Projects, Activity, Settings**.
- **Always visible:** status indicator, current workspace and the red **Emergency Stop**.
- **Dashboard (real data only):** greeting, system status, active projects, today's priorities, overdue items, upcoming deadlines, recent activity. The other Blueprint widgets appear in later phases.
- **Settings:** language, timezone, PIN, Security (Emergency Stop, audit verify).
- **Auto-lock** screen.
- **Phase 1b (Windows only — prepare, don't claim):** Tauri project files and the sidecar launch protocol (`--port 0 --launch-code`, first stdout line `{"port":…,"ready":true}`). The owner builds and tests it on the Zenbook per `docs/DEPLOYMENT_GUIDE_WINDOWS.md`.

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

## PHASE 2 — AI CHAT (+ 2b)
**LLM gateway (`app/llm/`):**
- Internal types: `ChatRequest`, `ChatMessage`, `ToolSpec`, `ToolCall`, `ToolResult`, `ChatChunk`, `ChatResponse`, `Usage`.
- `LLMProvider` protocol: `chat`, `stream`, `embed`, `list_models`, `capabilities`.
- Phase 2 adapters: `OpenAIProvider`, `OpenAICompatibleProvider` and `FakeLLMProvider` (scripted, deterministic, for tests).
- Phase 2b adapters: `AnthropicProvider` and `GoogleProvider`.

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
- Tables `conversations` and `messages`; WS events `chat.delta`, `chat.tool`, `chat.done`, `assistant.status`, `notification`.
- Cancel, language detection (reply in ru / uz-Latin / en), rolling summary when the window exceeds 40% of the context.
- Attachments: txt, md, pdf, docx, xlsx/csv, images (via the `vision` role), wrapped as untrusted data.
- **CG-1 enforcement:** while setting `compliance.cg1` ≠ `resolved` (default `open`), in workspaces with `contains_client_pii=1`: reject image and PDF attachments with a clear message; detect Uzbek passport numbers and 14-digit PINFL in text → warn, mask before any provider call, never write to memory. Tests use synthetic data only. These are defensive measures, not compliance approval.
- 👍/👎; a collapsible "what I used" block (agent, model, tools).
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

**Acceptance (Phase 2b):** contract tests (respx) for all adapters covering chat, streaming, tool-call round-trip and error→fallback behavior. Plus one live test per provider key the owner has supplied; report which were run.

## PHASE 3 — MEMORY
Follow `docs/MEMORY_ARCHITECTURE.md` exactly.
- **Tables:** `memory_items` (with `type` and Blueprint `category`: personal, business, project, operational, knowledge), `memory_fts` (FTS5, `unicode61 remove_diacritics 2`), `memory_vec` (sqlite-vec) and `feedback_events`.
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
