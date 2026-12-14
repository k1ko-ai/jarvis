# Phase 3V report — JARVIS 2.0 (Голос lite)

Date: 2026-12-14 · Branch: `phase-3v/voice` · Implemented by Claude on the owner's Zenbook (Windows 11)
Status: **automated gate green (`scripts\test.ps1`). Owner checks V-4…V-8 PASS; V-1 failed (F-16), fixed, re-checked PASS; V-2/V-3 counts not recorded (§7). Findings F-11…F-16 fixed with tests. Not merged: the owner merges.**

## 1. Summary

Phase 3V per `docs/PHASE_3V_PLAN.md`, owner's choices B1–B7 with the defaults and a $5 monthly limit (D-24).

- **Speech to text:** Azure Speech fast transcription (REST, `eastus`, F0). The key is in SecretStore as `voice.azure.api_key`; the owner enters it in Settings → Голос.
- **Text to speech:** Azure neural voices for ru/uz/en, a «Озвучить» button under replies, stop on second press.
- **Recording:** in the browser, 16 kHz mono WAV, sent as one request. Audio is not stored anywhere (disk, database, logs); the audit holds numbers only.
- **Language:** RU / UZ / EN switch next to 🎙 (default RU, remembered on the device) instead of auto-detection (F-11, D-25).
- **Hint words:** per language (RU empty by default, UZ `Jarvis, DREAMS, viza`, EN `JARVIS, DREAMS, visa`); only the chosen language's list is sent; a rejected list is retried once without it (D-25, D-26).
- **Unsure text:** a «распознано неуверенно» note when Azure's confidence is low.
- **Voice tasks:** a voice message can create a task (origin `voice`).
- **Limits:** monthly usage counter and the $5 limit in Settings → Голос; past the limit the backend refuses voice requests.
- **Blocked states:** 🎙 and «Озвучить» off in client spaces, when voice is not configured, when the stop switch is on, and while the laptop is unreachable (F-15).

## 2. Findings during owner checks

| ID | What the owner saw | Cause | Fix | Re-check |
|----|--------------------|-------|-----|----------|
| F-11 | Junk and wrong language; text added to the old text | auto language detection; field appended | language switch, hint words, the field is replaced | PASS |
| F-12 | UZ: 0 of 10 | Russian hint words sent with Uzbek | hints per language, only the chosen one sent | UZ «примерно понятен» |
| F-13 | RU: «Cnoise unknown pn ame» in the text | Azure tags with the RU phrase list (1 of 6 on the iPhone; not reproducible on synthetic audio) | RU hints empty by default; tags cut from ru/uz text; audit keeps `hints` and per-piece confidence numbers (D-26) | 0 junk in 8, then 0 in 5 |
| F-14 | Noise around makes junk | — | noise suppression, echo cancellation, auto gain; first 0.25 s dropped. A per-piece confidence filter is impossible: Azure gives one confidence for the whole recording and none for words (D-27) | — |
| F-15 | Airplane mode: 🎙 and «Отправить» active, «Ошибка сети» | buttons ignored the connection state | mic, «Отправить» and «Озвучить» off while the laptop is unreachable (D-29) | PASS |
| F-16 | «Проверить соединение»: «Не прошло (распознавание): Azure Speech недоступен», while dictation worked | the test sent 1 s of silence with all three languages; Azure then tries to identify the language and on silence answers HTTP 422 «No language was identified» (confirmed with a probe: the same silence with one language → 200) | the test sends one language, the first chosen | PASS |

Not a bug: in a 33 s RU recording Azure wrote English background speech it heard (confidence 0.47–0.62, flagged unsure).

## 3. Files created

- **Backend:** `app/voice/` (`base.py`, `azure.py`, `fake.py`, `formatter.py`, `service.py`), `app/api/voice.py`.
- **Backend tests:** `test_voice_api.py`, `test_voice_azure_contract.py`, `test_voice_formatter.py`.
- **Frontend:** `api/voice.ts`, `pages/VoiceSection.tsx`, `voice/` (`MicButton.tsx`, `SpeakButton.tsx`, `recorder.ts`, `player.ts`, `wav.ts`, `useVoice.ts` and their tests), `e2e/phase3v.spec.ts`.
- **Docs:** this report, `phase-3v-owner-steps.md`.

## 4. Files modified

- **Backend:** `api/chat.py`, `chat/runner.py`, `chat/tools.py` (voice tasks), `config.py`, `main.py`, `runtime.py`.
- **Frontend:** `ChatPage.tsx`, `SettingsPage.tsx`, `TasksPage.tsx`, `OfflineScreens.tsx`, `api/ai.ts`, `api/types.ts`, i18n ru/uz/en, `styles/app.css`; e2e `helpers.ts`, `server.py`, `phase1/2/3m.spec.ts`, `playwright.config.ts`.
- **Docs:** `API_SPECIFICATION.md`, `VOICE_SYSTEM.md`, `DATABASE_SCHEMA.md`, `PHASE_3V_PLAN.md`, `DEVELOPMENT_ROADMAP.md` (3V-2, 3V-3, Phase 6 «Пауза» wish), `CHANGELOG_DECISIONS.md` (D-23…D-29).

No database migration. Voice adds two `settings` rows: `voice.settings`, `voice.usage`.

## 5. Tests (exact command, Windows 11)

```
scripts\test.ps1   (ruff check, ruff format --check, mypy, pytest, vitest, tsc, vite build, playwright desktop + phone)
```

| Suite | Passed | Failed |
|-------|--------|--------|
| Backend pytest | 571 | 0 |
| Frontend vitest | 89 | 0 |
| Playwright e2e (desktop + phone) | 161 | 0 |
| ruff / mypy / tsc / build | clean | — |

Live Azure was used only in the owner's checks and in one diagnostic script for F-13 (synthetic speech; key read from SecretStore in memory, never printed).

## 6. Security

- Backend on `127.0.0.1` only; phone through `tailscale serve`.
- Key only in SecretStore; never in chat, code, logs or the audit.
- Microphone audio is not stored. The audit for `voice.transcribe` holds language, seconds, confidence numbers and `hints`, never text.
- Voice cannot confirm L4 actions. Voice is off in client spaces (CG-1).

## 7. Owner checks (2026-12-13…14)

| Check | Result | Evidence |
|-------|--------|----------|
| V-1 Key and connection test | PASS after F-16 | failed at 14:30–14:31 local (Azure HTTP 422); after the fix «голосов 1042, распознавание работает (4278 мс)», `voice.test` ok at 15:00 |
| V-2 / V-3 30 phrases, laptop / iPhone | **counts not recorded** | the earlier «10/10» did not match the log (15 recognitions that day). Later: RU 5 of 5 without junk, only the name wrong («чарлиз», «джавис»…); UZ and EN «нормально, мелкие ошибки» |
| V-4 Task by voice | PASS | one task with origin `voice` |
| V-5 Unsure phrase | PASS | the note shown on the phrases with a wrong name |
| V-6 Speech | PASS | Stop cuts at once; a «Пауза» button wished for (Phase 6) |
| V-7 Mic indicator | PASS | |
| V-8 Errors | PASS | part 1 (iPhone offline) after F-15; part 2 (laptop, mic blocked in Chrome) |

## 8. Open items

- Name recognition («Жарвис») → Phase 3V-2 (D-25, D-28).
- Next: 3V-2 «Умная правка голоса», then 3V-3 «Живой разговор» — each starts only after the owner approves its plan and price.
