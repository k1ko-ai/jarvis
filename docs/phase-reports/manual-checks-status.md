# Manual checks R1 / R2 / R3: current status

Snapshot of the owner's manual acceptance checks, to resume after a break.
The full check lists and evidence are in [phase-1.md](phase-1.md) (R1, section 9) and
[phase-2.md](phase-2.md) (R2, section 9) and [phase-3.md](phase-3.md) (R3, section 9.1). Status as of 2026-12-11.

## 2026-12-19/20: Карта, живой разговор (F-32…F-41), решения D-53…D-61

Решения (журнал `docs/CHANGELOG_DECISIONS.md`, ветка `docs/roadmap-after-3v3`):

- D-53: GPT-6 Astra (OpenAI) — кандидат для этапа 4 (аудит безопасности) и этапа 7 L-5 (сравнение
  с Claude). Через тот же ключ OpenAI, ничего не устанавливается, computer use не используется.
- D-54: ответы владельца на ночной отчёт: таблица «старая фаза → этап 1–14», Карта в Настройках,
  обучение ($2/мес, разбор в 03:00, модель fast, карточки на Главной, поля профиля DREAMS),
  правила этапа 11, начинаем с L-1.
- D-55: поправки к таблице: 3W → этап 5 TG; Windows Agent только с подтверждением каждого действия
  или не делать; FR = File Agent + Research (документы клиентов только в CG-1).
- D-56: F-32…F-34. D-57: F-35. D-58: F-36. D-59: этап 5б «Лиды и менеджеры» (только в roadmap).
- D-60: F-37, F-38, T-1. D-61: F-39 (голосовой «Стоп», кнопка «Стоп», приглушение), F-40; F-41 открыт.

