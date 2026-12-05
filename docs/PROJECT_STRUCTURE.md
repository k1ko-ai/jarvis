# JARVIS 2.0 — PROJECT STRUCTURE

Монорепозиторий. Правило: модуль создаётся в той фазе, где он реально реализуется. Никаких пустых папок «на будущее».

**Это целевая структура после всех фаз.** Точное дерево Phase 0 и её ограниченный SQLite/Tauri bootstrap описаны в `PHASE_0_SPEC.md` §6. Остальные модули создаются только в фазе, где они реализуются.

```
jarvis/
├── README.md
├── .gitignore                      # .env, data/, *.db, dist/, node_modules/, .venv/
├── .env.example                    # имена переменных без значений
├── docs/                           # эти документы
├── config/
│   ├── config.example.toml         # порты, пути, лимиты, флаги фич
│   ├── security_policy.example.yaml
│   └── ps_scripts/                 # allowlist PowerShell-скриптов (Phase 4)
│
├── backend/
│   ├── pyproject.toml              # uv, зависимости с группами: core, windows, voice, dev
│   ├── uv.lock
│   ├── alembic.ini
│   ├── migrations/                 # Alembic
│   ├── app/
│   │   ├── main.py                 # создание FastAPI, lifespan (миграции, recovery, scheduler)
│   │   ├── config.py               # pydantic-settings
│   │   ├── deps.py                 # DI: db session, current workspace, auth
│   │   ├── api/
│   │   │   ├── router.py
│   │   │   ├── ws.py               # WebSocket hub
│   │   │   └── routes/             # auth, system, settings, providers, chat, memory,
│   │   │                           # tasks, approvals, files, research, voice, skills,
│   │   │                           # automations, business, backups, audit
│   │   ├── core/
│   │   │   ├── orchestrator.py     # 12-шаговый конвейер
│   │   │   ├── context.py          # ContextManager, токен-бюджет
│   │   │   ├── intent.py
│   │   │   ├── planner.py
│   │   │   ├── executor.py
│   │   │   ├── verifier.py
│   │   │   ├── recovery.py
│   │   │   ├── agents.py           # 11 профилей агентов (agent_profiles), выбор агента
│   │   │   ├── prompts/            # *.md системные промпты (версионируются)
│   │   │   └── events.py           # внутренний event bus → ws
│   │   ├── llm/
│   │   │   ├── types.py            # ChatRequest, ChatChunk, ToolCall, ...
│   │   │   ├── gateway.py          # роли, fallback, учёт usage, бюджет
│   │   │   └── providers/          # openai.py, anthropic.py, google.py, openai_compat.py, fake.py (тесты)
│   │   ├── tools/
│   │   │   ├── base.py             # Tool, Level, ToolResult
│   │   │   ├── registry.py
│   │   │   ├── gateway.py          # ToolGateway: validate→permission→approval→run→verify→audit
│   │   │   ├── fs.py, docs.py, web.py, memory_tools.py, apps.py, ui.py, screen.py, cmd.py, biz.py, notify.py
│   │   │   └── simulators.py       # dry-run реализации для sandbox
│   │   ├── platform/
│   │   │   ├── base.py             # PlatformAdapter
│   │   │   ├── windows.py          # pywinauto, mss, pywin32
│   │   │   └── null.py             # Linux/Replit
│   │   ├── security/
│   │   │   ├── auth.py             # session token, PIN, lock
│   │   │   ├── permissions.py      # PermissionManager.decide
│   │   │   ├── policy.py           # загрузка/валидация security_policy.yaml
│   │   │   ├── approvals.py
│   │   │   ├── audit.py            # хеш-цепочка
│   │   │   ├── secrets.py          # SecretStore (keyring | env)
│   │   │   ├── redaction.py
│   │   │   ├── pii.py              # обнаружение/маскирование/блокировка PII (CG-1, защитные меры)
│   │   │   ├── injection.py        # маркировка untrusted, детектор
│   │   │   ├── paths.py            # безопасная нормализация путей
│   │   │   ├── netguard.py         # SSRF-защита
│   │   │   └── killswitch.py
│   │   ├── memory/
│   │   │   ├── models.py, repository.py (ScopedRepository)
│   │   │   ├── pipeline.py         # extract→secret scan→classify→dedupe→policy→persist
│   │   │   ├── retrieval.py        # гибридный поиск
│   │   │   ├── vectorstore.py      # VectorStore: SqliteVecStore, NumpyVectorStore
│   │   │   └── embeddings.py
│   │   ├── tasks/
│   │   │   ├── models.py, repository.py, service.py, state.py (переходы Blueprint) — P1
│   │   │   ├── execution.py (Execution Core: steps, checkpoints, idempotency, recovery) — P4
│   │   │   └── planner.py, dependencies.py, focus.py — P9
│   │   ├── automations/
│   │   │   ├── scheduler.py, service.py, monitors.py
│   │   ├── files/
│   │   │   ├── extract.py, indexer.py, watcher.py, chunking.py
│   │   ├── research/
│   │   │   ├── search_providers.py, fetch.py, extract.py, report.py
│   │   ├── voice/
│   │   │   ├── stt.py, tts.py, wakeword.py, vad.py, formatter.py
│   │   ├── learning/
│   │   │   ├── feedback.py, analyzer.py, proposals.py, skills.py (схема+валидация), sandbox.py
│   │   ├── business/
│   │   │   ├── datasets.py, kpi_dsl.py, kpi.py, analysis.py, reports.py
│   │   ├── ops/
│   │   │   ├── logging.py, health.py, backup.py, metrics.py
│   │   └── db/
│   │       ├── engine.py           # PRAGMA, загрузка sqlite-vec
│   │       └── base.py             # SQLAlchemy Base, ULID
│   └── tests/
│       ├── unit/, integration/, security/, windows/ (маркер @pytest.mark.windows)
│       └── conftest.py             # временная БД, FakeLLMProvider
│
├── frontend/
│   ├── package.json, vite.config.ts, tsconfig.json, tailwind.config.ts
│   ├── index.html
│   └── src/
│       ├── main.tsx, App.tsx, routes.tsx
│       ├── styles/tokens.css       # палитра из PRD (navy/charcoal, blue, champagne-gold)
│       ├── api/                    # client.ts (fetch + token), ws.ts, типы (генерация из OpenAPI)
│       ├── platform/               # desktop.ts (Tauri) | browser.ts (no-op)
│       ├── stores/                 # zustand: session, workspace, assistantStatus
│       ├── components/             # ui/ (shadcn), layout/, chat/, tasks/, approvals/, memory/ ...
│       ├── features/
│       │                           # 10 разделов Blueprint: dashboard, chat, tasks, projects, research,
│       │                           # memory, files, agents, activity, settings
│       ├── i18n/                   # ru.json, en.json, uz.json
│       └── test/
│
├── desktop/                        # Phase 0: minimal Tauri shell; Phase 1b: sidecar, tray, hotkeys
│   └── src-tauri/
│       ├── Cargo.toml, tauri.conf.json, capabilities/
│       └── src/main.rs             # sidecar, tray, hotkeys, kill switch, notifications
│
└── scripts/
    ├── dev.sh / dev.ps1            # запуск backend + frontend
    ├── build_backend.ps1           # PyInstaller onedir
    ├── build_desktop.ps1           # tauri build с sidecar
    └── backup_now.ps1
```

## Данные пользователя (вне репозитория)
```
%LOCALAPPDATA%\Jarvis\
├── config\config.toml, security_policy.yaml
├── data\jarvis.db (+ -wal, -shm)
├── data\artifacts\       # файлы, созданные JARVIS (если не указана папка пользователя)
├── data\uploads\         # временные загрузки (24 ч)
├── data\versions\        # копии перед перезаписью (30 дней)
├── recovery\             # «удалённые» файлы (вместо удаления), очистка только вручную
├── data\browser-profile\ # отдельный профиль Browser Agent (Phase 7)
├── data\sandbox\         # прогоны навыков
├── data\screens\         # скриншоты (24 ч)
├── logs\                 # jarvis.log (JSON, ротация 10×10 MB)
└── backups\
```

## Соглашения по коду
- Python: ruff (lint+format), mypy strict для `security/`, `tools/`, `tasks/`; типизация везде.
- TS: strict, eslint, prettier.
- Коммиты: Conventional Commits. Ветка на фазу: `phase-N-…`.
- Каждый модуль с побочными эффектами — с тестами в той же PR.
