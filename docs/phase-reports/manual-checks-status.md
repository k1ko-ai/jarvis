# Manual checks R1 / R2 / R3: current status

Snapshot of the owner's manual acceptance checks, to resume after a break.
The full check lists and evidence are in [phase-1.md](phase-1.md) (R1, section 9) and
[phase-2.md](phase-2.md) (R2, section 9) and [phase-3.md](phase-3.md) (R3, section 9.1). Status as of 2026-12-07, 17:30.

## Pull requests

| PR | Content | State |
|----|---------|-------|
| #5 | Phase 2: AI chat, providers, reports | merged into `main` |
| #6 | Fixes found in R2 (R2-6 truncated replies, R2-14 offline chat), live test fix, R1/R2 results | merged into `main` (58fbcec) |
| #7 | Phase 3 (Memory), branch `phase-3/memory` | merged into `main` by the owner (7803282) |

## M1 (Phase 3M part 1, phone over Tailscale): in progress

Branch `phase-3m/mobile`. Steps: [phase-3m-owner-steps.md](phase-3m-owner-steps.md). Status as of 2026-12-10.

| # | Check | Result |
|---|-------|--------|
| M1-1 | `scripts	est.ps1` | PASS (run by Claude on the laptop, Part 3 commit 32a60fd) |
| M1-2 | `tailscale serve` + `tailscale-check.ps1` | PASS: `https://saodat.tail4ef838.ts.net` → `http://127.0.0.1:8000`, tailnet only, no Funnel |
| M1-3 | iPhone paired through «Добавить устройство» | PASS: iPhone in the same tailnet as the laptop (Tailscale account of the laptop); device «iPhone» connected 2026-12-10 13:18 UTC; JARVIS works in **Chrome** on the iPhone |
| M1-4 | Icon on the Home Screen, PIN asked on reopen | not yet: JARVIS runs in a Chrome tab so far |
| M1-5 | Over mobile internet, live sync with the laptop | not yet |
| M1-6 | Without Tailscale it does not open | not yet |
| M1-7 | Revoke reaches the iPhone within a second | not yet |

Note: on iPhone every browser, Chrome included, is WebKit, and an app added to the Home Screen
keeps its own storage, separate from the browser tab. Offline mode (part 2) works only in the
Home Screen app, so M1-4 comes before part 2.

### Находки фазы 3M

**F-6. Статус провайдеров на главной устаревает: «Ошибка», хотя чат отвечает** (найдено владельцем
2026-12-10 на iPhone; исправлено 2026-12-10, коммит «Fix F-6…» после Части 2).

- Что видно: на главной у k1ko-ai и Open-Ai стоит «Ошибка», а чат через k1ko-ai ·
  claude-sonnet-5-5 отвечает нормально.
- Причина (проверено по журналам): ноутбук ушёл в ждущий режим в 18:23 и проснулся в 22:41:21
  (журнал Windows, Kernel-Power 506/507). Часовая проверка провайдеров сработала в 22:41:22, через
  секунду после пробуждения, когда сети ещё не было; оба провайдера получили `provider_unavailable`
  (в базе: `status_checked_at` 17:41 UTC). Этот статус держится до следующей проверки через час, а
  успешный ответ в чате его не обновляет.
- Исправление: (1) успешный ответ модели сразу ставит провайдеру «Работает» (неудачный ответ — нет);
  (2) если проверка не прошла из-за сети, таймаута или лимита, следующая будет через минуту, а не
  через час (`llm_retry_interval_s`, по умолчанию 60 с). Пункт (3) — отдельно ждать сеть после
  пробуждения — не понадобился: повтор через минуту закрывает этот случай. Ошибка ключа
  (`provider_auth`) по-прежнему проверяется раз в час. Тесты: `test_a_reply_clears_a_stale_provider_error`,
  `test_a_failed_reply_does_not_mark_the_provider_working` (test_chat.py),
  `test_check_all_reports_failures_that_pass_on_their_own`,
  `test_background_check_retries_soon_after_a_network_failure` (test_providers.py).
- Почему ноутбук спал (журнал Windows): в 17:45 он был отключён от зарядки, в 18:23 закрыли
  крышку; от батареи закрытая крышка означает сон (эту настройку `power-settings.ps1` не меняет).
  Разбудили кнопкой питания в 22:41, зарядку подключили в 22:41:49. Это не ошибка JARVIS, но пока
  ноутбук спит, телефон до JARVIS не достучится: для доступа с телефона ноутбук должен быть на
  зарядке.

## R3 (Phase 3): finished