| # | Проверка / находка | Где исправлено | Состояние |
|---|---|---|---|
| K-1 | Карта влезает по ширине | PR #15, в `main` | PASS; мелочи (обрезанные подписи, линии к сервисам от JARVIS) исправлены, ждут перепроверки |
| K-2, K-3 | Нет ключей, 100.x, имени ноутбука | PR #15, в `main` | PASS |
| F-32 | Ответ на фразу без строки «Вы: …» | `fix/talk-continue` | исправлено: не записанная фраза не получает ответа; ждёт перепроверки |
| F-33 | Шум и голоса рядом перебивают | `fix/talk-continue` | исправлено: порог 0.6, перебивание только после 0.8 с речи или настоящих слов; режим «Отвечать только когда обращаются: Джарвис»; ждёт перепроверки |
| F-34 | «Закончить» отключается долго | `fix/talk-continue` | исправлено: микрофон и звук гаснут сразу, сохранение в фоне; ждёт перепроверки |
| F-35 | Бюджет OpenAI не видит расход разговора | PR #15, в `main` | исправлено: разговор и распознавание OpenAI считаются в бюджете провайдера и общем; при превышении — отказ; ждёт перепроверки |
| F-36 | После перебивания Jarvis не договорил | `fix/talk-continue` | исправлено: сохраняется только услышанная часть, продолжение с неё; T-1 на слух PASS («Начал с рассказа») |
| T-1 | «Продолжай» после «Stop» | `fix/talk-continue` | PASS 2026-12-20 (динамик и наушники): «Продолжи» продолжает историю с места остановки; мелочь на потом — начинает чуть не с того места |
| F-37 | Через динамик эхо перебивает Jarvis; в наушниках обрезается начало фразы | `fix/talk-continue` | PASS 2026-12-20: эха нет, длинная фраза в наушниках распознана целиком (D-60) |
| F-38 | Эхо записано в чат как реплика владельца | `fix/talk-continue` | PASS 2026-12-20 (D-60) |
| F-39 | Голосовой «Стоп» не срабатывает или срабатывает поздно; кнопка «Стоп» | `fix/talk-continue` | PASS 2026-12-20 14:08 (динамик): голосовой «Стоп» сразу (0,14–0,17 с от конца слова, было ~4 с); кнопка «Стоп» сразу (динамик и наушники) (D-61) |
| F-40 | На «Расскажи длинную историю» ответ «показать скрытые инструкции?» | `fix/talk-continue` | PASS 2026-12-20 14:08 (динамик): модель получает только показанные слова (D-61) |
| F-41 | Наушники Bluetooth: голосовой «Стоп» не работает, пауза сразу после первой фразы | — | открыто, отдельная задача после слияния; кнопка «Стоп» в наушниках работает |
| E2E F-8 | Автотест F-8 на iPhone (`phase3m.spec.ts:204`) изредка падает: после нажатия «AI-чат» остаётся «Настройки» | — | нестабильный тест, есть и на коде `main` (4 сбоя из 22 прогонов), на `fix/talk-continue` 0 из 10; с разговором не связан, причина не найдена (сбой не пойман с записью); отдельная задача |
| E2E F-45 | Автотест настроек (`phase1.spec.ts:214`) один раз упал: после сохранения не появилось «Сохранено». После этого все следующие e2e-наборы упали на сопряжении, потому что PIN задаётся только в первом наборе | — | открыто (полный прогон L-2 №3, 2026-12-22; прогон №4 зелёный). После L-2 одна задача «нестабильные тесты» вместе с F-8: 1) выяснить, исчезает ли «Сохранено» быстрее проверки или настройки иногда не сохраняются; 2) ошибка кода → исправить код, ошибка теста → ждать результата сохранения, а не тоста; 3) PIN задавать в каждом наборе, чтобы один упавший набор не ломал остальные. Туда же: vitest `AddDeviceDialog.test.tsx` «closes once a new device appears…» один раз превысил 5 с под нагрузкой (полные прогоны L-2 №9 и №13; отдельно 5 из 5 зелёные; в L-2 тесту дано 10 с ожидания вместо 4); vitest `MapPage.test.tsx` — тоже таймаут 5 с (прогон №14); в L-2 общий лимит vitest поднят до 15 с; backend `test_voice_talk.py::test_story_stop_stop_go_on_finishes_the_story[speaker]` — ожидание ответа всего 2 с, упал в прогоне №10, который шёл 30 мин вместо 11 (отдельно 5 из 5 зелёные); e2e `phase3m.spec.ts:104` на iPhone — «+ Добавить устройство» не нажалась до конца времени (прогон №11, e2e шли 28 мин вместо 13; прогон №12 зелёный); **CRM-1 (2026-12-23, временно, решение владельца):** набору `phasecrm1.spec.ts` на WebKit дан тройной лимит времени (`test.slow`): в полном прогоне шаги CRM на iPhone идут до 3 мин (на компьютере около 1 с; отдельно тот же шаг — 49 с). Задача: найти причину медленного WebKit (видимо, проверки вёрстки и ввода на WebKit под Windows), а не поднимать лимиты дальше |
| F-46 | Профиль: отказы по длине (поле и весь профиль) не пишутся в Журнал, в отличие от отказов по паролю, карте и паспорту | — | открыто, после L-2 (замечание владельца 2026-12-22) |
| F-47 | Журнал показывает технические названия с кодами: «tool.call memory.search», «talk.start» / «talk.end». Нужно по-русски: «Поиск в памяти», «Живой разговор начат» / «завершён» | — | открыто, после L-2 (замечание владельца 2026-12-22) |
| F-48 | В «Тест-R1» поиск по памяти нашёл запись «ofis internetini NetTest beradi»: чья это память? | — | проверено 2026-12-22 по копии базы (только чтение): поиск по памяти всегда ищет в одном пространстве (`workspace_id` обязателен); в «Тест-R1» 2 активные записи, обе созданы 7 дек. из разговоров самого «Тест-R1» (проверки R1, выдуманные данные); у Personal свои 2 записи. Текст записей зашифрован и не расшифровывался. Закрыть, если владелец согласен |
| F-49 | iPhone: после выхода новой версии приложение (PWA) показывает старый экран из кэша, пока его не перезапустить полностью (повторная проверка L-2, 2026-12-23: пункты 3 и 4 сначала выглядели как FAIL) | — | открыто, после L-2: новая версия подхватывается сама или появляется «Есть обновление — обновить», без ручного перезапуска. То же в браузере на ноутбуке: на повторной проверке CRM-1 (2026-12-24) страница была старой до Ctrl+F5. **CRM-2 (ветка `phase-crm2/docs-money`):** полоса «Вышла новая версия JARVIS. Обновить» по `version.json`, автообновление без ввода; ждёт проверки CRM2-11 **Повторная проверка CRM-2 (2026-12-26):** CRM2-11 PASS; найдено: при возврате в приложение страница обновлялась сразу (бездействие считалось с момента ухода), и первое нажатие попадало в другую кнопку — исправлено в той же ветке: возврат в приложение считается действием. |
| F-50 | Ключ шифрования: при запуске JARVIS проверяет, есть ли зашифрованные данные, только по записям памяти. Если ключ пропал, записей памяти нет, а профиль L-2 (или позже CRM) есть, JARVIS создаст новый ключ, и старые данные станут нечитаемы | — | исправлено в ветке `phase-crm1/cases` (до таблиц CRM): проверка по памяти, профилю и CRM, тест `test_a_profile_without_memory_items_keeps_its_key` и тест CRM; закрыть после слияния CRM-1 |
| F-51 | CRM: пока JARVIS ждёт курс ЦБ (без интернета 15–20 с), окно «Получено» выглядит зависшим. Показывать «Получаю курс ЦБ…» | — | открыто, после CRM-1 (пожелание владельца 2026-12-24, слияние не блокирует). **CRM-2 (ветка `phase-crm2/docs-money`):** «Получаю курс ЦБ на <дата>…» и ручной ввод сразу; ждёт проверки CRM2-10 |
| F-52 | Журнал: у строк «Вход», «Разблокировка» и строк устройств виден внутренний код устройства вместо его имени | — | исправлено в ветке `phase-crm2/docs-money` (замечание владельца 2026-12-26 к CRM-2): имя устройства, удалённое — «устройство (удалено)», неверный PIN — «неверный PIN»; проверено владельцем 2026-12-27 (RC-9 PASS: «Вход · iPhone») |
| F-53 | CRM: суммы с копейками показываются с одним знаком после запятой («836,7 USD»); нужно всегда два знака («836,70 USD») | — | открыто, не блокирует (пожелание владельца 2026-12-27 после RC-6) |
| F-54 | Excel, лист «Jami»: на оси количества могут быть дробные деления; нужны только целые числа, подпись «Lidlar soni» — у оси количества | — | открыто, не блокирует (пожелание владельца 2026-12-27 после RC-2) |
| F-55 | **Важно.** Остановка рабочего JARVIS: `Stop-ScheduledTask` переводит задачу `\JARVIS\JARVIS backend` в «Готово», а процесс JARVIS (pythonw `-m app.main`) продолжает работать и держать порт 8000 (замечено 2026-12-27 перед повторной проверкой CRM-2) | — | открыто: нужен скрипт остановки, который после остановки задачи останавливает процессы JARVIS из основной папки и проверяет, что порт 8000 свободен и процессов не осталось; иначе — ошибка. До исправления после каждой остановки проверять порт и процессы вручную |
| F-56 | E2E на iPhone (WebKit): `phasecrm2.spec.ts:89` «a document template for France» упал в двух полных прогонах UZ-1 подряд (2026-12-27; №2 — общий таймаут 7,3 мин, №3 — не увидел сообщение «Шаблон в архиве: Франция · Виза · шенген»). В №3 шаблон в архив ушёл (список шаблонов пуст), а сообщения уже не было: оно держится 3,5 с, а шаги на WebKit в конце полного прогона идут минутами. Отдельно 5 из 5 зелёные (трейс: сообщение видно через 0,01–0,8 с после «В архив»), весь файл CRM-2 отдельно — 11 из 11 дважды. Вывод: не ошибка CRM-2, а медленный WebKit на ноутбуке (F-45); на рабочем JARVIS и на iPhone не проявляется | — | тест исправлен (2026-12-28, ветка `fix/f56-archive-test`): «В архив» проверяет список шаблонов — шаблон ушёл из списка, появился в «Архиве» с кнопкой «Вернуть из архива» и вернулся обратно; исчезающее сообщение больше не проверяется. Полный прогон 2026-12-28 показал вторую причину: в конце прогона каждое действие на WebKit идёт 20–45 с, и тест целиком не укладывался в 9 мин; поэтому создание шаблона и архив — теперь два отдельных теста, у каждого свой лимит. Медленный WebKit (F-45) остаётся открытым |

