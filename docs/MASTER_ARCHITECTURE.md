# JARVIS 2.0 — MASTER ARCHITECTURE

Версия: 1.1 · Дата: 2026-11-30 · Статус: Phase 0
Главный документ: **MASTER_BLUEPRINT.md** (владелец). Этот документ его детализирует; изменения v1.1 — в BLUEPRINT_ALIGNMENT.md.
Целевое устройство: ASUS Zenbook, Windows 11 x64, 16 GB RAM, SSD, без NVIDIA GPU.

---

## 1. Краткое резюме решений (Architecture Decision Summary)

| # | Решение | Выбор | Почему |
|---|---------|-------|--------|
| ADR-01 | Форма приложения | Локальный backend (Python) + web UI, упакованный в Tauri 2 | Минимальная нагрузка на ноутбук (WebView2 уже есть в Windows 11), один код UI для браузера и desktop |
| ADR-02 | Backend | Python 3.12 + FastAPI + Uvicorn | Лучшая экосистема для AI, документов и автоматизации Windows |
| ADR-03 | Frontend | TypeScript + React + Vite + Tailwind | Зрелый стек, легко генерируется Replit Agent, легко поддерживать |
| ADR-04 | Хранилище | SQLite (WAL) — один файл `jarvis.db` | Локально, надёжно, бэкап = копия файла |
| ADR-05 | Векторный поиск | `sqlite-vec` внутри той же БД + FTS5, за интерфейсом `VectorStore` | Нет отдельного сервера; есть fallback на numpy |
| ADR-06 | AI orchestration | Собственный тонкий слой (agent loop + state machine), без LangChain | Контроль, отладка, сохранение состояния, нет «магии» |
| ADR-07 | Провайдеры LLM | Адаптеры над официальными SDK (OpenAI, Anthropic, Google) + OpenAI-compatible | Переключение через конфиг ролей, без переписывания кода |
| ADR-08 | Агенты | Один исполнительный цикл + 11 профилей агентов (Blueprint §4C) | Не плодим процессы; агент = инструкции + роль модели + разрешённые инструменты + область памяти |
| ADR-09 | Задачи | Execution Core (Phase 4) + Task Engine (Phase 9) на одной машине состояний в SQLite | Один исполнитель для всех агентов, переживает перезапуск, нет повторов (D-01, принято) |
| ADR-10 | Планировщик | Собственный цикл + `croniter` поверх таблицы `automations` | Один источник истины, прозрачная политика пропущенных запусков |
| ADR-11 | Голос | Push-to-talk + облачный STT/TTS (Azure Speech — есть uz-UZ); wake word позже (openWakeWord) | Узбекский нормально работает в облаке; hands-free — после стабилизации (Blueprint §5) |
| ADR-12 | Windows Agent | Отдельный модуль внутри backend, только через Tool Gateway + Permission Manager | Ни одно действие не выполняется в обход проверок |
| ADR-13 | Секреты | Windows Credential Manager (`keyring`), `.env` только для разработки | Ключи не лежат в открытом виде на диске |
| ADR-14 | Самообучение | Память + уроки + декларативные workflow (YAML), без самоизменения кода, модели, policy | Реальное накопление опыта, только с одобрения владельца |
| ADR-15 | Уровни разрешений | L0 Observe · L1 Prepare · L2 Execute low-risk · L3 Delegated autonomy (режим) · L4 Owner confirmation | Blueprint §8 + D-02 (принято) |
| ADR-16 | Fallback моделей | Политика never/ask/auto на роль, без молчаливого переключения | Blueprint §6 |
| ADR-17 | PII клиентов | Compliance Gate CG-1 ОТКРЫТ: реальные клиентские PII не обрабатываются; флаг, обнаружение, маскирование и блокировки — только защитные меры | MASTER_BLUEPRINT §20 |

---

## 2. Общая схема

