# JARVIS 2.0 — API SPECIFICATION

Base URL: `http://127.0.0.1:{port}/api/v1` · Формат: JSON · Auth: `Authorization: Bearer <session_token>` (кроме `/health`, `/auth/bootstrap` и `/auth/session`).
OpenAPI генерируется FastAPI автоматически (`/api/v1/openapi.json`, только в dev-режиме доступен `/docs`).

## 1. Общие соглашения
- Ошибки: `{"error": {"code": "permission_denied", "message": "...", "details": {...}}}` + HTTP код.
- Пагинация: `?limit=50&cursor=<ulid>` → `{"items": [...], "next_cursor": "..."}`.
- Workspace: заголовок `X-Workspace-Id` обязателен для всех scoped-ресурсов (chat, memory, tasks, files, business, automations). Нет заголовка → 400.
- Время: ISO-8601 UTC.
- Идемпотентность POST-операций с побочными эффектами: заголовок `Idempotency-Key`.

## 2. Система и аутентификация

| Метод | Путь | Описание |
|-------|------|----------|
| GET | `/health` | Phase 0: `{status, version, env}`; поля добавляются по фазам до `{status, version, env, db, vector_store, providers:{id:ok}, kill_switch, uptime_s}` — без auth |
| POST | `/auth/bootstrap` | `{code, device_name}` → `{device_id, device_token}`. Launch-код одноразовый, живёт 5 мин (D-07) |
| POST | `/auth/session` | `{device_token, pin?}` → `{session_token, device_id, pin_set, expires_in_s, auto_lock_minutes}`; без PIN при заданном PIN → `401 pin_required`; 5 неверных PIN → `429` на 60 с |
| POST | `/auth/lock` | Заблокировать текущую сессию |
| GET | `/auth/me` | `{device_id, device_name, pin_set, auto_lock_minutes}` |
| GET | `/devices` | Список устройств (`current` — текущее) |
| PATCH | `/devices/{id}` | `{name}` |
| POST | `/devices/{id}/revoke` | Отзыв: сессии и WebSocket устройства закрываются сразу |
| POST | `/auth/unlock` | `{pin}` → разблокировка после простоя |
| POST | `/auth/pin` | Установка/смена PIN `{old_pin?, new_pin}` |
| GET | `/system/status` | Статус ассистента (idle/thinking/executing/listening/waiting_approval), активные задачи, RAM/CPU core, батарея |
| GET | `/system/map` | «Карта JARVIS» (D-52): `parts` (Tailscale вкл/выкл, Emergency Stop, память, резервные копии — без путей), `services` (AI-провайдеры, Azure, ElevenLabs: `kind`, `name`, `enabled`, `key_set` да/нет, `used_for` — роли, `fallback:<роль>`, `talk`, `stt`, `tts`; `limits` — бюджеты с расходом за месяц), `limits` (общий AI, голос, разговор), `voice`, `talk`. Никогда: ключи, `base_url`, IP, имя tailnet, папки, тексты. Только чтение |
| POST | `/system/kill` | Kill switch ON |
| POST | `/system/resume` | Kill switch OFF `{pin?}` |
| GET/PUT | `/settings` | Чтение/изменение настроек (валидируемый набор ключей) |
| GET | `/security/policy` | Текущая policy |
| PUT | `/security/policy` | Изменение policy `{pin}` обязательно, если PIN установлен |
| GET/POST/DELETE | `/security/grants` | Управление grants |
| GET | `/audit?from&to&action&task_id` | Audit log |
| GET | `/audit/verify` | Проверка хеш-цепочки `{ok, broken_at?}` |

## 3. Секреты и провайдеры

| Метод | Путь | Описание |
|-------|------|----------|
| GET | `/secrets` | Список имён: `[{name, set, last4}]` — значения никогда |
| PUT | `/secrets/{name}` | `{value}` → сохранить в SecretStore |
| DELETE | `/secrets/{name}` | Удалить |
| GET/POST | `/providers` | Список / добавление. POST `{id, kind, display_name, base_url?, api_key?, settings?, monthly_budget_usd?}`: `api_key` сразу уходит в SecretStore под именем `provider.<id>.api_key` и нигде не возвращается. Ответ: `{…, key_set: bool, status, status_error, budget: {limit_usd, spent_usd, ratio}}` |
| PATCH/DELETE | `/providers/{id}` | PATCH `{display_name?, base_url?, enabled?, is_default?, settings?, pricing?, monthly_budget_usd?}`. DELETE удаляет и ключ; роли с этим провайдером становятся неназначенными |
| PUT/DELETE | `/providers/{id}/key` | `{api_key}` — заменить / удалить ключ (204). Аудит: только имя |
| POST | `/providers/{id}/test` | Тестовый запрос → `{ok, latency_ms, error?: {code, message}}`; обновляет статус |
| GET | `/providers/{id}/models?refresh=1` | Список моделей из API провайдера (кэш в `providers.models_json`) |
| GET/PUT | `/model-roles` | Назначение ролей `{role: {provider_id, model, params, fallback_provider_id, fallback_model, fallback_policy: never|ask|auto}}`; роли: main, reasoning, coding, research, fast, summarization, voice_stt, voice_tts, embedding, vision. Применяется со следующего вызова, без перезапуска |
| POST | `/runs/{run_id}/fallback` | `{decision: once|session|no}` — ответ на запрос fallback при политике `ask`. `session` — до конца текущего разговора и до перезапуска backend |
| GET/PUT | `/workspaces/{id}/providers` | Разрешённые провайдеры для workspace (PII). Пустой список в PII-workspace = никакой провайдер не разрешён |
| GET | `/usage?period=day|month&group_by=provider|model|role|workspace` | Расход `{items:[{key, calls, tokens_in, tokens_out, cost_usd, cost_unknown_calls}], budget:{…}}` |
| GET/PUT | `/usage/budget` | Общий месячный бюджет `{monthly_budget_usd: number \| null}` (settings `llm.monthly_budget_usd`) |
| GET | `/providers/status` | Сводка для виджета Dashboard: провайдеры, роли с моделью и её доступностью, бюджет |