Карта и F-35 слиты владельцем в `main` (PR #15, 012217e); 12 проверок PR и 6 проверок `main`
на GitHub зелёные.
PR #16 (`fix/e2e-voice-warmup`, прогрев микрофона тестового браузера) слит владельцем 2026-12-20.

Тест `e2e/phase3v.spec.ts` «a spoken phrase goes to the composer…» (компьютер) падал и на чистом
`main` (3 из 3 полных `scripts\test.ps1`): в свежем тестовом браузере первый запуск микрофона и
звука занимает секунды, первая фраза записывала ~0,1 с, сервер отвечал «запись слишком короткая».
Продуктовый код ни при чём. Исправление теста (прогрев звука перед первой фразой) — отдельная
ветка `fix/e2e-voice-warmup`. Ветка разговора `fix/talk-continue` пушится после неё, когда полный
`scripts\test.ps1` пройдёт 3 из 3.

Перепроверка F-32…F-34, F-36 и T-1 возможна только на сборке с веткой разговора: в `main` этих
исправлений ещё нет.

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
| M1-1 | `scripts\test.ps1` | PASS (run by Claude on the laptop, Part 3 commit 32a60fd) |
| M1-2 | `tailscale serve` + `tailscale-check.ps1` | PASS: `https://saodat.tail4ef838.ts.net` → `http://127.0.0.1:8000`, tailnet only, no Funnel |
| M1-3 | iPhone paired through «Добавить устройство» | PASS: iPhone in the same tailnet as the laptop (Tailscale account of the laptop); device «iPhone» connected 2026-12-10 13:18 UTC; JARVIS works in **Chrome** on the iPhone |
| M1-4 | Icon on the Home Screen, PIN asked on reopen | PASS (owner, 2026-12-11): icon added through Safari, paired by pasting the link from «Добавить устройство» (device «iPhone» connected 2026-12-10 19:23 UTC; the earlier Chrome-tab device is revoked). PIN on reopen is seen again in M2 stage 15 |
| M1-5 | Over mobile internet, live sync with the laptop | PASS (owner, 2026-12-11): Wi-Fi off, mobile data (3G), JARVIS «В сети», the AI chat answered «привет» (messages from the iPhone stored 11:44:54 and 11:46:55 UTC, checked by Claude in the DB read-only). One drop to «Ноутбук недоступен» on the way: the laptop did not sleep (no power events, on AC, backend answered throughout); the iPhone stopped sending after 11:46:31 UTC — a phone-side drop. Finding F-8 seen on this screen |
| M1-6 | Without Tailscale it does not open | PASS (owner, 2026-12-11): VPN off in Tailscale → «Ноутбук недоступен — работаю офлайн»; VPN on → «В сети» again |
| M1-7 | Revoke reaches the iPhone within a second | PASS (owner, 2026-12-11 17:50–17:51 local): iPhone revoked from the laptop and paired again |

Note: on iPhone every browser, Chrome included, is WebKit, and an app added to the Home Screen
keeps its own storage, separate from the browser tab. Offline mode (part 2) works only in the
Home Screen app, so M1-4 comes before part 2.

## M2 (Phase 3M part 2, offline mode on the iPhone): in progress

Owner on the iPhone 17 Pro Max, Home Screen app, 2026-12-11 around 00:30–00:45 Tashkent time
(2026-12-10 ~19:30–19:45 UTC). Laptop on, JARVIS with commits 0ff587a (part 2) and 4c8a781 (F-6).

| # | Check | Result |
|---|-------|--------|
| M2-1 | Stage 14: offline mode switched on with the PIN | PASS: «Включён», «Копия от 11 дек., 00:31» (owner photo) |
| M2-2 | Stage 15: Tailscale VPN off on the iPhone → «Ноутбук недоступен — работаю офлайн» | PASS (owner): banner shown, VPN switched off in the Tailscale app («Not Connected») |
| M2-3 | Stage 15: chat, tasks and memory readable offline; a task queued | PASS (owner): chat, tasks and memory visible; task «Тест оффлайн 1» created offline. A chat message through the queue was not tried by hand (covered by the e2e test «offline mode: … catches up exactly once») |
| M2-4 | Stage 16: VPN on again → the queue reaches the laptop exactly once | PASS (owner, checked by Claude in the DB read-only): one task «Тест оффлайн 1», `client_task_id` 01M9GQCVXAEABVB3PV63J1WPV7, created 2026-12-10 19:40:16 UTC, no duplicate |
| M2-5 | Stage 17: «Выйти и стереть данные» | PASS (owner, 2026-12-11; checked by Claude in the DB read-only): device «iPhone» 01M9GPJ9F785… revoked 11:36:36 UTC; the iPhone paired again as a new device 01M9JEC4746S… at 11:38:48 UTC |

## M3 (Phase 3M part 3: autostart)

| # | Check | Result |
|---|-------|--------|
| M3-1 | Stage 11: `power-settings.ps1`, the laptop stays awake on AC | PASS (owner, 2026-12-11): green «OK: while plugged in, the laptop stays awake and JARVIS stays reachable» |
| M3-2 | Stage 12: the laptop browser paired to http://127.0.0.1:8000 | PASS (owner, 2026-12-11, photo 18:42 local): JARVIS home with the owner's data on 127.0.0.1:8000; new device «Windows» 01M9JNDF0V58… paired 13:41:52 UTC (checked by Claude in the DB read-only) |
| M3-3 | Stage 13: autostart, JARVIS answers after a reboot with nothing started by hand | PASS (owner, 2026-12-12, SignIn mode). Startup mode refused the password (Microsoft account, see F-9), so `install-autostart.ps1 -Mode SignIn` → «Task created»; task `\JARVIS\JARVIS backend` Ready, logon trigger, user trave, Limited, runs `backend\.venv\Scripts\pythonw.exe -m app.ops.supervise` (checked by Claude). Reboot check: Windows booted 01:27:26 local, the task started 01:27:46, backend `start` 01:27:58 (autostart.log, 20:27:58 UTC), port 8000 held by the process the task started, health `ok`, memory unlocked; JARVIS opened on the laptop and on the iPhone («В сети», photos 01:31–01:33). JARVIS starts after sign-in to Windows, not before it |

### Находки фазы 3M

**F-6. Статус провайдеров на главной устаревает: «Ошибка», хотя чат отвечает** (найдено владельцем
2026-12-10 на iPhone; исправлено 2026-12-10, коммит 4c8a781; **перепроверено владельцем 2026-12-11:
PASS** — оба провайдера на главной «Работает»; в базе `ok` с 19:39 UTC).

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

**F-7. На iPhone страница увеличивается после нажатия на поле ввода** (найдено при M2-1,
2026-12-11; исправлено 2026-12-11, коммит 2f1eb4a; **перепроверено владельцем 2026-12-11: PASS** —
при нажатии на поле страница не увеличивается).

- Что видно: после ввода PIN в «Офлайн-режим на этом устройстве» экран остаётся приближенным,
  справа обрезаны «Включён» и вкладка «Настройки»; вернуть масштаб можно только щипком.
- Причина: iOS сам приближает страницу, когда фокус попадает в поле со шрифтом меньше 16 px; у нас
  поля наследуют 15 px (`app.css`: `html, body { font-size: 15px }`, `input { font: inherit }`).
- Предлагаемое исправление: шрифт полей ввода, списков и textarea не меньше 16 px (запрет масштаба
  через `maximum-scale` не применять — он мешает людям, которым нужно увеличение). Тест: e2e
  проверяет вычисленный `font-size` ≥ 16 px у всех полей на экранах телефона.
- Исправлено: в `app.css` у `input, select, textarea` задано `font-size: 16px` (масштаб не
  запрещён). Тест `expectInputsAtLeast16px` (e2e/helpers.ts) идёт вместе с проверкой 44 px на
  каждом экране телефона и отдельно на поле PIN офлайн-режима. Без исправления тест падает
  (находит 9 полей по 15 px). `scripts\test.ps1`: ALL TESTS PASSED.
- Перепроверка: на iPhone открыть JARVIS со значка, нажать в любое поле (PIN, сообщение в чате,
  новая задача) — страница не должна увеличиваться, «Настройки» и «Включён» видны целиком.

**F-8. На iPhone верхняя панель уходит под строку состояния, под нижней панелью лишний отступ**
(найдено владельцем 2026-12-11 во время M1-5, приложение со значка «Домой»; исправлено 2026-12-11,
коммит f6bd9fb; перепроверка 1: FAIL; исправление 2; **перепроверка 2 владельцем 2026-12-11: PASS**).

- Что видно: при прокрутке верхняя панель (JARVIS, пространство, кнопки) уезжает под часы и
  батарею iPhone и частично скрывается; приходится тянуть экран вниз. Под нижней панелью лишнее
  пустое место.
- Причина: приложение со значка рисует под строкой состояния и полоской «Домой»
  (`viewport-fit=cover`, `black-translucent`), а верхняя панель не делала отступ на безопасную
  зону сверху (`safe-area-inset-top`). Снизу нижняя панель добавляла всю безопасную зону (34 px)
  плюс 4 px. На экране чата высота не учитывала безопасные зоны, и прокручивалась вся страница.
- Исправлено: безопасные зоны — переменные `--safe-top/right/bottom/left` (`tokens.css`).
  Верхняя панель закреплена сверху, её фон заходит под строку состояния, содержимое ниже неё;
  нижняя панель заходит в зону полоски «Домой» не больше чем на 14 px (ссылки не ближе 20 px к
  нижнему краю); высота чата, окна, всплывающие сообщения и экран входа учитывают безопасные
  зоны. Масштаб не запрещён.
- Тест (`phase3m.spec.ts`, профили iPhone 17 Pro Max и телефон 390×844): задаёт безопасные зоны
  iPhone 17 Pro Max (сверху 62 px, снизу 34 px; сам Playwright их не эмулирует), прокручивает
  «Настройки» и проверяет, что панель у верхнего края, её содержимое ниже 62 px, нижняя панель
  у нижнего края с отступом 20–34 px под ссылками, а экран чата не прокручивается целиком.
  Без исправления тест падает (содержимое панели на 19 px).
- Известное ограничение: в iOS 26 у приложений со значка бывает лишнее место снизу из-за ошибки
  WebKit (частично исправлено Apple в iOS 26.1). Если отступ снизу останется после исправления,
  это, скорее всего, она.
- Перепроверка: закрыть JARVIS (смахнуть вверх) и открыть со значка; прокрутить «Настройки»
  вниз и вверх — панель с JARVIS и кнопками всё время видна целиком под часами; под нижней
  панелью нет большого пустого места; в чате поле ввода видно над нижней панелью.
- Перепроверка 1 (владелец, 2026-12-11, после M1-7, JARVIS закрыт и открыт со значка): FAIL. Строка
  JARVIS/«В сети»/замок/красная кнопка под часами даже без прокрутки, видна только строка «Personal»;
  под нижней панелью пустая полоса. Новая сборка до iPhone дошла (журнал: 12:51:01 UTC iPhone загрузил
  `index-mnhW8Owv.css` с `--safe-top`). Вывод: в приложении со значка iOS отдаёт
  `env(safe-area-inset-top)` = 0 при `black-translucent`, поэтому отступ не появляется. Тест этого не
  видел: Playwright не эмулирует безопасные зоны, тест подставлял 62 px сам.
- Исправление 2 (2026-12-11): строка состояния `black` вместо `black-translucent` (`index.html`): iOS
  сам начинает страницу ниже часов, от `env(safe-area-inset-top)` это не зависит. iOS запоминает стиль
  при добавлении значка, поэтому значок нужно добавить заново. В «Настройки → Устройства» добавлена
  строка «Экран»: со значка ли открыт JARVIS, безопасные зоны сверху и снизу, размеры окна и экрана —
  то, что сообщает сам iPhone; по ней разбираем нижнюю полосу. Тесты: `index.html` со стилем `black`,
  строка «Экран» (e2e), измерение экрана (unit), скриншоты верха в тесте F-8.
- Перепроверка 2: удалить значок JARVIS, добавить заново через Safari (этап 6), подключить; старое
  «iPhone» на ноутбуке отозвать. Прислать фото верха, низа и строки «Экран» из «Настроек».
- Перепроверка 2 (владелец, 2026-12-11, новый значок «Домой»): PASS. Верх целиком виден под часами,
  при прокрутке не уезжает; нижнее меню у самого низа, без пустой полосы.

**F-9. `install-autostart.ps1` написал «Task created», хотя Windows отклонила задачу** (найдено при
M3-3, 2026-12-11/12; исправлено; **проверено владельцем 2026-12-12: PASS** — на неверный пароль ERROR без ложного «Task created»).

- Что видно: в PowerShell от имени администратора `Register-ScheduledTask` ответил «Неверное имя
  пользователя или пароль» (0x8007052e), а следом зелёная строка `Task created: \JARVIS\JARVIS backend
  (Startup).`; `Get-ScheduledTask -TaskPath '\JARVIS\'` задачу не находит.
- Причина: команды модуля ScheduledTasks (CIM) не учитывают `$ErrorActionPreference = 'Stop'`,
  заданное в скрипте, поэтому ошибка не попадала в `catch`. Та же ошибка была в
  `uninstall-autostart.ps1` (мог написать «removed», не удалив задачу).
- Исправлено: у всех команд планировщика `-ErrorAction Stop`; «Task created» только после того, как
  задача найдена в планировщике; `uninstall` проверяет, что задачи больше нет.
- Тест `backend/tests/test_autostart_scripts.py` (только Windows): копии скриптов с подменёнными
  командами планировщика (ошибка «неверный пароль», задача не появилась, удаление отклонено) и
  проверка текста: у каждой команды планировщика `-ErrorAction Stop`. На старых скриптах падают 4
  теста из 6. Первая версия теста по ошибке создала настоящую задачу `\JARVIS\JARVIS backend`
  (SignIn, программа во временной папке pytest, ни разу не запускалась): Claude её удалил, тест
  переписан так, чтобы подмены нельзя было перекрыть, и после каждого теста проверяет планировщик.
- Почему Windows отклонила пароль: учётная запись Microsoft, включён вход только через Windows Hello
  (`DevicePasswordLessBuildVersion = 2`); в этом режиме вход по паролю для задачи, скорее всего,
  невозможен. Варианты для M3-3: запуск при входе (`-Mode SignIn`) или выключить «только Windows
  Hello» — владелец выключил «только Windows Hello» (2026-12-12), но пароль задаче всё равно не
  подошёл; поставлен запуск при входе (`-Mode SignIn`), он пароля не требует.
- Живая проверка исправления (владелец, 2026-12-12 00:53): исправленный скрипт на отклонённый пароль
  написал `ERROR: Windows did not accept the task: Неверное имя пользователя или пароль.`, без
  «Task created». `scripts\test.ps1`: ALL TESTS PASSED.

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