| # | Check | Result |
|---|-------|--------|
| R3-1 | `scripts\test.ps1` | PASS |
| R3-2 | Start on 0003: pre-migration copy, memory key, `/health` memory | PASS |
| R3-3 | "Запомни…" saved, ✅ факт on the Память screen | PASS; reply wording "Это уже сохранено" fixed (F-1) |
| R3-4 | New chat uses the fact | PASS |
| R3-5 | Fact kept after a restart | PASS |
| R3-6 | Not used in another workspace | PASS |
| R3-7 | Password refused | PASS; the next reply wrongly took it back (F-3) |
| R3-8 | Edit makes a version | PASS |
| R3-9 | "Забудь" → button → gone | PASS; the command was also stored as a new entry, fixed (F-2) |
| R3-10 | Uzbek remember and recall | PASS; F-3 again |
| R3-11 | Backup password set, copy created and verified | PASS |
| R3-12 | Restore with PIN | PASS; the pre-restore copy is not verified (F-5) |

F-2 re-checked after the fix: "Забудь про NetTest" created no memory entry.

Findings after the checks, fixed with tests (details in phase-3.md §9.1):
- F-3: in the next reply JARVIS takes back a true statement about a memory write ("system rejected", "saved"). Re-checked by the owner 2026-12-07 15:40: PASS.
- F-4: the log masks backup file names (`[REDACTED:card]`).
- F-5: the copy made before a restore is not verified. Not yet re-checked live (optional, on the next restore).

## R2 (Phase 2): finished

| # | Check | Result |
|---|-------|--------|
| R2-1 | `scripts\test.ps1` | PASS |
| R2-2 | Add provider, Test connection | PASS |
| R2-3 | Chat reply, model shown | PASS |
| R2-4 | Reply in the language of the question (uz, en), streaming | PASS |
| R2-5 | Conversations kept after restart | PASS |
| R2-6 | Long reply / Stop | PASS after fix (output cap 16000, `output_truncated` marked) |
| R2-7 | Emergency Stop during a reply | PASS |
| R2-8 | Fallback with "Спросить меня" | PASS |
| R2-9 | Budget 80% warning, 100% block | PASS |
| R2-10 | CG-1 masking of passport/PINFL, file blocked | PASS (open question: was the "номера скрыты" toast seen) |
| R2-11 | Provider not allowed in a PII workspace | PASS |
| R2-12 | Attach .txt/.docx, answer from the files | PASS |
| R2-13 | Layout at 390 px (chat, AI-провайдеры) | PASS |
| R2-14 | Wi-Fi off: error + Retry; Wi-Fi on: Retry answers | PASS after fix (React Query `networkMode: "always"`, re-read after WebSocket reconnect) |
| R2-15 | Live adapter tests | PARTIAL: Anthropic PASS; OpenAI 429 (account quota/billing, not JARVIS); Google skipped (no key) |

Open R2 items:
- R2-15 OpenAI: rerun after the OpenAI API balance is topped up (platform.openai.com → Settings → Billing).
  Command (one PowerShell window):
  ```powershell
  $env:JARVIS_LIVE_TESTS = '1'
  $env:JARVIS_LIVE_PROVIDER_ANTHROPIC = 'k1ko-claude'
  $env:JARVIS_LIVE_MODEL_ANTHROPIC = 'claude-sonnet-5-5'
  $env:JARVIS_LIVE_PROVIDER_OPENAI = 'open-ai'
  $env:JARVIS_LIVE_MODEL_OPENAI = 'gpt-5-mini'
  .\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_llm_live.py -v -o addopts=
  ```
- Findings outside the checks, not fixed yet (see phase-2.md): the 422 on "Добавить провайдера" does not name
  the field; request paths with ids are logged as `[REDACTED:secret]`; "Потрачено в этом месяце" still warns
  about the deleted test provider `compatible`.

## R1 (Phase 1): finished

| # | Check | Result |
|---|-------|--------|
| R1-1 | `setup.ps1`, `dev.ps1`, launch link, DB created | PASS |
| R1-2 | Open the link, create a PIN; the used link is rejected | PASS (dashboard "отказано" tag fixed) |
| R1-3 | New link expires after 5+ minutes | PASS |
| R1-4 | Workspace, project, tasks under "Today" / "Overdue" | PASS |
| R1-5 | Language/timezone kept after restart | PASS |
| R1-6 | Emergency Stop; Resume only with the right PIN | PASS |
| R1-7 | Pair Edge, revoke it from the first browser | PASS |
| R1-8 | Auto-lock after 1 minute, unlock with PIN | PASS |
| R1-9 | Layout at 360 and 390 px | PASS |
| R1-10 | Only `127.0.0.1:8000` listening | PASS |
| R1-11 | `JARVIS_HOST=0.0.0.0` refused | PASS |
| R1-12 | Secret in Windows Credential Manager, no `.env` with keys | PASS |
| R1-13 | Backend closed: network error, then "Offline" within 30 s | PASS after fix (dev-proxy 502 shown as "Internal error") |

All R1 checks done. Fixes found during R1 (dashboard "отказано" tag, dev-proxy 502 → network error) were merged with PR #6 (729336b).

## Ground rules kept during the checks

- Synthetic data only (CG-1); no API keys in chat or files.
- Never delete or reset `.jarvis-data` / the database.
- Claude does not merge PRs; commits and pushes only with the owner's OK.