## 4. Workspaces и проекты

| Метод | Путь |
|-------|------|
| GET/POST | `/workspaces` |
| PATCH | `/workspaces/{id}` |
| POST | `/workspaces/{id}/archive` |
| GET/POST | `/projects` (scoped) |

UZ-1 (D-76): у пространства поле `client_chat` («Ответы клиентам», по умолчанию `false`). Там JARVIS
говорит как помощник DREAMS с клиентом: блок инструкции «How to talk to a client» (коротко, по имени,
1–2 вопроса, следующий шаг, честно «я помощник DREAMS», без гарантии визы и без комиссий вузов).
Personal отметить нельзя: `PATCH {client_chat: true}` → `409 conflict`. Узбекский ответ — тем же письмом,
что сообщение: латиница или кириллица (`flags.script` у сообщения владельца: `latn` | `cyrl`).
| PATCH/DELETE | `/projects/{id}` |

## 5. Чат

| Метод | Путь | Описание |
|-------|------|----------|
| GET/POST | `/conversations` | Список / создание `{title?, project_id?, agent_id?}` (scoped) |
| PATCH/DELETE | `/conversations/{id}` | `{title?, agent_id?, override: {provider_id, model} \| null, archived?}` |
| GET | `/conversations/{id}/messages` | История |
| POST | `/conversations/{id}/messages` | `{client_msg_id, content, attachments?: [upload_id], mode?: "auto"|"answer_only", modality?: "text"|"voice"}` → `202 {message_id, run_id, warnings?: [...]}`; ответ стримится по WebSocket. Повтор с известным `client_msg_id` → `200` с уже созданным сообщением, новый run не запускается (D-08/D-10). Kill switch → `409 kill_switch_active`; бюджет → `429 budget_exceeded`; в PII-workspace маскирование CG-1 добавляет `warnings: ["cg1_masked"]`. `modality: "voice"` (Phase 3V) — текст надиктован; задача, созданная по такому сообщению, получает `origin = "voice"` |
| POST | `/messages/{id}/retry` | Повторить ответ после ошибки (новый run) |
| POST | `/runs/{run_id}/cancel` | Остановить генерацию; частичный ответ сохраняется со `status=cancelled` |
| POST | `/messages/{id}/feedback` | `{kind: thumbs_up|thumbs_down|correction, comment?, corrected_text?}` → запись в `feedback_events` со снимком агента, провайдера, модели и роли |
| POST | `/uploads` | raw body + header `X-File-Name` (percent-encoded name) (scoped; D-12) → `{upload_id, name, size, mime}`; txt, md, pdf, docx, xlsx, csv, png, jpg, webp; ≤ 20 МБ; временное хранилище, 24 ч. CG-1: в PII-workspace изображения и PDF → `422 cg1_blocked` |
| GET | `/agents` | Профили: доступные в текущей фазе — `available: true` |

## 6. WebSocket `/ws`
Первое сообщение клиента: `{"type":"auth","token":"..."}`. Далее сервер отправляет события:

```json
{"type":"chat.delta","run_id":"…","text":"…"}
{"type":"chat.tool","run_id":"…","tool":"web.search","status":"running|done|error","summary":"…"}
{"type":"chat.started","run_id":"…","conversation_id":"…","message_id":"…"}
{"type":"chat.done","run_id":"…","message_id":"…","status":"done|cancelled|error","usage":{"in":123,"out":456},"error":{"code":"…","message":"…"}}
{"type":"chat.fallback_request","run_id":"…","from":{"provider_id":"…","model":"…"},"to":{"provider_id":"…","model":"…"},"reason":"timeout|connection|rate_limited|server_error","cost_ratio":1.4}
{"type":"chat.fallback_used","run_id":"…","to":{"provider_id":"…","model":"…"}}
{"type":"task.created|task.updated|task.progress","task":{…}}
{"type":"approval.requested","approval":{…}}
{"type":"memory.written","item":{…}}
{"type":"assistant.status","status":"thinking"}
{"type":"voice.tts_chunk","run_id":"…","seq":3,"audio_b64":"…","format":"mp3"}
{"type":"notification","level":"info|warn|error","text":"…"}
{"type":"system.kill_switch","active":true}
```
Клиент → сервер: `{"type":"subscribe","topics":["chat","tasks","approvals","system"]}`, `{"type":"ping"}`.

## 7. Память

