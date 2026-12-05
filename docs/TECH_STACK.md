# JARVIS 2.0 — TECH STACK

Принцип: каждая технология должна решать конкретную проблему на ноутбуке одного пользователя. Базовые версии Phase 0 фиксируются в `backend/pyproject.toml` и `frontend/package.json`; остальные зависимости добавляются в фазе, где они нужны.

## 1. Desktop shell: сравнение

| Критерий | Tauri 2 | Electron | Локальный web + браузер |
|----------|---------|----------|-------------------------|
| RAM в простое | низкая (системный WebView2) | высокая (свой Chromium + Node) | низкая, но вкладка браузера |
| Размер установщика | ~10–20 MB + Python sidecar | ~100+ MB + Python | только Python |
| Tray, hotkeys, автозапуск | есть (плагины) | есть | нет |
| Запуск Python sidecar | встроенный механизм sidecar | child_process | вручную |
| Сложность | средняя (Rust toolchain для сборки) | низкая | минимальная |
| Сборка на Replit (Linux) | Windows-сборка невозможна | аналогично | да |

**Решение:** Phase 0 сразу содержит минимальную **Tauri 2** оболочку над React/Vite UI. Backend работает отдельным локальным процессом в разработке; упаковка backend как sidecar, tray, hotkeys и автозапуск остаются в Phase 1b. UI не содержит бизнес-логики и может также запускаться через Vite в браузере.

Почему не Electron: на Zenbook с 16 GB RAM экономия ~150–250 MB существенна для приложения, работающего весь день. Rust нужен только для тонкой оболочки (≈200 строк), бизнес-логики на Rust нет.

## 2. Backend

| Компонент | Выбор | Альтернатива | Обоснование |
|-----------|-------|--------------|-------------|
| Язык | Python 3.12 | — | AI SDK, документы, pywinauto |
| Web framework | FastAPI + Uvicorn | Litestar | Стандарт, OpenAPI из коробки, WebSocket |
| Валидация | Pydantic v2 | — | Схемы инструментов → JSON Schema для LLM |
| ORM/миграции | SQLAlchemy 2 (async) + Alembic (после Phase 0) | SQLModel | Зрелые миграции |
| SQLite драйвер | Python `sqlite3` в Phase 0; aiosqlite позднее при необходимости | — | Минимальный bootstrap без ORM и миграций |
| Менеджер пакетов | uv | pip/poetry | Быстро, lock-файл |
| HTTP клиент | httpx | aiohttp | sync+async, таймауты |
| Логи | structlog → JSON, ротация | loguru | Структурированные логи + фильтр секретов |
| Конфиг | pydantic-settings + `config.toml` | — | Типизированный конфиг |
| Секреты | keyring (Windows Credential Manager) | .env | .env только для dev |
| Хеш пароля | argon2-cffi | bcrypt | Современный стандарт |
| Cron | croniter | APScheduler | Свой цикл проще восстанавливать |
| Тесты | pytest, pytest-asyncio, respx | — | respx мокает httpx |
| Упаковка | PyInstaller (onedir) | Nuitka | Проще; Nuitka — если понадобится скорость старта |

## 3. Frontend

| Компонент | Выбор | Обоснование |
|-----------|-------|-------------|
| Язык | TypeScript (strict) | |
| Framework | React 19+ | Поддерживаемая актуальная ветка; минимальный UI без продуктовых компонентов |
| Сборка | Vite | |
| Стили | Tailwind CSS + CSS variables (токены из PRD) | |
| Компоненты | shadcn/ui (Radix) | Доступность, без тяжёлой библиотеки |
| Состояние сервера | TanStack Query | Кэш, инвалидация |
| Локальное состояние | Zustand | Минимально |
| Роутинг | React Router | |
| Markdown | react-markdown + rehype-sanitize | Безопасный рендер |
| Графики | Recharts | Business dashboard |
| i18n | i18next | ru/en/uz |
| Тесты | Vitest + Testing Library, Playwright (e2e) | |

