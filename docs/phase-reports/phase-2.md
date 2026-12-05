# Phase 2 report — JARVIS 2.0 (AI Chat, three providers)

Date: 2026-12-06 · Branch: `phase-2/chat` · Implemented by Claude on the owner's Zenbook (Windows 11)
Status: **automated acceptance complete — waiting for the owner's manual checks R2-1…R2-15 (R2-15: live provider tests)**

## 1. Summary

Phase 2 per MVP_PHASE_SPECS (2b merged in, D-07). Implementation choices are recorded as D-10…D-13.

- **LLM gateway (`app/llm/`):**
  - Internal types and the `LLMProvider` protocol.
  - Adapters: OpenAI, Anthropic, Google, OpenAI-compatible and a scripted `FakeLLMProvider`.
  - Errors are normalised into kinds, and the kind decides whether a fallback is allowed.
- **Providers:**
  - Management API: keys go to SecretStore and are never returned.
  - Ten model roles with a fallback and a policy each.
  - Per-provider and global monthly budgets (80% warns, 100% blocks); owner-entered prices.
  - CG-1 provider allow-list.
  - Model availability checked at startup and hourly; `llm_usage` row for every call.
- **Chat:**
  - Conversations and messages with `client_msg_id` idempotency; WS streaming (`chat.delta/tool/done`, `assistant.status`, `notification`).
  - Cancel, retry, reply in the owner's language (ru / uz-Latin / en), rolling summary at 40% of the context.
  - Attachments wrapped as untrusted data.
  - CG-1 masking of passport numbers and PINFL before any provider call; images and PDFs blocked in PII workspaces.
  - Fallback broker (`ask` / `auto` / `never`; consent `once` / `session` / `no`).
  - 👍/👎/correction into `feedback_events`; a "what I used" block.
  - 11 agent profiles seeded; only Personal Assistant is available. One tool, `tasks.create`, only on an explicit request.
- **Frontend:**
  - AI Chat screen.
  - Settings → AI providers (`/settings/ai`).
  - Dashboard provider widget.
- **Tooling:**
  - ruff, mypy and ESLint in CI.
  - `scripts\set-secret.ps1` (hidden-prompt key entry).
  - Opt-in live provider tests.
  - CI job timeouts.

## 2. Files created

- **Backend:**
  - `app/llm/` (types, base, errors, sdk_errors, factory, fake, openai/anthropic/google providers)
  - `app/chat/` (runner, context, summary, fallback, tools, cg1, language, attachments)
  - `app/agents/profiles.py`
  - `app/api/` (providers, chat)
  - `app/services/` (providers, usage, llm_registry)
  - `app/ops/set_secret.py`
  - `db/migrations/versions/0002_phase2_chat.py`
- **Backend tests:**
  - test_llm_fake, test_llm_contracts (+ `llm_wire.py`, recorded wire formats), test_providers, test_chat (+ `chat_helpers.py`), test_chat_units, test_set_secret_cli
  - **test_llm_live** (opt-in, skipped by default)
- **Frontend:**
  - `src/api/ai.ts`
  - `src/chat/` (Markdown, useChatLive)
  - `src/ws/liveBus.ts`
  - `src/components/BudgetMeter.tsx`
  - `src/pages/` (ChatPage, AiProvidersPage)
  - `eslint.config.js`
- **Frontend tests:** `src/chat/Markdown.test.tsx`; `e2e/phase2.spec.ts`.
- **Scripts and docs:**
  - `scripts/set-secret.ps1`
  - `docs/phase-reports/phase-2-owner-steps.md`
  - this report

## 3. Files modified

- **Backend:**
  - `app/main.py`: lifespan with the hourly provider check, upload purge and graceful run shutdown.
  - `app/runtime.py`, `app/core/runs.py`: `RunRegistry.shutdown`.
  - `app/db/models.py`, `app/db/engine.py`: `BEGIN IMMEDIATE`.
  - `app/repositories/scoped.py`, `app/services/settings.py`: `compliance.cg1`, global budget.
  - `app/security/redaction.py`, `app/core/errors.py`: Phase 2 error codes.
  - `app/platform/secrets.py`, `app/config.py`, `pyproject.toml`: pypdf, python-docx, openpyxl, SDKs, ruff, mypy.
  - Phase 1 routers and tests: lint baseline only, no behaviour change.
- **Frontend:**
  - `App.tsx`: routes; Chat and AI providers are lazy-loaded.
  - `AppShell`: the "AI-чат" nav item.
  - `DashboardPage`, `SettingsPage`, `api/types.ts`, `api/client.ts`.
  - `useLiveEvents`, `WorkspaceProvider`, `AuthProvider`.
  - i18n ru/en/uz, `app.css`, `package.json`: react-markdown, remark-gfm, rehype-sanitize, ESLint.
  - `e2e/server.py`, `e2e/helpers.ts`, `e2e/phase1.spec.ts`.