| Метод | Путь | Описание |
|-------|------|----------|
| GET | `/memory?q&type&kind&status&project_id&source_type` | Поиск (гибридный при наличии `q`) |
| POST | `/memory` | Ручное добавление `{content, type, kind, project_id?, valid_until?}` → проходит secret scan и dedupe |
| GET | `/memory/{id}` | С историей версий |
| PATCH | `/memory/{id}` | Правка → новая версия |
| DELETE | `/memory/{id}?hard=false` | Удаление |
| POST | `/memory/{id}/status` | `{status: active|outdated}` (подтвердить/пометить устаревшим) |
| GET | `/memory/review` | Записи pending_review, конфликты, дубликаты |
| POST | `/memory/forget` | `{query}` → кандидаты на удаление (без удаления) |
| GET | `/memory/export?format=json|md` | Экспорт workspace |

## 8. Задачи и подтверждения

| Метод | Путь | Описание |
|-------|------|----------|
| GET | `/tasks?status&priority&project_id&assigned_agent&view=today|overdue|waiting|blocked|approvals|completed_week` | Список; `status` ∈ inbox, planned, in_progress, waiting, needs_approval, blocked, completed, failed, cancelled |
| POST | `/tasks` | `{title, description?, goal?, priority?, deadline?, project_id?, depends_on?: [id], assigned_agent?, follow_up?, show_plan_first?: bool}` |
| PATCH | `/tasks/{id}` | Изменение полей и статуса (валидация переходов) |
| GET | `/tasks/focus` | «На чём сфокусироваться» и «что JARVIS может взять на себя» (Phase 9) |
| GET | `/tasks/{id}` | Задача + шаги + события |
| POST | `/tasks/{id}/pause` · `/resume` · `/cancel` · `/replan` | Управление |
| POST | `/tasks/{id}/steps/{step_id}/retry` · `/skip` | Управление шагом |
| GET | `/approvals?status=pending` | Очередь |
| POST | `/approvals/{id}/decide` | `{decision: "approve_once"|"approve_task"|"reject", pin?, edited_args?}` |

## 8a. Агенты

| Метод | Путь | Описание |
|-------|------|----------|
| GET | `/agents` | Профили (только доступные в текущей фазе) |
| GET | `/agents/{id}` | Инструкции (версии), роль модели, инструменты |
| PATCH | `/agents/{id}` | `{model_role?, enabled?, allowed_tools?}` — инструменты ⊆ policy |
| POST | `/agents/{id}/instructions` | Новая версия инструкций (владелец) |

## 9. Файлы

| Метод | Путь | Описание |
|-------|------|----------|
| GET/POST/DELETE | `/files/folders` | Индексируемые папки |
| POST | `/files/folders/{id}/scan` | Пересканировать |
| GET | `/files?q&mode=name|semantic` | Поиск |
| GET | `/files/{id}` | Метаданные + чанки |
| POST | `/files/extract` | `{path|file_ref}` → текст/таблицы (L1) |
| GET | `/artifacts/{id}/download` | Скачать созданный JARVIS файл |
| GET | `/files/recovery` | Содержимое recovery-папки |
| POST | `/files/recovery/{id}/restore` | Восстановить на исходное место |
| POST | `/files/recovery/{id}/purge` | Окончательно удалить `{pin}` — только владелец, не инструмент |

## 10. Research

| Метод | Путь |
|-------|------|
| POST | `/research` `{question, depth: "quick"|"standard"|"deep", language?}` → task |
| GET | `/research/reports`, `/research/reports/{id}` (+ sources, claims) |

## 11. Голос

**Сделано в Phase 3V (D-24).** Распознавание и озвучка — Azure Speech (REST). Все пути требуют
разблокированную сессию. Аудио и текст не попадают ни в журнал, ни в аудит; перед каждым вызовом
Azure транзакция базы закрыта (урок F-10).

