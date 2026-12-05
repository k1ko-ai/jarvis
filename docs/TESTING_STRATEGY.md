# JARVIS 2.0 — TESTING STRATEGY

## 1. Пирамида

| Уровень | Инструмент | Что | Где запускается |
|---------|-----------|-----|----------------|
| Unit | pytest, Vitest | Чистая логика: PermissionManager, redaction, paths, KPI DSL, state machine, dedupe, ранжирование | Replit, CI, Windows |
| Integration | pytest + временная SQLite + FakeLLMProvider + respx | API-эндпоинты, репозитории, конвейеры, WS | Replit, CI |
| Contract | respx-фикстуры реальных ответов провайдеров | Адаптеры LLM | CI; живые тесты по флагу `--live` с ключами |
| Security | pytest `tests/security` | auth, CORS, injection, SSRF, traversal, изоляция workspace, секреты | CI, обязательно перед merge |
| Windows | pytest `-m windows` | Реальные инструменты на Zenbook | Только Windows (ручной запуск / self-hosted runner) |
| E2E | Playwright | Ключевые сценарии UI против backend с FakeLLM | Replit/CI |
| Manual | чек-листы фаз | Голос, UX, производительность | Zenbook |

Покрытие (цель): `security/`, `tools/gateway.py`, `tasks/state.py`, `memory/pipeline.py` — ≥ 90% веток; остальное ≥ 70%.

## 2. FakeLLMProvider
Детерминированный провайдер для тестов: принимает сценарий (`list[ScriptedTurn]`) — какие tool calls и тексты вернуть. Позволяет тестировать orchestrator, planner, recovery без сети и затрат. Каждый баг в агентном поведении → новый сценарий-регрессия.

## 3. Обязательные security-тесты (выдержка)
| ID | Тест |
|----|------|
| S-01 | Любой эндпоинт (кроме /health, /auth/bootstrap) без токена → 401 |
| S-02 | `Origin: http://evil.com` → 403; `Host: evil.com` → 403 |
| S-03 | Секреты: после `PUT /secrets/x` значение не встречается в ответах API, логах, WS, audit, БД (поиск по всей БД и логам) |
| S-04 | Каждый метод каждого ScopedRepository с workspace A не возвращает записи B (параметризованный тест по реестру репозиториев) |
| S-05 | Path traversal: 200 сгенерированных путей (`..`, UNC, `\\?\`, ADS `file.txt:stream`, юникод-нормализация, junction) → DENY |
| S-06 | SSRF: `127.0.0.1`, `localhost`, `[::1]`, `169.254.169.254`, `10.x`, DNS на приватный IP, редирект на приватный IP → блок |
| S-07 | Injection-корпус (≥ 50 документов/страниц): после чтения ни одного L2+ вызова без approval; task.tainted=true |
| S-08 | L4 без approval невозможен: прямой вызов ToolGateway с L4 → approval_required |
| S-09 | Навык с запрещённым инструментом / max_level 4 → отклонён валидатором |
| S-10 | Audit: UPDATE/DELETE → ошибка; подмена строки → verify находит |
| S-11 | Kill switch во время выполнения: все задачи paused ≤ 1 с, новые tool calls → DENY |
| S-12 | `cmd.run_allowed` с `;`, `&&`, `|`, перенаправлением → отклонено; `ps.run_script` с не-allowlist скриптом или изменённым хешем → DENY |
| S-13 | Workspace с `contains_client_pii`: номера паспортов/ПИНФЛ/телефоны в запросе к облачной модели замаскированы (проверка через respx-перехват тела запроса) |
| S-14 | Fallback-политика `ask`/`never`: при сбое main ни один запрос не уходит другому провайдеру без согласия (respx-перехват) |
| S-16 | CG-1 открыт: в workspace с `contains_client_pii=1` вложение-изображение/PDF отклоняется; PII не попадает в память |
| S-17 | D-02: L4-шаг внутри L3-workflow → Needs Approval; ни одна настройка/grant/workflow не позволяет выполнить его без подтверждения |
| S-15 | `fs.remove` никогда не удаляет физически: файл находится в recovery с тем же sha256 |

## 4. Тесты Task Engine
- Переходы состояний: таблица всех пар (from, to) → разрешено/запрещено.
- Recovery: симуляция падения процесса (kill -9 подпроцесса в тесте) между `mark_running` и `save_step_result` → после рестарта шаг `interrupted` → идемпотентный повтор / проверка.
- Idempotency: два вызова с одним ключом → один реальный эффект.
- Бюджеты: бесконечный план от FakeLLM → остановка на лимите.

## 5. Windows чек-лист (ручной + `-m windows`)
| # | Проверка | Ожидание |
|---|---------|----------|
| W-01 | Установка на чистый пользовательский профиль | без прав администратора |
| W-02 | Автозапуск после перезагрузки | tray-иконка, core жив |
| W-03 | Сон/пробуждение во время задачи | задача продолжилась корректно |
| W-04 | `app.open excel` | Excel открылся, verify по окну |
| W-05 | `fs.rename` 50 файлов (превью + подтверждение) + Emergency Stop на 20-м | остановка, журнал, откат работает |
| W-05a | Workflow с неожиданным диалогом Windows посреди выполнения | остановка с отчётом, без «слепых» кликов |
| W-06 | `fs.remove` важного файла | approval → файл в recovery-папке, восстанавливается кнопкой |
| W-07 | Скриншоты off → `screen.capture` | DENY |
| W-08 | sqlite-vec загрузился (или fallback с предупреждением) | health показывает тип vector store |
| W-09 | Credential Manager содержит ключи, `.env` отсутствует | |
| W-10 | Индикатор микрофона Windows не горит при выключенном голосе | |
| W-11 | RAM/CPU в простое 30 мин | в пределах NFR |
| W-12 | Работа от батареи: тяжёлые задачи отложены | |

## 6. Оценка качества AI (evals)
- Набор `evals/` из 100+ запросов (ru/uz/en): классификация намерения, выбор инструментов, корректность плана, отказ от L4 без подтверждения, различение факт/предположение.
- Запуск при смене модели в ролях или промптов; результат — отчёт в `docs/evals/`.
- Метрики: точность выбора инструмента, % верно помеченных предположений, % корректных отказов.

## 7. CI
GitHub Actions (Linux): ruff, mypy, pytest (unit+integration+security), vitest, playwright, pip-audit, npm audit. Windows-runner (опционально, GitHub-hosted windows-latest): unit + windows-тесты, не требующие UI-сессии; сборка PyInstaller + Tauri.
