# Phase 3V-3 report — JARVIS 2.0 (Живой разговор)

Date: 2026-12-18 · Branch: `phase-3v3/live-talk` · Implemented by Claude on the owner's Zenbook (Windows 11)
Status: **automated gate green (`scripts\test.ps1`). Owner checks R-1…R-6 PASS. Findings F-21…F-31 fixed with tests. Not merged: the owner merges.**

## 1. Summary

Phase 3V-3 per D-32: a live voice conversation with Jarvis through OpenAI Realtime.

- **Path:** phone ↔ laptop WebSocket `/api/v1/voice/talk` (auth as the first message) ↔ OpenAI Realtime GA. The key is the OpenAI AI provider's key and never leaves the laptop. Audio is relayed in memory only (PCM 24 kHz) and never stored.
- **Model:** `gpt-realtime-2.1-mini` by default, the full model selectable in Settings → Разговор. A separate talk limit, $10 a month by default.
- **What Jarvis may do:** read open tasks; create a task only after the owner presses «Подтвердить» on the screen (a spoken «да» confirms nothing). Memory search is off by default; the switch warns that what is found goes to OpenAI. Nothing else (no L3/L4 action, no messages).
- **Text:** the conversation is saved in the chat (one conversation per talk). The audit keeps model, language, reason, seconds, cost and turns, never text.
- **Ends by itself:** after 10 minutes, after 30 s of silence, at the month limit, at Emergency Stop or lock. Refused in client-data workspaces (CG-1).
- **Barge-in:** the owner can interrupt; a noise or Jarvis's own echo does not stop him, and if it does, the answer goes on from where it stopped. «Продолжи» finishes a cut answer.
- **Minimising the app (F-29):** the conversation pauses and continues by itself on coming back (up to 30 minutes): the unheard part of an answer is told again, a question said just before leaving is answered, and if its words were lost Jarvis asks to repeat instead of guessing.
- **Build version** in Settings («Версия приложения: сборка …»), to see that the iPhone has the new front end.

## 2. Findings during owner checks

| ID | What the owner saw | Fix | Decision |
|----|--------------------|-----|----------|
| F-21 | the answer came in the language of the switch, not the one spoken | the reply follows the language of the phrase | D-34 |
| F-22 | OpenAI's errors were shown as «unknown» | OpenAI's real reasons shown; `transcription` setting fixed | D-34 |
| F-23 | one answer mixed languages | one answer, one language | D-36 |
| F-24 | Jarvis said «нажмите Подтвердить» but no card came | the model must call `create_task`; the card appears | D-37 |
| F-25 | feminine forms about himself | Jarvis is male in every language | D-37 |
| F-26 | «синтетика» went into the task title | the test label is removed from titles | D-37 |
| F-27 | tasks got a high priority unasked | priority normal unless the owner names it | D-38 |
| F-28 | after a cancelled task Jarvis refused to talk about other things | a conversation partner first; tasks are one of his abilities | D-38 |
| F-29 | minimising the app ended the conversation | pause and resume, eight rounds of checks | D-39, D-41, D-43…D-48 |
| F-30 | «Лимит разговора в месяц, $» lost the comma/point on the iPhone; «0.90» was saved as $90 | every money field is a decimal text field; a bad amount shows an error and blocks saving | D-49 |
| F-31 | in a client workspace the voice buttons looked active and did nothing | grey, and a press says «Голос выключен в клиентском пространстве (CG-1)» | D-50 |

## 3. Files created

- **Backend:** `app/voice/talk.py` (the session with OpenAI Realtime), `app/api/talk.py` (WebSocket, settings, pause and resume).
- **Backend tests:** `tests/test_voice_talk.py`.
- **Frontend:** `voice/talk.ts` (+ test), `voice/TalkButton.tsx`, `pages/TalkPanel.tsx` (+ test), `pages/TalkSection.tsx`, `api/talk.ts`, `components/MoneyInput.tsx` (+ test), `lib/money.ts` (+ test), `e2e/phase3v3.spec.ts`.
- **Docs:** this report, `phase-3v3-owner-steps.md`.

## 4. Files modified

- **Backend:** `api/voice.py`, `config.py` (talk limits), `main.py`, `runtime.py` (paused and live talks), `voice/fake.py` (fake Realtime), `voice/elevenlabs_stt.py`; `pyproject.toml` (`websockets`, already installed with uvicorn); tests `test_voice_api.py`, `test_voice_engines_contract.py`.
- **Frontend:** `pages/ChatPage.tsx`, `pages/SettingsPage.tsx` (build line, Разговор section), `pages/VoiceSection.tsx` and `pages/AiProvidersPage.tsx` (F-30), `voice/MicButton.tsx` (+ test, F-31), `api/voice.ts`, `styles/app.css`, i18n ru/uz/en, `vite.config.ts` and `vite-env.d.ts` (build time); e2e `helpers.ts`, `server.py`, `phase3v.spec.ts`, `phase3v2.spec.ts`.
- **Docs:** `API_SPECIFICATION.md` (§11a), `VOICE_SYSTEM.md`, `DEVELOPMENT_ROADMAP.md` (TG-2, SEC-TG rows), `CHANGELOG_DECISIONS.md` (D-32…D-50).

No database migration. The conversation adds two `settings` rows: `talk.settings`, `talk.usage`.

## 5. Tests (exact command, Windows 11)

```
scripts\test.ps1   (ruff check, ruff format --check, mypy, pytest, vitest, tsc, eslint, vite build, playwright desktop + phone + iphone)
```

| Suite | Passed | Failed |
|-------|--------|--------|
| Backend pytest | 713 (7 skipped) | 0 |
| Frontend vitest | 120 | 0 |
| Playwright e2e | 181 (2 skipped) | 0 |
| ruff / mypy / tsc / eslint / build | clean | — |

Tests use a fake OpenAI Realtime; live OpenAI was used only in the owner's checks. Emergency Stop is covered by tests: a conversation does not start, a running one ends, a paused one is not resumed.

## 6. Security

- Backend on `127.0.0.1` only; phone through `tailscale serve` (tailnet only).
- The OpenAI key stays in SecretStore and on the laptop; the phone never sees it.
- Microphone audio is not stored anywhere. The audit has no text.
- A task is created only by the «Подтвердить» button, never by voice. No L3/L4 actions in a conversation.
- Off in client workspaces (CG-1) and during Emergency Stop.

## 7. Owner checks (2026-12-16 … 2026-12-18)

| Check | Result | Evidence (database and log, read-only) |
|-------|--------|----------------------------------------|
| R-1 Three languages | PASS | after F-21, F-22 |
| R-2 Barge-in | PASS | after F-23 |
| R-3 Task by the button | PASS | after F-24…F-28; «Проверить почту» priority normal |
| F-29 Minimise and come back | PASS | build 22:18 and 23:17: question answered after coming back, the whole question in the chat |
| R-4 Silence and limit | PASS | 2026-12-17 19:48 UTC `talk.end` reason `limit` (45 s, $0.92 of $0.90); 19:49 reason `silence` (32 s, no turns); limit back to $10 |
| R-5 Client workspace | PASS | voice and the conversation do not work in «Клиенты-тест» |
| R-6 Usage in Settings | PASS | «разговор 16.0 мин ≈ $0.87» |
| F-30, F-31 | PASS | build 00:26 |

## 8. Open items

- The UZ answer once came out Kazakh-like (an F-23-type mix); noted, not asked to fix.
- Planned, no work now: TG-2 voice reply to a client with translation (D-40), SEC-TG audit with Strix (D-42), Google Gemini (D-33).