```
┌───────────────────────────────────────────────────────────────────┐
│                    Tauri 2 shell (Windows)                        │
│   WebView2 → React UI   │  tray icon │ global hotkeys │ kill switch│
└──────────────┬────────────────────────────────────────────────────┘
               │ HTTP + WebSocket, 127.0.0.1:<random port>, Bearer token
┌──────────────▼────────────────────────────────────────────────────┐
│                 JARVIS Core (Python, FastAPI)                     │
│                                                                   │
│  API layer ── Auth ── Rate limit ── Event bus (WebSocket)         │
│      │                                                            │
│  ┌───▼──────────────── AI Core ───────────────────────────────┐   │
│  │ Context Manager → Intent/Goal → Planner → Executor loop    │   │
│  │ Agent profiles (11): Assistant, Research, Business, File…  │   │
│  │ Verification Engine · Failure Recovery                     │   │
│  └───┬───────────────────────┬────────────────────────────────┘   │
│      │                       │                                    │
│  ┌───▼─────────┐   ┌─────────▼──────────┐   ┌──────────────────┐  │
│  │ LLM Gateway │   │ Tool Gateway       │   │ Memory Manager   │  │
│  │ roles→models│   │ registry + schema  │   │ write pipeline   │  │
│  │ fallback    │   │ Permission Manager │   │ hybrid retrieval │  │
│  │ cost/usage  │   │ Approval queue     │   │ workspace filter │  │
│  └───┬─────────┘   │ Audit log          │   └────────┬─────────┘  │
│      │             └──┬───────┬────────┬┘            │            │
│      │      ┌─────────▼┐ ┌────▼─────┐ ┌▼──────────┐  │            │
│      │      │ Windows  │ │ Files &  │ │ Web       │  │            │
│      │      │ Agent    │ │ Documents│ │ Research  │  │            │
│      │      └──────────┘ └──────────┘ └───────────┘  │            │
│                                                       │            │
│  Task Engine (state machine) · Scheduler · Learning loop          │
│  Voice service (STT/TTS/wake word) · Backup service · Health      │
│                                                                   │
│  SQLite jarvis.db (WAL) + sqlite-vec + FTS5   │  data/ folder     │
└───────────────────────────────────────────────────────────────────┘
        │ HTTPS (только исходящие)
        ▼
  OpenAI · Anthropic · Google · Azure Speech · Search API
```

### Процессы
1. **jarvis-ui** — Tauri (Rust shell, ~30–60 MB RAM) + WebView2.
2. **jarvis-core** — Python backend (sidecar), один процесс, asyncio. Целевое потребление в простое: < 300 MB RAM, ~0% CPU.
3. **jarvis-voice-listener** — опциональный поток внутри core, включается только при активированном wake word.

Никаких Docker, Redis, Postgres, Celery на ноутбуке: они не дают пользы для одного пользователя и усложняют восстановление.

---

## 3. Модули и ответственность

| Модуль | Ответственность | Документ |
|--------|-----------------|----------|
| `api` | REST + WebSocket, аутентификация, валидация | API_SPECIFICATION.md |
| `core.orchestrator` | Цикл обработки запроса (12 шагов) | этот документ §4 |
| `core.planner` | Декомпозиция задачи в план со шагами и рисками (Phase 9; в Phase 4 — линейные планы/workflow) | TASK_ENGINE.md |
| `core.executor` | Execution Core: выполнение шагов через Tool Gateway (Phase 4) | TASK_ENGINE.md |
| `core.verifier` | Проверка результата каждого шага и задачи | §5 |
| `llm` | Провайдеры, роли моделей, fallback, учёт стоимости | TECH_STACK.md §6 |
| `memory` | 6 уровней памяти, запись/поиск/правка/удаление | MEMORY_ARCHITECTURE.md |
| `tools` | Реестр инструментов, JSON-схемы, уровни разрешений | WINDOWS_AGENT.md |
| `security` | Permission Manager, approvals, audit, secrets, injection guard, kill switch | SECURITY_ARCHITECTURE.md |
| `agents.windows` | Приложения, файлы, Office, UI-автоматизация, скриншоты | WINDOWS_AGENT.md |
| `agents.files` | Парсинг, индексирование, извлечение данных | WINDOWS_AGENT.md §6 |
| `agents.research` | Поиск, загрузка, извлечение, сверка, отчёты | §7 |
| `business` | Workspaces, KPI, отчёты, анализ | BUSINESS_BRAIN.md |
| `voice` | STT, TTS, push-to-talk, wake word | VOICE_SYSTEM.md |
| `tasks` | Задачи, шаги, статусы, recovery | TASK_ENGINE.md |
| `automations` | Расписания, мониторинг, запуски | AUTOMATION_ENGINE.md |
| `learning` | Feedback, анализ, предложения, навыки, sandbox | SELF_LEARNING_ARCHITECTURE.md |
| `ops` | Логи, health, бэкапы, миграции | BACKUP_AND_RECOVERY.md |

---

## 4. Конвейер обработки запроса (Request Pipeline)

Каждое сообщение пользователя проходит 12 шагов. Шаги 1–4 — один дешёвый LLM-вызов (роль `fast`), если запрос простой; сложные запросы идут к роли `reasoning`.