| Метод | Путь | Описание |
|-------|------|----------|
| POST | `/voice/transcribe?workspace_id=…&language=auto\|ru\|uz\|en` | Тело — сырой WAV PCM 16 кГц, моно, 16 бит (`Content-Type: audio/wav`, не multipart: Starlette кладёт большой multipart во временный файл на диске). До `voice_max_bytes` (2 МБ) и `voice_max_seconds` (60 с), не короче 0,3 с. Экран всегда шлёт один язык из переключателя RU / UZ / EN у микрофона (F-11); `auto` — автоопределение среди ru-RU, uz-UZ, en-US, только для API. Вместе с записью в Azure уходят слова-подсказки (phrase list) **только выбранного языка** (F-12; при `auto` — никакие); если Azure отклонит запрос с ним (400), запрос повторяется один раз без него. → `{text, original, corrected, engine, language, confidence, duration_s}`. **3V-2 (D-30):** сервисы пробуются по порядку `engines[язык]`, сервис без ключа пропускается, при сбое сервиса (`voice_unavailable`, `voice_timeout`, `voice_auth`, `voice_rate_limited`, `voice_rejected`) — сразу следующий; при `auto` (D-35, по умолчанию на экране) — ElevenLabs Scribe сам определяет язык (оставляются только ru/uz/en, другой найденный код считается uz), запасной — Azure; правка Claude и словарь — по найденному языку. Если включено `correct`, текст правит модель роли `fast` (Claude): `text` — исправленный, `original` — как услышал сервис. Ничего не создаёт: текст уходит в поле ввода, отправляет владелец. Аудит `voice.transcribe` {seconds, language, confidence, hints, segments[[уверенность, секунды]…], engine, fallbacks[{engine, code}], corrected, device_id} — только числа, без текста (F-13). Из русского и узбекского текста вырезаются метки noise/unknown/pn/ame (F-13) |
| POST | `/voice/speak?workspace_id=…` | `{message_id}` — только готовый ответ JARVIS из разговора этого workspace, иначе `404`. Текст проходит voice formatter (без разметки, до 1 500 символов). → `audio/mpeg`, `Cache-Control: no-store`. Аудит `voice.speak` {chars, language, device_id} |
| POST | `/voice/preview` | `{language, voice}` — «Прослушать» в Настройках: фиксированная фраза выбранным голосом (голос ещё может быть не сохранён). → `audio/mpeg` |
| GET/PUT | `/voice/settings` | `{region, languages, voices{ru,uz,en}, monthly_limit_usd, price_stt_per_hour_usd, price_tts_per_million_chars_usd, phrases{ru,uz,en}, engines{ru,uz,en}, price_openai_per_hour_usd, price_elevenlabs_per_hour_usd, correct, dictionary{ru,uz,en: [{wrong, right}]}}` (3V-2: `engines` — порядок сервисов azure / openai / elevenlabs для языка; `dictionary` — до 200 пар на язык; `phrases` — слова-подсказки по языкам, до 100 на язык, каждое до 50 символов, F-11/F-12; PUT одного языка не трогает остальные); ответ также `key_set`, `engines_ready{azure, openai, elevenlabs}`, `votes{ru,uz,en: {engine: число}}`, `usage{month, stt_seconds, tts_chars, engine_seconds{…}, correction_usd, cost_usd, limit_usd}`, `max_seconds`. Ключ не возвращается никогда. PUT — аудит `voice.settings` {changed} |
| PUT / DELETE | `/voice/key?engine=azure\|elevenlabs` | `{value}` — ключ только записывается или удаляется (SecretStore `voice.azure.api_key`, `voice.elevenlabs.api_key`), `204`. OpenAI своего ключа не имеет: берётся ключ AI-провайдера OpenAI (D-30, C1). Аудит `secret.set` / `secret.delete` |
| POST | `/voice/test?engine=azure\|openai\|elevenlabs` | 3V-2: для OpenAI и ElevenLabs — только 1 с тишины через распознавание, `voices: null`; `409 voice_not_configured`, если у сервиса нет ключа. Для Azure — проверка соединения: список голосов и 1 с тишины через распознавание, на одном (первом из выбранных) языке: с несколькими языками Azure на тишине отвечает 422 «No language was identified» (V-1). → `{ok, engine, voices?, step?, error?, latency_ms}`. Аудит `voice.test` {ok, step, engine} |
| POST | `/voice/compare?language=ru\|uz\|en` | 3V-2: та же запись (сырой WAV, как в transcribe) уходит во все сервисы с ключом одновременно, без правки Claude. → `{language, duration_s, results[{engine, ok, text?, confidence?, error?, latency_ms}]}`. Расход — по каждому ответившему сервису. Аудит `voice.compare` {seconds, language, engines[{engine, ok, latency_ms}]} — без текста |
| GET | `/voice/tts-compare` | UZ-1 «Сравнить голоса»: 8 выдуманных фраз латиницей и кириллицей, у каждой — номера голосов (`phrases[{phrase, script, text, voices[n]}]`), `marks`, `revealed`; имена голосов (`voices[{n, label, average}]`) — только после раскрытия |
| POST | `/voice/tts-compare/play` | `{phrase, n}` — фраза голосом под номером → `audio/mpeg`, `Cache-Control: no-store`, на диск не пишется. Кириллицу каждый голос читает дважды: как написано и переведённой кодом в латиницу. Расход и лимит — как у озвучки; аудит `voice.speak` {chars, language} |
| PUT | `/voice/tts-compare/mark` | `{phrase, script, n, score 1–5 \| null, note ≤ 300}` → то же, что GET |
| POST | `/voice/tts-compare/reveal` | Показать, какой голос какой, и средние оценки → то же, что GET. Аудит `voice.tts_compare.reveal` |
| POST | `/voice/compare/vote` | `{language, engine}` — отметка «лучше всех» для фразы сравнения → `{votes}`. Аудит `voice.compare.vote` |
| DELETE | `/voice/compare/votes` | Сбросить отметки → `{votes}`. Аудит `voice.compare.reset` |
| POST | `/voice/dictionary` | `{language, wrong, right}` (каждое до 50 символов) — пара, одобренная владельцем: в словарь правки и правильное слово в подсказки языка (если его там нет). Более новая пара с тем же `wrong` заменяет старую. → настройки голоса. Аудит `voice.dictionary` {language} — без слов |

Общие отказы: Emergency Stop → `409 kill_switch_active` (как у чата; в плане было 423);
workspace с `contains_client_pii` → `403 voice_disabled_for_client_data` (transcribe, speak);
нет ключа → `409 voice_not_configured`; месячный лимит → `429 voice_limit_reached`.

### 11a. Разговор (Phase 3V-3, D-32)

