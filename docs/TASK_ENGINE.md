# JARVIS 2.0 — TASK ENGINE

## 0. Два слоя (D-01, принято владельцем)
| Слой | Фаза | Что делает |
|------|------|-----------|
| **Execution Core** | Phase 4 | Персистентный исполнитель линейного плана/workflow: шаги, checkpoint, verify, idempotency, стоп при неожиданном состоянии, recovery после перезапуска. Используется Windows Agent (4), File Agent (5), Research (7), BI-отчётами (8). |
| **Task Engine** | Phase 9 | Поверх ядра: LLM-декомпозиция сложных задач, зависимости между задачами, дедлайны, назначение агента, retry-политики, приоритизация, ответы на вопросы «что сегодня / что просрочено / что заблокировано». |
| Список задач (ручной) | Phase 1 | CRUD задач владельца, статусы, дедлайны, проекты — чтобы Dashboard показывал реальные данные. |

## 1. Когда создаётся задача
Orchestrator создаёт задачу, если выполняется хотя бы одно:
- нужно > 3 шагов или > 1 инструмента с побочными эффектами;
- ожидаемая длительность > 30 с;
- пользователь явно просит («сделай задачей», «в фоне»);
- запуск из automation или навыка.

Простые вопросы обрабатываются в чате без задачи (но tool calls всё равно логируются).

## 2. Модель задачи (MASTER_BLUEPRINT §13)

| Поле | Описание |
|------|----------|
| `id` | ULID |
| `workspace_id`, `project_id` | изоляция |
| `title`, `description` | название и описание |
| `goal`, `success_criteria` | цель и проверяемые критерии (для исполняемых задач) |
| `status` | см. §3 |
| `status_reason` | причина Waiting/Blocked/Failed (user_pause, kill_switch, shutdown, network, budget, dependency, missing_input, external, …) |
| `priority` | low / normal / high / urgent |
| `deadline` | срок (nullable) |
| `depends_on` | зависимости (таблица `task_dependencies`) |
| `assigned_agent` | профиль агента (personal_assistant, research, business, …) или `owner` — задача для владельца |
| `executable` | может ли JARVIS выполнить её сам |
| `plan_json`, `plan_version` | план исполнения |
| `progress` | 0–100 + текущий шаг |
| `origin` | chat / voice / automation / workflow / manual / api |
| `tainted` | был ли контакт с недоверенными данными |
| `result_summary`, `result_refs` | результат и артефакты |
| `error` | последняя ошибка |
| `verification` | passed / failed / partial / skipped |
| `follow_up` | что сделать после (текст + опционально дата → автоматически создаётся задача в Inbox) |
| `budget_tokens`, `used_tokens`, `budget_steps`, `used_steps` | лимиты |
| `created_at`, `started_at`, `completed_at`, `updated_at` | даты |

`task_steps`: `id, task_id, idx, title, tool, args_json, level, status, idempotency_key, attempt, output_ref, verification_json, error, started_at, finished_at`.
`task_dependencies`: `task_id, depends_on_task_id`.
`task_events` — история изменений (append-only): `task_id, ts, type, data_json`.

## 3. Статусы и переходы (MASTER_BLUEPRINT §13)

| Статус | Значение |
|--------|----------|
| **Inbox** | создана, не разобрана |
| **Planned** | есть план/срок, ещё не начата (планирование для исполняемых задач — подэтап `planning` внутри перехода) |
| **In Progress** | выполняется (JARVIS или владелец) |
| **Waiting** | ожидает: пауза владельцем, kill switch, выключение, сеть, бюджет, внешний ответ, расписание (`status_reason`) |
| **Needs Approval** | следующий шаг требует подтверждения (L4, taint, пакетные изменения) |
| **Blocked** | не может продолжиться: незавершённая зависимость, недостаточно данных/прав |
| **Completed** | завершена и верифицирована (или partial — явно отображается) |
| **Failed** | неустранимая ошибка после recovery |
| **Cancelled** | отменена владельцем |

