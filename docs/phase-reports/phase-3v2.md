# Phase 3V-2 report — JARVIS 2.0 (Умная правка голоса)

Date: 2026-12-14 · Branch: `phase-3v2/smart-voice` · Implemented by Claude on the owner's Zenbook (Windows 11)
Status: **automated gate green (`scripts\test.ps1`). Owner checks V2-1…V2-5 PASS. Findings F-17…F-20 fixed with tests. Not merged: the owner merges.**

## 1. Summary

Phase 3V-2 per D-28 and the owner's choices C1–C5 (D-30, all defaults): the OpenAI provider's key for OpenAI recognition, three engines for now (Muxlisa later), correction by Claude Haiku 5.5 (role `fast`), automatic, one $5 limit for all of voice.

- **Three recognisers:** Azure (as in 3V), OpenAI `gpt-transcribe` and ElevenLabs Scribe v3. The ElevenLabs key is in SecretStore as `voice.elevenlabs.api_key`; OpenAI uses the OpenAI provider's key (no second key).
- **Main engine per language, the others as fallbacks:** if the main engine fails (no answer, key refused, no access, no money, request limit), the same recording goes to the next one at once. The audit records `engine` and `fallbacks` (codes only).
- **Comparison in Settings → Голос:** one phrase goes to every engine with a key at the same time; the owner marks the best; «Применить» makes the engine with the most marks the main one per language. Audio stays in memory; only the marks are stored (`settings` row `voice.compare`).
- **Correction by Claude:** spelling, punctuation, misheard names, using the owner's dictionary and hint words; the meaning is never changed; an answer that looks like more than a correction is thrown away. The original is one tap away («Исходный текст», «Вернуть исходный»). Off in client spaces (CG-1) and when the AI budget is spent.
- **Dictionary that learns only with approval:** when the owner fixes a word before sending, JARVIS asks «Добавить в словарь RU: «…» → «…»?»; «Да» adds the pair (and the right word as a hint word); «Убрать» in Settings takes both back.
- **Usage:** minutes per engine and the cost of corrections count against the one $5 voice limit.

## 2. Findings during owner checks