| Метод | Путь | Описание |
|---|---|---|
| WS | `/voice/talk` | Живой разговор через OpenAI Realtime. Первое сообщение (за 5 с) — `{"type":"auth","token","workspace_id","language":"auto\|ru\|uz\|en"}`, иначе закрытие `4401`. Отказ — `{"type":"error","code"}` и закрытие `4403`: `kill_switch_active`, `not_found`, `voice_disabled_for_client_data`, `talk_not_configured` (нет AI-провайдера OpenAI с ключом), `talk_limit_reached`, а также ответ OpenAI при подключении: `voice_no_credit`, `voice_auth`, `voice_rate_limited`, `voice_unavailable`. Дальше: сервер → `{"type":"ready","model","max_seconds"}`; клиент шлёт звук бинарными кадрами (PCM 16 бит, 24 кГц, моно), сервер шлёт ответ так же. JSON от сервера: `user` / `assistant` `{text}` (что сказано), `interrupt` (владелец перебил — остановить звук), `confirm` `{id, action:"create_task", title, priority, deadline}`, `confirm.result` `{id, ok}`, `usage` `{session_usd, month_usd, limit_usd}`, `error` `{code, detail}` (D-34: `voice_no_credit`, `voice_rate_limited`, `voice_auth`, `voice_unavailable`, `talk_rejected` — `detail` names the setting OpenAI did not accept, `talk_failed` — anything else), `end` `{reason: owner\|silence\|time\|limit\|stopped\|closed\|upstream_closed\|failed, conversation_id}`. JSON от клиента: `{"type":"end"}`, `{"type":"confirm","id","ok"}`. Задача создаётся только после `confirm` с `ok: true` (60 с без ответа — нет). D-35: `language` — `auto` (по умолчанию) или `ru|uz|en`. При `auto` каждый ответ — на языке последней фразы владельца (RU/UZ/EN); при ручном языке — только на нём. Язык распознавания в OpenAI не передаётся никогда (F-22). Модель недоступна аккаунту при подключении → `talk_model_unavailable`. D-39 (F-29): `{"type":"pause","unplayed_s"}` от клиента (приложение ушло в фон) — сервер заканчивает с `reason: paused` и держит разговор 30 минут; обрыв связи (`closed`) — так же. Продолжение — новое подключение с `"resume": <conversation_id>` (и `"unplayed_s"` — сколько секунд ответа телефон не успел проиграть; D-45) в `auth`; если старое подключение того же разговора ещё открыто, сервер сам ставит его на паузу и ждёт до 10 с: сервер отдаёт OpenAI последние 40 реплик и Jarvis договаривает оборванный ответ с места, где владелец перестал слышать, или отвечает на оставшуюся без ответа фразу. Время в фоне не считается в 10 минут и в тишину. Нет такой паузы, прошло больше 30 минут или другое пространство → `talk_resume_expired`; экстренная остановка и пространство с данными клиентов отказывают как обычно и снимают паузу. `ready` несёт `conversation_id`, `talk_id` (D-46: известен сразу; его телефон отдаёт в `resume`) и `resumed`; при продолжении сразу после `ready` — `{"type":"history","items":[{role,text}]}`; как только появилась первая реплика, сервер шлёт `{"type":"conversation","id"}`. Звук не сохраняется; текст — в разговоре чата (`modality: voice`). Аудит `talk.start` {device_id, model, language, resumed}, `talk.end` {device_id, reason, seconds, cost_usd, turns, conversation_id}, `tool.call` (target `talk.<имя>`) — без текста |
| GET/PUT | `/voice/talk/settings` | `{model: gpt-realtime-2.1-mini\|gpt-realtime-2.1, voice, monthly_limit_usd (0–500), memory: bool}`; ответ также `models`, `voices`, `ready`, `usage{month, seconds, cost_usd, limit_usd}`. Неверное значение → `422`. PUT — аудит `talk.settings` {device_id, fields} |

Wake word (`/voice/wakeword/start` · `/stop`) — позже, после Phase 6.

## 12. Навыки и обучение

| Метод | Путь |
|-------|------|
| GET/POST | `/skills` |
| GET | `/skills/{id}` (+ versions) |
| POST | `/skills/{id}/versions` `{definition_yaml, change_note}` → валидация |
| POST | `/skills/{id}/test` `{version, inputs}` → sandbox run |
| POST | `/skills/{id}/activate` `{version}` · `/deactivate` · `/rollback` |
| POST | `/skills/{id}/run` `{inputs}` → task |
| GET | `/learning/insights` (этап 7, L-3…) |

**L-1 (D-62), сделано.** Учится только пространство Personal, поэтому `X-Workspace-Id` не нужен. Нужна сессия владельца.

| Метод | Путь | Что делает |
|-------|------|-----------|
| GET | `/learning/status` | `{enabled, hour, limit: {limit_usd, spent_usd, state: ok\|exceeded}, pending, last_run}` |
| PUT | `/learning/settings` `{enabled?, hour? 0–23, monthly_limit_usd? 0–100}` | ночной разбор, его час, лимит обучения в месяц |
| GET | `/learning/proposals?status=pending\|decided` | карточки: `title, rule, reason, before, after, risk, evidence[{id, kind, message_id, conversation_id, created_at}], status, memory_item_id, created_at, decided_at, expires_at` |
| POST | `/learning/proposals/{id}/accept` | правило → память Personal (действует сразу); журнал `learning.accept` |
| POST | `/learning/proposals/{id}/reject` | журнал `learning.reject` |
| POST | `/learning/proposals/{id}/rollback` | правило → `outdated`, заменённая им запись снова `active`; журнал `learning.rollback` |
| POST | `/learning/run` | «Разобрать сейчас» → `{run: {status: ok\|no_signals\|daily_cap\|limit_reached\|no_model\|failed, signals, proposals, cost_usd}, …status}`; исчерпанный лимит — это ответ, не ошибка |