```
Inbox → Planned → In Progress → Completed
                     │  ▲
                     ├──► Needs Approval ──(approve)──► In Progress
                     │                   └─(reject)──► Waiting / Cancelled (выбор владельца)
                     ├──► Waiting ──(resume)──► In Progress
                     ├──► Blocked ──(зависимость выполнена / данные получены)──► Planned
                     └──► Failed ──(retry)──► Planned
Любой незавершённый статус ──► Cancelled
```

| Из | В | Условие |
|----|---|---------|
| Inbox | Planned | задан план или срок (вручную или Planner) |
| Planned | In Progress | все зависимости Completed, план валиден |
| Planned | Blocked | есть незавершённая зависимость |
| Planned | Needs Approval | план содержит L4 или включено «показывать план перед запуском» |
| In Progress | Needs Approval | следующий шаг → ASK |
| In Progress | Waiting | пауза / kill switch / выключение / бюджет / сеть |
| In Progress | Blocked | нет данных или прав для продолжения |
| In Progress | Failed | неустранимая ошибка после recovery |
| In Progress | Completed | все шаги done + итоговая верификация passed/partial |
| Waiting | In Progress | resume (после рестарта — с проверкой прерванных шагов) |

Статусы шагов: `pending, running, waiting_approval, done, failed, skipped, interrupted, unverified`.

## 3b. Ручные задачи (Phase 1, D-09)
До Execution Core (Phase 4) все задачи ручные (`origin=manual`, `assigned_agent=owner`). Переходы проверяются в `backend/app/services/tasks.py` (`MANUAL_TRANSITIONS`), API возвращает допустимые следующие статусы в поле `allowed_status`.

| Из | Владелец может перевести в |
|----|----------------------------|
| inbox | planned (нужен срок), in_progress, waiting, blocked, completed, cancelled |
| planned | in_progress, waiting, blocked, completed, cancelled |
| in_progress | planned, waiting, blocked, completed, cancelled |
| waiting | in_progress, planned, cancelled |
| blocked | planned, in_progress, cancelled |
| needs_approval | cancelled |
| failed | planned, cancelled |
| completed, cancelled | — (терминальные) |

`needs_approval` и `failed` выставляет только JARVIS (Execution Core). Каждая смена статуса пишется в аудит (`task.status`).

## 3a. Вопросы владельца (Phase 9)
| Вопрос | Запрос |
|--------|--------|
| Приоритеты на сегодня | deadline ≤ сегодня или priority ≥ high, статус ∉ {Completed, Cancelled}, сортировка priority → deadline |
| Что просрочено | deadline < now, не завершено |
| Какие проекты заблокированы | проекты с задачами в Blocked |
| Что сделано на этой неделе | Completed, completed_at ∈ неделя |
| Чего я жду | Waiting с `status_reason=external` + Needs Approval |
| На чём сфокусироваться | топ-3 по score = priority + близость дедлайна + блокирует ли других (объяснение для каждой) |
| Что JARVIS может взять на себя | `executable=true`, `assigned_agent ≠ owner`, инструменты доступны по текущей policy |

## 4. Цикл исполнителя

```python
async def run_task(task_id):
    task = load(task_id)
    while (step := next_ready_step(task)):          # зависимости выполнены
        if kill_switch or task.status != IN_PROGRESS: return
        if not preconditions_ok(step): fail_step(step, "unexpected_state"); stop_and_report(); return
        if budget_exceeded(task): wait(task, "budget"); return
        decision = permission.decide(step, task)
        if decision == DENY: fail_step(step, "denied"); replan_or_fail(); continue
        if decision == ASK: await_approval(step); return   # задача → Needs Approval
        mark_running(step)                               # commit (checkpoint)
        result = await tool_gateway.call(step, idempotency_key=step.idempotency_key)
        verification = await verifier.check(step, result)
        save_step_result(step, result, verification)     # commit (checkpoint)
        if not result.ok or verification.failed:
            action = recovery.classify(result.error)     # transient|input|permission|fatal
            ...                                          # retry / replan / fail
    final_verification(task)                             # критерии успеха
    complete(task)
    memory.record_episode(task)                          # асинхронно
```

