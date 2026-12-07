# Manual checks R1 / R2 / R3: current status

Snapshot of the owner's manual acceptance checks, to resume after a break.
The full check lists and evidence are in [phase-1.md](phase-1.md) (R1, section 9) and
[phase-2.md](phase-2.md) (R2, section 9) and [phase-3.md](phase-3.md) (R3, section 9.1). Status as of 2026-12-07, 16:00.

## Pull requests

| PR | Content | State |
|----|---------|-------|
| #5 | Phase 2: AI chat, providers, reports | merged into `main` |
| #6 | Fixes found in R2 (R2-6 truncated replies, R2-14 offline chat), live test fix, R1/R2 results | merged into `main` (58fbcec) |
| #7 | Phase 3 (Memory), branch `phase-3/memory` | open; the owner merges it when CI is green, not Claude |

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