| Шаг | Что происходит | Реализация |
|-----|----------------|-----------|
| 1. Понять | Язык, намерение, сущности | `IntentClassifier` (роль `fast`, structured output) |
| 2. Цель | Формулировка цели + критерий успеха | поле `goal`, `success_criteria` |
| 3. Контекст | История диалога + релевантная память текущего workspace | `ContextManager.build()` с токен-бюджетом |
| 4. Ресурсы | Нужны ли интернет / файлы / приложения / инструменты | список кандидатов-инструментов |
| 5. Декомпозиция | Простой запрос → прямой ответ; сложный → задача | порог: >1 инструмента с побочными эффектами или >3 шагов |
| 6. План | Шаги, инструменты, входы/выходы, зависимости | `Planner` → `task_steps` |
| 7. Риски | Уровень разрешения каждого шага, необратимость | `RiskAssessor` (детерминированные правила + LLM) |
| 8. Выполнение | Только разрешённые шаги; L4 → очередь подтверждения | `Executor` → `ToolGateway` |
| 9. Проверка | Проверка факта выполнения (файл существует, ответ API 2xx и т.д.) | `Verifier` |
| 10. Исправление | До 2 попыток с другой стратегией; затем — честный отчёт | `FailureRecovery` |
| 11. Отчёт | Что сделано, что нет, где результат | шаблон отчёта |
| 12. Опыт | Эпизод в episodic memory, кандидаты в semantic/procedural | `MemoryWritePipeline` (асинхронно) |

**Принцип честности:** результат шага считается выполненным только при положительной верификации. Если инструмент вернул успех, но верификация не подтвердила — статус `unverified`, пользователь видит это явно.

---

## 5. AI Core — состав

| Компонент | Тип | Описание |
|-----------|-----|----------|
| Main reasoning agent | профиль роли `general` | Диалог, принятие решений, выбор: ответить или создать задачу |
| Task planner | сервис + LLM `reasoning` | Строит план в JSON по схеме `PlanSchema` |
| Task executor | детерминированный код | Идёт по шагам, вызывает инструменты, пишет checkpoint |
| Research agent | профиль `research` | Инструменты: `web.search`, `web.fetch`, `research.save_source` |
| File agent | профиль `files` | Инструменты: `fs.*`, `doc.*` |
| Business assistant | профиль `business` | Инструменты: `biz.*`, данные только своего workspace |
| Memory manager | сервис | Запись, дедупликация, retrieval, ревизия |
| Tool selection engine | сервис | Фильтрует инструменты по профилю, уровню разрешений и контексту, отдаёт LLM ≤ 15 инструментов |
| Verification engine | сервис | Пост-условия инструментов + LLM-проверка соответствия цели |
| Failure recovery | сервис | Классификация ошибок: transient / input / permission / fatal |
| Context manager | сервис | Сборка промпта: system + профиль + память + история + данные (помечены как недоверенные) |

Профили агентов — это не отдельные процессы. Профиль = `instructions` + `allowed_tools` + `model_role` + `memory_scope`. Это убирает накладные расходы мульти-агентных фреймворков и упрощает отладку.

### 5.1 Профили агентов (MASTER_BLUEPRINT §4C)

| Профиль | Роль модели | Основные инструменты | Макс. уровень | Фаза |
|---------|-------------|---------------------|---------------|------|
| Personal Assistant | main | memory.*, tasks.*, time | L1 | 2 |
| Learning & Memory Agent | fast / summarization | memory.* (запись через pipeline), feedback | L1 | 3 (память) / 11 (уроки) |
| Windows Agent | main | app.*, ui.*, cmd.run_allowed, ps.run_script, screen (по согласию) | L2 (+L4 по подтверждению) | 4 |
| File Agent | main | fs.*, doc.* | L2 (+L4 по подтверждению) | 5 |
| Research Agent | research | web.search, web.fetch, research.* — **без инструментов записи и действий** | L1 | 7 |
| Browser Agent | main | browser.* (отдельный профиль) | L2 (+L4 по подтверждению) | 7 |
| Business Agent | reasoning | biz.* (только текущий workspace) | L1 | 8 |
| Finance Analyst | reasoning | biz.analyze_pnl, datasets, doc.create_xlsx | L1 | 8 |
| Marketing Agent | reasoning | research (только чтение), biz.*, doc.create_* | L1 | 8 |
| Strategy Agent | reasoning | чтение памяти/данных workspace, research | L1 | 8 |
| Project Manager | main | tasks.*, projects.* | L1–L2 | 9 |

Выбор агента: автоматически (intent → профиль) или вручную в чате. Изменения инструкций агента — новые версии, одобряемые владельцем; инструменты агента не могут превышать policy.