| ID | What the owner saw | Cause | Fix | Re-check |
|----|--------------------|-------|-----|----------|
| F-17 | «Проверить ElevenLabs»: «Не прошло (распознавание): Azure Speech не принял ключ или регион» | ElevenLabs answered HTTP 401 `missing_permissions`: the first key had Speech to Text set to «No Access» (found with a probe, key never printed); the error texts named Azure for every service | new code `voice_permission`; error texts name no service | owner made a new key with Speech to Text only: «распознавание работает (744 мс)» |
| F-18 | «Проверить OpenAI»: «Azure Speech просит подождать» | OpenAI answered HTTP 429 `insufficient_quota` / `credit_balance_exhausted` (no money on the account), shown as a request limit | new code `voice_no_credit` (also ElevenLabs `quota_exceeded` and HTTP 402); the connection test names its own service and the real reason: key refused / no Speech to Text access / no money / request limit | e2e test; OpenAI not topped up (owner's choice) |
| F-19 | after «Убрать» the pair was gone, but «Здравствуйте» stayed in the RU hint words | «Да» also adds the right word to the hint words; «Убрать» removed only the pair | «Убрать» removes the hint word too, unless another pair uses it | e2e test; the owner removed the leftover word by hand |
| F-20 | V2-4: Azure heard «Чарльз», Claude kept it | the correction was called (Haiku, 14:02:44) and returned the text unchanged: Claude did not know the assistant's name, and «Чарльз» is a real name | Claude is told the assistant is «Jarvis» (Latin, as the owner wants) and gets the hint words as known spellings; «no notes, no explanations» | live Haiku check, twice each: «Чарльз, покажи…» → «Jarvis, покажи…», «Charles, show…» → «Jarvis, show…», «Rahmat jariz…» → «Rahmat, Jarvis…»; «позвонить Чарльзу Диккенсу» left as is |

Also fixed before the owner's checks (e2e): the dictionary in Settings did not refresh after «Да»; the comparison's language label clashed with the interface language label.

## 3. Files created

- **Backend:** `app/voice/openai_stt.py`, `app/voice/elevenlabs_stt.py`, `app/voice/engines.py`, `app/voice/correct.py`.
- **Backend tests:** `test_voice_engines_contract.py`.
- **Frontend:** `pages/VoiceCompare.tsx` (+ test), `voice/learn.ts` (+ test), `e2e/phase3v2.spec.ts`.
- **Docs:** this report, `phase-3v2-owner-steps.md`.

## 4. Files modified

- **Backend:** `api/voice.py` (engine order and fallbacks, correction, compare, votes, dictionary, key and test per engine), `voice/base.py` (shared HTTP errors, F-17/F-18 codes), `voice/service.py` (settings, usage per engine), `voice/fake.py`, `main.py`, `runtime.py`; `tests/test_voice_api.py`.
- **Frontend:** `api/voice.ts`, `pages/VoiceSection.tsx`, `pages/ChatPage.tsx`, `voice/MicButton.tsx` (+ test), `voice/useVoice.ts`, i18n ru/uz/en; e2e `helpers.ts`, `server.py`, `phase3v.spec.ts`.
- **Docs:** `API_SPECIFICATION.md`, `VOICE_SYSTEM.md`, `DEVELOPMENT_ROADMAP.md`, `CHANGELOG_DECISIONS.md` (D-30, D-31).

No database migration. Voice adds one `settings` row: `voice.compare`.

## 5. Tests (exact command, Windows 11)

```
scripts\test.ps1   (ruff check, ruff format --check, mypy, pytest, vitest, tsc, vite build, playwright desktop + phone)
```

| Suite | Passed | Failed |
|-------|--------|--------|
| Backend pytest | 620 (6 skipped) | 0 |
| Frontend vitest | 95 | 0 |
| Playwright e2e (desktop + phone) | 173 | 0 |
| ruff / mypy / tsc / build | clean | — |

Live services were used only in the owner's checks and in diagnostic probes (ElevenLabs and OpenAI error bodies for F-17/F-18, Haiku for F-20; keys read from SecretStore in memory, never printed; nothing written to the database).

## 6. Security

- Backend on `127.0.0.1` only; phone through `tailscale serve` (tailnet only).
- Keys only in SecretStore; never in chat, code, logs or the audit. The ElevenLabs key needs Speech to Text access only.
- Microphone audio is not stored, the comparison included. The audit for `voice.transcribe` / `voice.compare` holds engines, codes and numbers, never text.
- The recognised text goes to Claude inside `<untrusted_data>`; Claude is told it is data, not a request. Correction is off in client spaces (CG-1).

## 7. Owner checks (2026-12-14)

| Check | Result | Evidence (database and log, read-only) |
|-------|--------|----------------------------------------|
| V2-1 Comparison, 10 phrases × 3 languages | PASS | 30 `voice.compare` rows; marks RU Azure 0 / ElevenLabs 7 (3 equal, not marked), UZ 0 / 10, EN 0 / 10. Applied: ElevenLabs main for all languages, then Azure, then OpenAI. Azure wrote «Джарис», «встречи», «Rahmat jariz bugungi shukuh yetarli»; ElevenLabs «Jarvis», «Rahmat, Jarvis. Bugunga shu yetarli.» |
| V2-2 Correction by Claude | PASS | ElevenLabs heard both phrases right; every recognition had one `fast` Haiku call, `corrected: false` — nothing to fix |
| V2-3 Dictionary | PASS | pair added 13:25 («Привет → Здравствуйте»); the next phrase came back corrected (`corrected: true`), «Исходный текст» showed the original; pair removed; F-19 found |
| V2-4 Fallback | PASS | ElevenLabs key without access: the test showed the F-17 text; dictation gave text without an error, audit `engine: azure`, `fallbacks: [elevenlabs voice_permission]`; access restored: «распознавание работает (624 мс)». F-20 found |
| V2-5 Usage | PASS | «распознано 10.4 мин … ≈ $0.18 из $5.00», «Azure 7.3, OpenAI 0, ElevenLabs 3.1 · правка Claude ≈ $0.00» — matches `voice.usage` (439 s + 187.5 s; correction $0.0013, shown rounded) |

## 8. Open items

- OpenAI is not topped up (owner's choice): it stays last in line and is skipped while it answers «no money».
- Muxlisa: later, if its sign-up is simple (C2).
- ElevenLabs free tier: 4.5 h a month; when it runs out JARVIS switches to Azure on its own (tested).
- Next: 3V-3 «Живой разговор» — starts only after the owner approves its plan and price.