- **CI and scripts:**
  - `.github/workflows/ci.yml`: lint steps, job timeouts.
  - `scripts/test.ps1`, `scripts/test.sh`: lint before tests.
- **Docs:**
  - CHANGELOG_DECISIONS: D-10…D-13.
  - DATABASE_SCHEMA: Phase 2 columns and tables.
  - API_SPECIFICATION: providers, chat, uploads (raw body + `X-File-Name`).
  - LAUNCH_GUIDE: keys.

## 4. Architecture changes

All of these are recorded in CHANGELOG_DECISIONS.

- **D-10, schema and API.** Roles exist before any key, with model and provider nullable. An unassigned role is a clear `provider_not_configured` error, never a silent choice. `feedback_events` is the only source of ratings. Uploads are temporary (24 h).
- **D-11, SDK findings.**
  - The current SDKs use `httpx2`, which respx cannot intercept. Contract tests inject a `MockTransport` and replay recorded SSE/JSON instead; respx from the spec is superseded.
  - Anthropic ignores `temperature`.
  - Error messages carry only the kind and status, never the provider's response body.
- **D-12, chat runtime.**
  - Fallback happens only before any text has streamed in that round.
  - The 3× cost rule applies only when both prices are known.
  - A PII workspace never falls back outside its allow-list.
  - One reply at a time per conversation.
  - Uploads take a raw body.
  - No transaction is held while streaming or waiting for consent.
  - Messages are ordered by `rowid`.
- **D-13, frontend.**
  - No Zustand: TanStack Query plus an in-tab WS bus.
  - Sanitised markdown; images in model output are shown as links, never loaded.
  - Closing the fallback question counts as "No".
  - The e2e suite runs with Fake providers.