`GET /audit` для записей `learning.accept|reject|rollback` добавляет `data.title` — название правила из карточки (в самом журнале текста правила нет: он зашифрован в карточке).

### 12a. Профиль (L-2, D-66)

Профили общие, без `X-Workspace-Id`. Какой профиль видит модель, решает пространство запроса: личный — только Personal без данных клиентов, DREAMS — все; поле `university_commissions` (комиссии вузов, коммерческая тайна) — только там же, где личный профиль. Тексты зашифрованы ключом памяти: если память заблокирована, все запросы — `503 memory_locked`.

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/profile` | `{owner, dreams: {version, updated_at, fields, limits, total_limit}, timezone, interview}` |
| PUT | `/profile/{owner\|dreams}` `{fields: {поле: текст}}` | новая версия, если что-то изменилось (`saved`); журнал `profile.updated` |
| GET | `/profile/{owner\|dreams}/versions` | `{items: [{version, status, source, changed_fields, created_at}]}` |
| POST | `/profile/{owner\|dreams}/rollback` `{version}` | новая версия с текстом старой; журнал `profile.rolled_back`; уже действующая — `409` |
| POST | `/profile/interview/start` | анкета: открытый черновик или новый → `{status: asking\|review, step, total, profile, field, value, answers, expires_at}` |
| POST | `/profile/interview/answer` `{text}` | ответ на текущий вопрос → следующий вопрос |
| POST | `/profile/interview/{skip\|back\|finish\|edit}` | пропустить, назад, к черновику, «Исправить» (с первого вопроса, ответы сохранены) → как `GET /profile` |
| POST | `/profile/interview/{confirm\|discard}` | «Подтвердить» (новые версии, журнал `profile.confirmed`) / «Отменить» (`profile.draft_discarded`) |

Отказ фильтра — `422 profile_rejected` `{profile, field, reason: passport|pinfl|card|key|password|token}`, журнал `profile.rejected` (поле и причина, без текста). Больше предела — `422 profile_too_long` `{profile, field|total, limit}`; ничего не обрезается.

### 12b. CRM (CRM-1, D-74)

Только владелец (сессия с PIN), без `X-Workspace-Id`. Ответы с `Cache-Control: no-store`: телефон их не сохраняет. Имя, телефон, заметки и комментарий закрытия зашифрованы ключом памяти: если память заблокирована, все запросы — `503 memory_locked`. Дубль ищется по HMAC номера телефона (`+998…`), не по открытому тексту.

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/crm/meta` | `{managers: [{id, name, active}], today}` (день по часовому поясу владельца) |
| POST / PATCH | `/crm/managers`, `/crm/managers/{id}` `{name?, active?}` | менеджеры — только список имён, не учётные записи |
| GET | `/crm/clients?q=&archived=` | клиенты со счётчиком дел; поиск по имени, телефону, стране |
| GET | `/crm/clients/lookup?phone=` | `{match}` — уже известный клиент с этим номером (в любой записи номера) или `null` |
| POST / PATCH | `/crm/clients`, `/crm/clients/{id}` `{name, phone, country, language, source, note}` | тот же номер — `409 crm_duplicate_phone {client_id}` |
| GET | `/crm/clients/{id}` | клиент и `case_items` |
| POST | `/crm/clients/{id}/archive`, `/restore` | только архив, удаления нет |
| GET | `/crm/cases?brand=&manager_id=&stage=&closed=&q=` | дела (открытые или закрытые) с итогами оплат |
| POST | `/crm/cases` `{client_id \| client: {...}, brand, direction, visa_country, visa_type, manager_id, price_minor, price_currency, note}` | новое дело на этапе 1 |
| GET / PATCH | `/crm/cases/{id}` | дело полностью: клиент, платежи, история |
| POST | `/crm/cases/{id}/stage` `{stage, outcome?}` | этап 1–9 вперёд и назад; для 8–9 нужен результат `visa\|refusal` (`422 crm_outcome_required`), ниже 8 он сбрасывается |
| POST | `/crm/cases/{id}/close` `{reason, comment?}` | причина `expensive\|competitor\|embassy_refusal\|changed_mind\|no_answer\|other`; для `other` комментарий обязателен |
| POST | `/crm/cases/{id}/reopen` | открыть снова |
| POST | `/crm/cases/{id}/payments` `{kind: service\|consular_fee, label, amount_minor, currency: USD\|UZS, due_date}` | платёж «Ожидается» |
| PATCH | `/crm/payments/{id}` | только пока не получен (`409 crm_payment_received`); строка истории `payment_updated` (было → стало), журнал `crm.payment.updated` |
| DELETE | `/crm/payments/{id}` | удалить неполученную оплату, внесённую по ошибке (решение владельца 2026-12-24); строка истории `payment_deleted`, журнал `crm.payment.deleted` (вид, сумма, валюта) |
| POST | `/crm/payments/{id}/receive` `{received_date, rate?}` | «Получено». UZS: курс ЦБ на дату получения или введённый вручную (`rate_source: manual`, журнал `crm.rate.manual`); курса нет — `409 crm_rate_unavailable {date}`, платёж не меняется; сумма в USD фиксируется один раз |
| POST | `/crm/payments/{id}/unreceive` | вернуть в «Ожидается» |
| GET | `/crm/rates/{YYYY-MM-DD}` | курс ЦБ на дату `{date, rate, set_date}`; будущая дата — `422 crm_date_in_future`; не получен — `409 crm_rate_unavailable` |
| GET | `/crm/debts` | `{today, overdue, upcoming, consular}` — просроченные и ожидаемые платежи за услуги и консульские сборы открытых дел; платежи за услуги дела, оплаченного полностью (остаток 0 или переплата), долгом не считаются; у сбора `days_overdue` |