---

## 6. Потоки данных и границы доверия

```
TRUSTED:   пользовательский ввод из UI/голоса (после аутентификации)
           системные правила (security_policy.yaml — read-only для агента)
UNTRUSTED: веб-страницы, письма, документы, содержимое файлов, ответы API,
           результаты OCR, выводы других моделей о внешних данных
```

Недоверенные данные попадают в контекст только внутри блока:
```
<untrusted_data source="web:https://..." id="src_42">
...
</untrusted_data>
```
Если в контексте задачи присутствуют недоверенные данные, Permission Manager повышает требования: любое действие уровня ≥ L2, предложенное после чтения таких данных, требует подтверждения (taint tracking). Подробно — SECURITY_ARCHITECTURE.md.

---

## 7. Research engine (сводка)

1. `web.search` — через абстракцию `SearchProvider` (Tavily / Brave Search API / SerpAPI; выбирается в настройках).
2. `web.fetch` — httpx, лимит 2 MB, таймаут 20 с, только http/https, блок приватных IP (SSRF-защита).
3. Извлечение текста — `trafilatura`; PDF — через File agent.
4. Каждое утверждение отчёта связано с `research_sources.id`. Утверждения без источника помечаются «предположение».
5. Сверка: факт считается подтверждённым при ≥ 2 независимых источниках или 1 первичном (официальный сайт, документация, регулятор).
6. Отслеживание тем — через automations (`research.watch`) с diff между запусками.

---

## 8. Нефункциональные требования

| Параметр | Цель |
|----------|------|
| Холодный старт приложения | < 5 с |
| RAM в простое (UI + core) | < 450 MB |
| CPU в простое | < 1% (wake word выключен), < 5% (включён) |
| Первый токен ответа в чате | < 2 с (зависит от провайдера) |
| Потеря данных при сбое питания | ≤ последняя незавершённая транзакция (SQLite WAL) |
| Восстановление после перезагрузки Windows | автоматическое, без повтора завершённых шагов |
| Работа без интернета | чат недоступен (если нет локальной модели), всё остальное — UI, память, файлы, задачи — доступно |

---

## 9. Эволюция

- Локальные модели: через Ollama как OpenAI-compatible provider. На Zenbook без дискретной GPU реалистичны модели 3–8B в 4-bit, медленно; используются только для задач роли `fast` (классификация, извлечение) и офлайн-режима.
- Мобильный доступ: **в v1, Phase 3M (D-07)**. Zenbook — единственный сервер и единственное хранилище данных; телефон — клиент через Tailscale (`tailscale serve`, HTTPS внутри tailnet). Backend по-прежнему слушает только 127.0.0.1, порты наружу не открываются, Tailscale Funnel запрещён. Устройства подключаются через сопряжение (QR) и получают отзываемый device-токен; PIN — на каждом устройстве (SECURITY_ARCHITECTURE §2, §2a). Телефон работает онлайн, пока ноутбук включён и не спит; без связи — офлайн-режим с зашифрованным кэшем и очередью сообщений (D-08, SECURITY_ARCHITECTURE §2b). JARVIS запускается сам при включении ноутбука (§2c).
- Синхронизация между устройствами: не нужна — данные одни, на ноутбуке. Облачный сервер не используется (D-07). Бэкап в OneDrive-папку в зашифрованном виде.
- **Переносимость backend (D-08).** Backend должен переехать на мини-ПК или VPS без переделок. Правила для всех фаз:
  1. Ядро не зависит от ОС: Windows-специфичный код — только за `PlatformAdapter` и в инструментах Windows; backend запускается и проходит тесты на Linux (CI на Ubuntu).
  2. Пути, хост, порт, allowed origins/hosts — только из конфигурации; никаких путей ноутбука в коде.
  3. `SecretStore` с бэкендами: `keyring` (Windows), env/зашифрованный файл (Linux).
  4. Все данные — в одном `JARVIS_DATA_DIR`; переезд = бэкап на старом хосте → restore на новом (переезжают и зарегистрированные устройства).
  5. Клиенты знают только один адрес — tailnet-имя `jarvis`; при переезде имя переносится на новый хост.
  6. Инструменты Windows (Phase 4+) при удалённом backend выполняются на ноутбуке как «Windows-узел» за тем же `ToolGateway` (D-01 не меняется).
  Сравнение вариантов хостинга — HOSTING_OPTIONS.md.

Связанные документы: см. PROJECT_STRUCTURE.md (карта кода) и DEVELOPMENT_ROADMAP.md (порядок реализации).