- **Code-splitting (this commit).** ChatPage, which carries the markdown renderer, and AiProvidersPage load on first visit. The main bundle is now 429 kB (was >500 kB and triggered Vite's warning); Chat is 183 kB and AI providers 15 kB.
- **Defect fixed during the phase:** the backend could hang on shutdown while a chat run (rolling summary) waited on a disposed DB connection. `RunRegistry.shutdown(grace_s=5)` now cancels runs and waits for them before `engine.dispose()`. Covered by `test_shutdown_waits_for_cancelled_runs_to_finish`.

## 5. Tests run (exact commands, Windows 11, Python 3.12.10, Node 26.14.0)

```
backend:  .venv\Scripts\python.exe -m ruff check . ; -m ruff format --check . ; -m mypy
          .venv\Scripts\python.exe -m pytest tests          (run 3× to rule out flakiness)
frontend: npm run lint ; npx tsc --noEmit ; npx vitest run ; npx vite build
          npx playwright test            (projects: desktop 1280×800, phone 390×844)
CI:       GitHub Actions run 47557208668 on a373ca1 — backend (Ubuntu, Windows), frontend, e2e, gitleaks
```

## 6. Test results

| Suite | Passed | Failed | Skipped |
|-------|--------|--------|---------|
| Backend pytest | 323 | 0 | 6 (live provider tests, opt-in) |
| ruff / mypy / ESLint / tsc | clean | — | — |
| Frontend vitest | 12 | 0 | 0 |
| Vite build | ok, no chunk-size warning | — | — |
| Playwright e2e | 70 (35 desktop + 35 phone) | 0 | 0 |
| GitHub Actions (a373ca1) | 5 of 5 jobs green | 0 | — |

**CI history on the branch:**
- `d535c95` is still shown as "in progress". That commit had the shutdown hang fixed in `a18be7f`, and the job will stop at GitHub's 6-hour limit. Jobs now have a 10–25 min timeout, so a hang fails fast.
- `3c89188` failed e2e because the browser suite was updated in the next commit.

**The e2e suite found five real UI defects, all fixed:**
1. The "Enabled" and CG-1 allow-list toggles could send the opposite value.
2. On a phone, the "Нет" button of the fallback question was off-screen.
3. "+ Новый чат" could be pressed before the workspace loaded.
4. Role statuses showed raw English words.
5. The fallback reason was shown as a code (`server_error`).

**Live provider tests (acceptance 10, second part):** none run yet, because the owner has not supplied keys. See R2-14.

## 7. Known limitations

- **Live providers untested.** Real OpenAI/Anthropic/Google traffic has only been replayed from recorded wire formats, never sent. R2-14 closes this per key.
- **Fallback after partial output:** once text has streamed, a failure shows the error with Retry instead of switching (D-12). This is intended, so a reply is never stitched from two models.
- **Budget** is enforced only for models whose prices the owner has entered. Other calls are counted in tokens and labelled "budget not enforced". Also set a hard limit in the provider's console.
- **Consent `session`** is kept in memory, so after a backend restart JARVIS asks again.
- **Language detection** is heuristic (D-10 (8)). Very short messages keep the previous language.
- **Phone outbox:** only the server side (`client_msg_id` de-duplication) exists. The offline queue is Phase 3M.
- **CG-1:** these measures are defensive, not compliance approval. Real client data is not allowed while `compliance.cg1` = `open`.
- **Tools:** only `tasks.create`, and only when the owner explicitly asks.
- **Dependencies:** `npm audit` reports one moderate advisory in `i18next` (prototype pollution in a helper JARVIS does not call). Update deferred.
- **Test warnings:** the Starlette/httpx TestClient deprecation (test-only) remains.

## 8. Security considerations

- **Keys:**
  - Keys are written to SecretStore only (Windows Credential Manager), from the UI or `set-secret.ps1` with a hidden prompt.
  - The API returns only "key saved / no key"; the key field in the UI is write-only.
  - `test_streaming_reply_persists_and_leaks_no_secret` searches API responses, WS frames, a full DB dump and the log file for the synthetic key.
  - Contract tests assert each key travels only in its auth header.
- **Prompts:** keys and secrets never enter prompts. Provider error bodies are not logged or shown (D-11).
- **Model output:**
  - Rendered through rehype-sanitize; raw HTML is dropped.
  - Images become links (no tracking pixels).
  - Attachments are wrapped as untrusted data, and the wrapper cannot be closed from inside (`test_wrap_untrusted_cannot_be_escaped`).
- **CG-1:**
  - Synthetic passport and PINFL numbers are masked before storage and before any provider request body (`test_cg1_masks_before_any_provider_call_and_blocks_files`).
  - Images and PDFs are blocked in PII workspaces.
  - A PII workspace only reaches allow-listed providers, including as a fallback.
- **No silent switching:** with policy `ask`, nothing is sent to another provider without consent, and closing the dialog means "No".
- **Emergency Stop:** cancels streaming runs within 1 s and blocks new ones; a graceful shutdown waits for cancelled runs.
- **Workspace isolation:** conversations and messages are scoped, with cross-workspace tests.

## 9. Manual Windows tests required (owner, Zenbook)

Use synthetic data only (CG-1). The owner-facing Russian version of this list is in `phase-2-owner-steps.md`, step 5.

| # | Check | Expected |
|---|-------|----------|
| R2-1 | `git checkout phase-2/chat`, `scripts\setup.ps1`, `scripts\test.ps1` | `ALL TESTS PASSED` |
| R2-2 | `scripts\dev.ps1`, sign in. Settings → AI-провайдеры → "Добавить провайдера" (e.g. id `openai`, type OpenAI, key pasted into the form) → "Проверить связь" | "Связь есть: моделей — N"; the key is never shown again; Credential Manager has `jarvis` / `provider.openai.api_key` |
| R2-3 | Roles table: Основной чат → this provider and a model from the list → "Сохранить роли". Without restarting, open AI-чат and ask a question in Russian | The reply streams word by word; "Что я использовал" shows the provider, model and role |
| R2-4 | Ask in Uzbek (Latin) and in English | Each reply comes in the same language |
| R2-5 | Close the backend window, `dev.ps1` again, sign in, open AI-чат | Conversations and messages are all there |
| R2-6 | Ask for a long text (e.g. "напиши рассказ на 1500 слов"); while it streams, press "Остановить" | Streaming stops; the partial text stays, marked "Остановлено"; "Повторить" works |
| R2-7 | Same long request; while it streams, press Emergency Stop in the top bar | Stops within ~1 s; new messages are refused until Resume with the PIN |
| R2-8 | Fallback with consent: add a provider of type "OpenAI-совместимый" with id `broken`, base URL `http://127.0.0.1:9/v1`, any key. Roles: Основной чат → `broken`, any model name; fallback → your real provider and model; policy "Спросить меня". Send a message | The question "Переключиться на резервную модель?" appears; "Нет" → error with Retry; send again → "Да, в этот раз" → the reply comes from the fallback model with the label "Ответила резервная модель…". Afterwards restore the main role and delete `broken` |
| R2-9 | Enter prices for your model, then set the provider budget to `0.01` and send a few messages | First "Израсходовано 80%+" (toast and meter), then "Месячный бюджет AI исчерпан" and the message is refused. Then set the budget back |
| R2-10 | Create a workspace with "Содержит персональные данные клиентов". On the AI-провайдеры page, check your provider in "Пространства с данными клиентов". In that workspace send: `Паспорт AA1234567, ПИНФЛ 31234567890123` | Toast "Номера паспорта/ПИНФЛ скрыты…"; the stored message shows masked numbers. Attaching any PDF or image → refused with a CG-1 message |
| R2-11 | On a reply: 👍, then 👎, then "Исправить ответ" with a corrected text. Restart the backend | Thanks toast each time; after the restart the last rating is still highlighted |
| R2-12 | Attach a `.txt` and a `.docx` (synthetic content) and ask about them | The reply uses the content |
| R2-13 | DevTools → device toolbar 390 px: AI-чат and AI-провайдеры | Bottom navigation includes AI-чат; everything is reachable; no sideways scrolling |
| R2-14 | Wi-Fi off, send a message; Wi-Fi on, "Повторить" | A clear error ("Провайдер недоступен") with "Повторить"; after reconnecting the retry works |
| R2-15 | Live adapter test for each key you have (cost < $0.01): set `$env:JARVIS_LIVE_TESTS='1'` and `$env:JARVIS_LIVE_MODEL_OPENAI='<model id from the list>'` (likewise `_ANTHROPIC`, `_GOOGLE`), then run `.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_llm_live.py -v -o addopts=""` | `passed` for each provider whose key and model you set; the others `skipped`. Send the PASSED/SKIPPED lines (they contain no key) |

## 10. Next phase recommendation

1. The owner runs R1-1…R1-13 and R2-1…R2-15 and reports the failures. The results are recorded in `phase-1.md` and here.
2. CI must be green on PR #5 (backend on Ubuntu and Windows, frontend, e2e, gitleaks). The owner merges after the manual checks.
3. Then "Start Phase 3" (Memory).

Before or with Phase 3:
- Anchor the audit head hash in the backup manifest.
- Update `i18next` once a fixed release is out.

## Acceptance criteria (Phase 2)

| # | Criterion | Evidence | Result |
|---|-----------|----------|--------|
| 0 | CG-1: synthetic passport/PINFL never reach a provider request body; attachment blocked | `test_cg1_masks_before_any_provider_call_and_blocks_files`, `test_cg1_masks_text_attachments`, `test_pii_workspace_only_uses_allowed_providers`, `test_cg1_*` units | PASS (owner R2-10 pending) |
| 1 | Messages sent and received with streaming | `test_streaming_reply_persists_and_leaks_no_secret`; e2e "chat streams a sanitised Markdown reply and shows what was used" | PASS (live R2-3) |
| 2 | Conversations persist | `test_conversation_survives_restart` | PASS (owner R2-5) |
| 3 | Errors displayed clearly | `test_provider_error_is_saved_and_retry_works`, `test_unassigned_role_is_a_clear_error`, `test_never_policy_shows_the_error`; e2e Stop/Retry and the fallback "Нет" → error with Retry; translated error codes ru/en/uz | PASS |
| 4 | Test button verifies a provider | `test_test_button_lists_models_and_sets_status`, `test_test_without_key_reports_auth_error`; e2e | PASS (live R2-2) |
| 5 | No secret leakage (API, logs, WS frames, DB) | `test_streaming_reply_persists_and_leaks_no_secret`, `test_key_goes_to_secret_store_and_never_comes_back`, `test_key_travels_only_in_auth_header`, `test_set_secret_cli` | PASS |
| 6 | `ask`: no reply via another provider without consent | `test_ask_policy_never_switches_without_consent`, `test_ask_policy_with_consent_once`, `test_auto_policy_still_asks_when_cost_rises_more_than_3x`, `test_no_fallback_on_400_auth_or_refusal`; e2e fallback dialog | PASS (owner R2-8) |
| 7 | Role change applies without restart | `test_role_change_applies_without_restart`, `test_roles_assignment_availability_and_no_restart` | PASS |
| 8 | Budget at 100% → `budget_exceeded` | `test_budget_at_100_percent_blocks`, `test_global_budget_warning_at_80_percent`, `test_budget_and_pricing` | PASS (owner R2-9) |
| 9 | Emergency Stop cancels a streaming run within 1 s | `test_emergency_stop_cancels_a_streaming_run_within_1s`, `test_shutdown_waits_for_cancelled_runs_to_finish` | PASS (owner R2-7) |
| 10 | Contract tests for OpenAI, Anthropic, Google (chat, streaming, tool round-trip, error→fallback) + one live test per supplied key | `test_llm_contracts.py` (all three + OpenAI-compatible, via `httpx2.MockTransport` per D-11); live: `test_llm_live.py` | Contract PASS · **live: not run — no keys supplied yet** (R2-15) |
| 11 | Rating/correction stored with message, provider, model, role; survives restart | `test_feedback_is_stored_with_provider_model_and_role`; e2e rating and correction | PASS (owner R2-11) |

**Scope check:**
- No memory, embeddings in use, voice, Telegram, Tauri sidecar or tray.
- Only Personal Assistant is selectable; the other 10 agent profiles are seeded as unavailable.
- Only one tool exists: `tasks.create`, used on an explicit request only.