Отказ фильтра номеров документов — `422 crm_rejected {field, reason: passport|pinfl|card|key|password|token}`, журнал `crm.rejected` (поле и причина, без текста). Журнал CRM — без имён, телефонов и заметок.

### 12c. CRM-2 (D-75): документы, статусы лидов, комиссии вузов, «Деньги», Excel

Все запросы CRM несут `X-Workspace-Id` текущего пространства. Комиссии вузов, «Деньги» и выгрузка — **только в Personal без данных клиентов** (как профиль владельца, D-66): в другом пространстве или без заголовка — `403 crm_personal_only`, а дело приходит без `commissions`, `student_total` и без строк истории `commission_*` (`secret: false`). Остальное CRM-2 (шаблоны, чек-листы, статусы лидов, отчёт) — во всех пространствах.

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/crm/meta` | добавлены `lead_statuses`, `lead_groups`, `lead_colors {код: {fill, text}}`, `commission_currencies`, `personal` |
| GET | `/crm/cases?…&lead_status_id=` | фильтр по статусу лида; в каждом деле `lead_status_id`, `call_date`, `docs_summary {done, required, expired, total} \| null` |
| GET | `/crm/cases/{id}` | ещё `docs`, `doc_template_id`, `doc_suggestion` (шаблон по стране + направлению + типу визы, иначе единственный для страны и направления; `null`, если чек-лист уже есть); в Personal — `commissions`, `student_total` |
| GET | `/crm/doc-templates?archived=` | шаблоны `{id, country, direction, visa_type, archived, items: [{id, title, required, has_expiry}]}` |
| POST / PATCH | `/crm/doc-templates`, `/crm/doc-templates/{id}` `{country, direction, visa_type, items, archived?}` | один шаблон на страну + направление + тип визы (без учёта регистра) — иначе `409 crm_template_exists`; пункт без `id` — новый; дела с уже применённым чек-листом не меняются |
| POST | `/crm/doc-templates/{id}/copy` `{country?, visa_type?}` | копия с теми же пунктами |
| POST | `/crm/cases/{id}/docs/apply` `{template_id}` | чек-лист из шаблона или только недостающие пункты («Добавить новые пункты»); история `docs_applied {added}` |
| POST | `/crm/cases/{id}/docs` `{title, required?, has_expiry?}` | свой пункт дела |
| PATCH | `/crm/case-docs/{id}` `{status: missing\|present\|not_needed, valid_until?, note?}` | отметка; `state` в ответе: `expired` / `expiring` (за 30 дней, `days_left`); заметка шифруется |
| GET | `/crm/lead-statuses` | список владельца (10 начальных, цвета его Google-таблицы) |
| POST / PATCH | `/crm/lead-statuses`, `/crm/lead-statuses/{id}` `{name, hint, color, group, position?, archived?}` | удаления нет, только архив; группы `no_answer\|thinking\|hot\|info_given\|lost\|other_region\|contract` (D-85: в отчёте `by_group` дело с этапа 4 и дальше — всегда `contract`) |
| POST | `/crm/cases/{id}/lead-status` `{lead_status_id, call_date?}` | статус лида и «Gaplashilgan sana» (по умолчанию сегодня, будущая — `422`); этап не меняется; закрытое дело — `409 crm_case_closed`; история `lead_status {from, to, call_date}` |
| GET | `/crm/reports/leads?year=&month=` | «Где теряем лиды»: `total`, `by_status`, `by_group`, `by_brand`, `by_source`, `by_manager`, `closed_by_reason`, `closed_by_stage` — только количества. Лид считается в месяце последнего звонка, без звонка — в месяце создания дела |
| GET / POST / PATCH | `/crm/universities` `{name, country, kind: percent\|fixed, percent \| fixed_minor + currency, note, archived?}` | **Personal.** Справочник вузов, условия по умолчанию |
| POST | `/crm/cases/{id}/commissions` `{university_id, kind, percent + tuition_minor \| amount_minor, currency: USD\|UZS\|EUR\|CAD\|GBP, due_date, partner_name?, partner_kind?, partner_percent \| partner_minor}` | **Personal.** Только дело «Учёба за рубежом» (иначе `409 crm_not_study`); процент — от введённой стоимости обучения |
| PATCH / DELETE | `/crm/commissions/{id}` | **Personal.** Только пока не получена (`409 crm_payment_received`) |
| POST | `/crm/commissions/{id}/receive` `{received_date, received_minor?, rate? (UZS), usd_minor? (EUR/CAD/GBP)}` | **Personal.** Курсы ЦБ дня получения (EUR/CAD/GBP через UZS); нет курса — `409 crm_rate_unavailable`, тогда сумма в USD или курс UZS вводятся руками; сумма в USD фиксируется один раз |
| POST | `/crm/commissions/{id}/unreceive` | **Personal.** Вернуть в «Ожидается» |
| GET | `/crm/money?year=&month=` | **Personal.** Получено в USD: оплаты услуг + комиссии за вычетом доли партнёра; по брендам, направлениям, месяцам года; ожидаемое отдельно; консульские сборы не входят; `goal {goal_minor, goal_start, received_usd_minor}` — только полученное с даты начала по сегодня |
| PATCH | `/crm/money/settings` `{goal_minor?, goal_start?}` | **Personal.** Цель (по умолчанию 1 000 000 USD с 01.01.2027) |
| GET | `/crm/rates/{день}?currency=USD\|EUR\|CAD\|GBP` | курс ЦБ валюты на день |
| POST | `/crm/export` `{pin, start: YYYY-MM, end: YYYY-MM, brand?, manager_id?, lead_status_id?, closed?}` | **Personal + PIN ещё раз** (`401 invalid_pin`). Файл `.xlsx` (`Content-Disposition: attachment`, `no-store`): лист на месяц («Lid statusi» со списком и цветом, «Gaplashilgan sana» `ДД.ММ.ГГГГ`, «Telefon raqami» текстом…), скрытый лист «Statuslar», лист «Jami» с таблицей и диаграммой. Не больше 24 месяцев (`422 crm_period_too_long`). JARVIS файл не хранит; журнал `crm.export {rows, start, end, filters}` |

Журнал CRM-2: `crm.template.*` (`created`, `updated`, `archived`, `restored` — с названием шаблона «страна · направление · тип визы»; повторный «Вернуть» ничего не пишет), `crm.case.docs`, `crm.case.doc`, `crm.lead_status.*`, `crm.case.lead_status`, `crm.university.*`, `crm.commission.*`, `crm.money.settings`, `crm.export` — только id, статусы, даты и количества, без имён, телефонов, вузов, процентов и сумм комиссий.

`GET /version.json` (без входа, `no-store`) — `{build}` собранного интерфейса (F-49): открытая страница сравнивает его со своим и предлагает «Обновить».

## 13. Автоматизации

| Метод | Путь |
|-------|------|
| GET/POST | `/automations` (POST возвращает карточку сценария, `enabled=false` до approve) |
| POST | `/automations/{id}/approve` · `/enable` · `/disable` · `/run-now` · `/dry-run` |
| PATCH/DELETE | `/automations/{id}` (PATCH сбрасывает approve) |
| GET | `/automations/{id}/runs` |
| POST | `/automations/pause-all` |

## 14. Business

| Метод | Путь |
|-------|------|
| POST | `/business/datasets/import` (multipart CSV/XLSX + mapping) |
| GET/DELETE | `/business/datasets`, `/business/datasets/{id}` |
| GET/POST/PATCH/DELETE | `/business/kpis` |
| POST | `/business/kpis/{id}/compute` `{from, to}` |
| GET | `/business/dashboard` |
| GET/POST/PATCH | `/business/risks` |
| POST | `/business/reports` `{type: weekly|monthly|custom, period}` → task |

## 15. Backup

| Метод | Путь |
|-------|------|
| GET | `/backups` |
| POST | `/backups` (создать сейчас) |
| POST | `/backups/{id}/verify` |
| POST | `/backups/{id}/restore` `{pin}` — требует перезапуска core |

## 16. Коды ошибок
`unauthorized, locked, forbidden, pin_required, invalid_pin, invalid_launch_code, invalid_transition, permission_denied, approval_required, kill_switch_active, not_found, validation_error, workspace_required, provider_error, provider_unavailable, budget_exceeded, not_supported_on_platform, conflict, rate_limited, internal_error`.

Phase 2 (D-10): `provider_not_configured` (у роли нет провайдера/модели или нет ключа), `provider_not_allowed` (провайдер не разрешён для PII-workspace), `provider_auth` (ключ отклонён), `provider_timeout`, `provider_refused` (отказ модели по содержанию — без fallback), `model_unavailable`, `fallback_declined`, `cg1_blocked`, `unsupported_attachment`, `run_not_found`.

Phase 3V (D-24): `voice_not_configured` (409, нет ключа Azure), `voice_unavailable` (502), `voice_timeout` (504), `voice_auth` (502, сервис не принял ключ; у Azure — или регион), `voice_permission` (502, 3V-2 F-17: ключ верный, но без нужного доступа — ElevenLabs `missing_permissions`), `voice_no_credit` (402, 3V-2 F-18: на счёте сервиса нет денег — OpenAI `insufficient_quota`/`credit_balance_exhausted`, ElevenLabs `quota_exceeded`/402), `voice_rate_limited` (429, лимит запросов сервиса), `voice_rejected` (502, Azure ответил 400), `voice_limit_reached` (429, месячный лимит JARVIS), `audio_too_long` (413), `audio_invalid` (422, не WAV 16 кГц моно или короче 0,3 с), `voice_disabled_for_client_data` (403), `nothing_to_speak` (422).
Phase 3V-3 (D-32, WebSocket `/voice/talk`): `talk_not_configured` (нет AI-провайдера OpenAI с ключом), `talk_limit_reached` (месячный лимит разговора), `talk_failed` (OpenAI прервал разговор, причина неизвестна), `talk_rejected` (OpenAI не принял настройку; D-34), `talk_model_unavailable` (модель недоступна аккаунту OpenAI; D-34), `talk_resume_expired` (разговор нельзя продолжить: больше 30 минут в фоне; D-39).