## 4. Данные

| Назначение | Выбор |
|-----------|-------|
| Основная БД | SQLite 3, режим WAL, `foreign_keys=ON`, `busy_timeout=5000` |
| Полнотекстовый поиск | FTS5 (встроен в SQLite) |
| Векторы | `sqlite-vec` (есть wheel для Windows x64); fallback — `NumpyVectorStore` (полный перебор, достаточно до ~200k векторов) |
| Эмбеддинги | По умолчанию облачная модель через роль `embedding`; локально — `fastembed` с мультиязычной моделью (опционально) |
| Файлы | `%LOCALAPPDATA%\Jarvis\data\` (артефакты, загрузки, sandbox) |

Интерфейс `VectorStore` (`upsert`, `delete`, `search(query_vec, k, filter)`) позволяет заменить реализацию на LanceDB/Qdrant без изменения остального кода. В каждой записи хранится `embedding_model` — при смене модели выполняется фоновая переиндексация.

## 5. Обработка файлов

| Формат | Чтение | Запись |
|--------|--------|--------|
| PDF | pypdf + pdfplumber (таблицы) | через DOCX→PDF (Word COM на Windows) или reportlab |
| DOCX | python-docx | python-docx |
| XLSX/CSV | openpyxl, pandas | openpyxl |
| PPTX | python-pptx | python-pptx |
| Изображения | Pillow; распознавание — vision-модель провайдера | Pillow |
| HTML | trafilatura | — |

PyMuPDF не используется по умолчанию из-за лицензии AGPL (для личного использования допустимо, но не нужно).

## 6. LLM Gateway

Собственный тонкий слой (`backend/app/llm/`), ~600 строк:

```python
class LLMProvider(Protocol):
    name: str
    async def chat(self, req: ChatRequest) -> ChatResponse: ...
    async def stream(self, req: ChatRequest) -> AsyncIterator[ChatChunk]: ...
    async def embed(self, texts: list[str], model: str) -> list[list[float]]: ...
    def capabilities(self, model: str) -> ModelCaps: ...  # tools, vision, json, ctx window