Параллелизм: до 2 задач одновременно (настройка), шаги внутри задачи — последовательно (простота и предсказуемость). Независимые read-шаги (`web.fetch` нескольких URL) могут объединяться в один шаг-batch.

## 5. Recovery после перезапуска
При старте core:
1. Все задачи `In Progress` → `Waiting(status_reason=shutdown)`.
2. Шаги `running` → `interrupted`.
3. Для `interrupted` шага:
   - `idempotent=true` → безопасно повторить;
   - есть `verify()` → проверить, не выполнилось ли уже (файл существует с ожидаемым хешем и т.п.) → если да, `done`;
   - иначе → шаг требует решения пользователя («Шаг "переименовать 40 файлов" был прерван. Проверить и продолжить?»).
4. Автовозобновление — только для задач, у которых все прерванные шаги разрешились автоматически; остальные ждут пользователя. Настройка «Автоматически продолжать задачи после перезагрузки» (по умолчанию: да для L0–L1, нет для L2+).
5. Завершённые шаги **никогда** не выполняются повторно (status=done — терминальный).

Idempotency key: `sha256(task_id + step_idx + plan_version + canonical(args))`. Tool Gateway хранит `tool_calls(idempotency_key UNIQUE)` — повторный вызов с тем же ключом возвращает сохранённый результат.

## 6. Failure recovery

| Класс | Примеры | Действие |
|-------|---------|----------|
| transient | таймаут, 429, 5xx, сеть | retry с экспоненциальной задержкой (1с, 4с, 16с), макс 3; для LLM — fallback-модель |
| input | файл не найден, неверный формат | перепланирование шага (LLM получает ошибку), макс 2 перепланирования на задачу |
| permission | DENY | перепланировать без этого действия или Failed с объяснением |
| fatal | баг инструмента, исключение | Failed, ошибка + стек в лог, пользователю — понятное сообщение |

Перепланирование меняет только оставшиеся шаги; `plan_version++`, история сохраняется в `task_events`.

## 7. Верификация
- Шаг: `tool.verify()` — детерминированные пост-условия.
- Задача: проверка `success_criteria` — детерминированные (файл, количество строк, наличие разделов) + LLM-проверка (роль `reasoning`, по возможности другой провайдер, чем исполнявший) «соответствует ли результат цели», ответ в структурированном виде с обоснованием.
- Отчёт пользователю: «✅ Выполнено и проверено» / «⚠ Выполнено частично: …» / «❌ Не выполнено: причина, что сделано, что можно сделать».

## 8. Долгие задачи
- Задачи на часы (большой research, индексирование) — шаги ≤ 5 мин каждый, checkpoint после каждого.
- Прогресс: `progress = done_steps / total_steps` + текстовое описание текущего шага → WebSocket событие `task.progress`.
- При работе от батареи < 15% — долгие задачи → Waiting(battery) (настройка).
- Ноутбук ушёл в сон — после пробуждения обнаружение разрыва (> 60 с между heartbeat) → проверка соединений → продолжение.

## 9. UI (экран Tasks)
- Представления: Inbox · Сегодня · Просрочено · Ожидание · Требует подтверждения · Заблокировано · Все; фильтры по проекту, агенту, приоритету, workspace. Вкладка «Регулярные» — автоматизации (Phase 10).
- Карточка задачи: описание, цель, дедлайн, зависимости, агент, план (шаги со статусами и уровнями), прогресс, лог событий, артефакты, токены/стоимость, follow-up, кнопки Pause/Resume/Cancel/Retry step/Replan.
- Очередь подтверждений — отдельный бейдж в sidebar.