```

Адаптеры: `OpenAIProvider` (официальный SDK `openai`), `AnthropicProvider` (`anthropic`), `GoogleProvider` (`google-genai`), `OpenAICompatibleProvider` (OpenRouter, Ollama, LM Studio и др. через base_url).

Внутренний формат сообщений и tool calls — единый (`ChatRequest`, `ToolCall`, `ToolResult`); конвертация в формат провайдера — в адаптере.

**Роли моделей** (MASTER_BLUEPRINT §6; таблица `model_roles`, редактируется в Settings → AI Providers):

| Роль (UI) | id | Назначение | Fallback по умолчанию |
|-----------|----|-----------|----------------------|
| Main Assistant | `main` | Основной диалог, Personal Assistant | `ask` |
| Complex Reasoning | `reasoning` | Планирование, стратегия, анализ | `ask` |
| Coding | `coding` | Скрипты, формулы, SQL | `ask` |
| Research | `research` | Исследования, сверка источников | `ask` |
| Fast Tasks | `fast` | Классификация, извлечение памяти, заголовки | `auto` |
| Summarization | `summarization` | Сжатие контекста, резюме документов | `auto` |
| Voice | `voice_stt`, `voice_tts` | Распознавание и синтез речи | `ask` |
| (служебная) Embedding | `embedding` | Векторы памяти и документов | `never` (смена модели = переиндексация) |
| (служебная) Vision | `vision` | Изображения, скриншоты | `ask` |

Идентификаторы моделей **не захардкожены** в коде — только в БД. Список моделей подтягивается из API провайдера кнопкой «Обновить». Приложение никогда не предполагает, что модель доступна: при старте и раз в час — лёгкая проверка назначенных моделей, статус виден на Dashboard.

**Политика fallback — без молчаливого переключения** (Blueprint §6):
- `never` — при сбое показывается понятная ошибка и кнопка «Повторить».
- `ask` — ответ не отправляется другому провайдеру без согласия: карточка «Main Assistant недоступен (причина). Ответить через <fallback>?» с кнопками «Да, один раз» / «Да, до конца сессии» / «Нет».
- `auto` — переключение с явной пометкой в ответе и в Activity.
- Жёсткие правила поверх политики: (1) workspace с `contains_client_pii` — fallback только на провайдера из `workspace_providers`, иначе `never` (защитная мера; CG-1 открыт — реальные клиентские PII не отправляются вообще); (2) задачи с флагом `important` — всегда `ask`; (3) переключение, которое увеличивает цену запроса > 3×, — всегда `ask`.
- Повод для fallback: таймаут, ошибка сети, 429, 5xx. Не переключаемся при 400 (ошибка запроса) и при отказе модели по содержанию.

**Phase 2 / 2b:** в Phase 2 обязательны OpenAI-адаптер, абстракция и `OpenAICompatibleProvider`; Anthropic и Google — Phase 2b (небольшая, перед Phase 3).

Учёт: каждая операция пишет `llm_usage` (провайдер, модель, роль, токены вход/выход, стоимость по прайсу из `providers.pricing_json`, задача, workspace).

Почему не LangChain/LlamaIndex/LiteLLM: нужен полный контроль над tool calling, логированием, безопасностью и сохранением состояния. Абстракции этих библиотек часто меняются, усложняют отладку и упаковку PyInstaller.

## 7. Windows-автоматизация

| Задача | Библиотека |
|--------|-----------|
| Запуск приложений/файлов | `os.startfile`, `subprocess` (без `shell=True`) |
| UI Automation | pywinauto (backend `uia`) |
| Клавиатура/мышь (fallback) | pyautogui (с failsafe) |
| Скриншоты | mss |
| PowerShell | только allowlist-скрипты из `config/ps_scripts/` с проверкой sha256 и типизированными параметрами |
| Office через COM | pywin32 (только если Office установлен) |
| «Удаление» | перемещение в recovery-папку JARVIS (shutil + журнал `recovery_items`); Корзина Windows не используется |
| Окна/процессы | psutil, pywin32 |
| Уведомления | Tauri notification plugin (UI) |
| OCR (опционально) | Windows.Media.Ocr через `winsdk`, иначе vision-модель |

Все модули за интерфейсом `PlatformAdapter` с реализациями `WindowsAdapter` и `NullAdapter` (Linux/Replit — возвращает `NotSupportedOnThisPlatform`).

## 8. Голос

| Функция | Основной | Локальная альтернатива |
|---------|----------|------------------------|
| STT | Azure Speech (ru-RU, uz-UZ, en-US) или OpenAI transcription | faster-whisper (CPU, int8, модель small) — ru/en хорошо, uz слабее |
| TTS | Azure Speech neural voices (в т.ч. uz-UZ: Madina, Sardor) | Windows SAPI/OneCore голоса (ru/en, узбекского обычно нет) |
| Wake word (после Phase 6, по Blueprint — «later») | openWakeWord, предобученная модель «hey jarvis» (ONNX, CPU) | Picovoice Porcupine (требует ключ) |
| VAD | Silero VAD (ONNX) | webrtcvad |
| Захват аудио | Frontend: MediaRecorder (push-to-talk); Backend: sounddevice (только wake word) | |

## 9. Web research
- Поиск: `SearchProvider` — Tavily / Brave Search API / SerpAPI (ключ пользователя).
- Загрузка: httpx; страницы с JS и браузерные workflow — Browser Agent на Playwright в отдельном профиле Chromium (Phase 7).
- Извлечение: trafilatura.

## 10. Итоговый стек (одной строкой)
**Tauri 2 + React/TS/Vite/Tailwind ⟷ FastAPI/Python 3.12 + SQLite(WAL)+FTS5+sqlite-vec + собственный LLM Gateway (OpenAI/Anthropic/Google/compatible) + pywinauto + Azure Speech + openWakeWord.**
