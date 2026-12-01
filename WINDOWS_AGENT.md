# JARVIS 2.0 — WINDOWS AGENT

## 1. Архитектура

```
Executor ──► ToolGateway.call(tool, args, ctx)
                │ 1. валидация args (Pydantic)
                │ 2. нормализация ресурсов (пути, URL, app id)
                │ 3. PermissionManager.decide()  → ALLOW / ASK / DENY
                │ 4. ASK → ApprovalQueue (ждём решения)
                │ 5. audit(begin)
                │ 6. tool.run(args, ctx)  ── PlatformAdapter (WindowsAdapter | NullAdapter)
                │ 7. tool.verify(result)  ── пост-условия
                │ 8. audit(end), events → UI
                ▼
             ToolResult {ok, output, verified, error, undo_info}
```

Execution Core (Phase 4) и Windows Agent работают в процессе core под учётной записью пользователя, **без прав администратора**. Каждый инструмент — класс с метаданными:

```python
class Tool(BaseModel):
    name: str                 # "fs.rename"
    level: Level              # L0, L1, L2, L4 (L3 — режим делегирования)
    description: str          # для LLM (en), кратко
    args_model: type[BaseModel]
    side_effects: bool
    reversible: bool
    idempotent: bool
    platforms: set[str]       # {"windows"} | {"any"}
    async def run(self, args, ctx) -> ToolOutput: ...
    async def verify(self, args, output, ctx) -> Verification: ...
    async def simulate(self, args, ctx) -> ToolOutput: ...   # для sandbox/dry-run
    async def undo(self, undo_info, ctx) -> None: ...        # если reversible
```

## 2. Каталог инструментов (уровни по MASTER_BLUEPRINT §8)

L3 (Delegated autonomy) — не уровень инструмента, а режим запуска одобренного workflow без присмотра (см. SECURITY_ARCHITECTURE §4.1).

### Файлы (`fs.*`)
| Tool | Level | Описание | Verify | Undo |
|------|-------|----------|--------|------|
| `fs.list` | L0 | Список файлов папки (фильтр по маске, дате, размеру) | — | — |
| `fs.search` | L0 | Поиск по имени (Windows Search через `SystemIndex` OLE DB, fallback — обход) и по смыслу (индекс `file_chunks`) | — | — |
| `fs.read` | L0 | Чтение текста/метаданных (лимит 5 MB) | — | — |
| `fs.find_duplicates` | L0 | Поиск дубликатов (размер → sha256) | — | — |
| `fs.write_new` | L1 | Создание нового файла; если существует — `name (2).ext` | файл существует, размер > 0, хеш | переместить созданный в recovery |
| `fs.mkdir` | L2 | Создание папки | существует | удалить, если пуста |
| `fs.overwrite` | L2 | Перезапись; перед этим копия в `data/versions/` | хеш изменился | восстановить копию |
| `fs.rename` / `fs.move` | L2 | Переименование/перемещение в разрешённых корнях | старый путь отсутствует, новый есть | обратное перемещение |
| `fs.organize` | L2 | Пакетная организация по правилу; **всегда план-превью**, при > 20 объектах — подтверждение | все перемещения проверены | журнал перемещений → обратный проход |
| `fs.remove` | L2 / **L4** | Перемещение в папку восстановления `%LOCALAPPDATA%\Jarvis\recovery\<дата>\` с сохранением исходного пути в журнале. L4 — для «важных» данных: вне папки результатов JARVIS, пакетно > 5 файлов, или файлы в workspace с `contains_client_pii` | путь отсутствует, копия в recovery с тем же хешем | «Восстановить» в UI Files → Recovery |

Окончательное удаление (очистка recovery) — только вручную владельцем в UI. Хранение в recovery по умолчанию 30 дней, затем владелец получает предложение очистить (не автоматически).

### Документы (`doc.*`)
| Tool | Level | Описание |
|------|-------|----------|
| `doc.extract` | L0 | Текст/таблицы/метаданные из PDF, DOCX, XLSX, PPTX, CSV, изображений (vision — с учётом правил PII) |
| `doc.compare` | L0 | Сравнение двух документов (текстовый diff + смысловые различия) |
| `doc.create_docx` | L1 | Создание Word из структуры (заголовки, абзацы, таблицы, стили шаблона) |
| `doc.create_xlsx` | L1 | Таблица: листы, формулы, форматирование, графики |
| `doc.create_pptx` | L1 | Презентация из outline + шаблон |
| `doc.to_pdf` | L1 | Конвертация DOCX/XLSX/PPTX → PDF через COM Office (если установлен) |
| `doc.pdf_merge/split` | L1 | Работа с PDF (pypdf), всегда в новый файл |
| `doc.edit_xlsx` / `doc.edit_docx` | L2 | Изменение существующего файла (с версией-копией) |

### Приложения и система
| Tool | Level | Описание |
|------|-------|----------|
| `app.list_windows` | L0 | Список окон (заголовок, процесс), активное окно |
| `system.info` | L0 | Батарея, RAM, CPU, диск, сеть |
| `screen.capture` | L0* | Скриншот (mss) — только при `screenshots != off`; индикатор в UI; хранится 24 ч |
| `ui.inspect` | L0* | Дерево UI Automation окна (pywinauto) |
| `app.open` | L2 | Запуск приложения из `allowed_apps` (по id, не по произвольному пути) |
| `app.open_file` | L2 | Открыть файл в ассоциированном приложении (`os.startfile`) |
| `app.focus` | L2 | Перевести окно на передний план |
| `browser.open_url` | L2 | Открыть URL в браузере по умолчанию (только http/https) |
| `cmd.run_allowed` | L2 | Команда из `allowed_commands`, без shell, таймаут 60 с |
| `ps.run_script` | L2 | Запуск PowerShell-скрипта **из allowlist** (`config/ps_scripts/*.ps1`, подписанные хешем в policy) с типизированными параметрами; `-NoProfile -NonInteractive -ExecutionPolicy Restricted` для всего остального; произвольные строки запрещены |
| `ui.click` / `ui.type` / `ui.hotkey` | L2 | Действие по элементу UIA (по имени/automation id), координатный клик — только fallback; верификация после каждого действия |
| `notify.toast` | L0 | Уведомление владельцу |

*Чтение экрана требует отдельного согласия (Settings → Privacy) — это не уровень, а переключатель.

### Browser Agent (Phase 7)
Playwright в **отдельном профиле Chromium** (`data/browser-profile/`), не в основном браузере владельца. `browser.navigate`, `browser.read`, `browser.click`, `browser.fill` — L2; `browser.submit` для форм с внешними последствиями — L4. Входы в сервисы владелец выполняет сам в этом профиле.

### Внешние (L4, Phase 10)
`email.send`, `message.send`, `web.publish`, `calendar.write_shared` — только через интеграции, всегда approval, всегда превью полного содержимого. Черновики тех же сообщений — L1.

## 3. Контролируемая автоматизация мыши/клавиатуры
1. Предпочтение UI Automation (семантические элементы) над координатами.
2. Перед серией UI-действий — overlay-индикатор «JARVIS управляет вводом. Esc — стоп» (окно Tauri always-on-top).
3. `Esc` дважды или движение мыши в угол экрана (pyautogui failsafe) — немедленный стоп = kill switch для UI-действий.
4. Ограничение скорости: ≥ 50 мс между действиями; ≤ 200 действий на задачу без повторного подтверждения.
5. Верификация после каждого действия: изменилось ли ожидаемое (UIA-свойство, заголовок окна, скриншот-сравнение). **Никогда не считать клик успешным без проверки.**
5a. Перед каждым действием — проверка предусловий (нужное окно активно, элемент существует, заголовок совпадает). Если интерфейс отличается от ожидаемого (неожиданный диалог, другое окно, элемент не найден) — **немедленная остановка**, шаг → `failed: unexpected_ui_state`, скриншот (если разрешено) и отчёт владельцу. Никаких «попробую кликнуть по координатам наугад».
6. Нельзя вводить текст в поля паролей (UIA `IsPassword=true` → DENY).

## 4. Разрешённые области
- Пути: `allowed_roots.read/write` из `security_policy.yaml`. Проверка: `Path.resolve()` → проверка вхождения → проверка, что ни один компонент не является reparse point, ведущим наружу.
- Приложения: только по id из `allowed_apps`. Новое приложение пользователь добавляет в UI (кнопка «Разрешить приложение» в карточке ASK).
- Команды: только `allowed_commands`.

## 5. Скриншоты
- Режимы: off (по умолчанию) / ask / allowed.
- В режиме allowed — только по запросу задачи, не фоновая запись.
- Перед отправкой в vision-модель — маскирование областей окон из списка `sensitive_apps` (менеджеры паролей, банк-клиенты) по координатам их окон.
- Хранение 24 ч в `data/screens/`, затем удаление.

## 6. File Intelligence (Phase 5)
1. Пользователь выбирает папки для индексирования (Files → «Индексировать»).
2. Индексатор (фоновой, низкий приоритет, пауза при работе от батареи < 30%):
   - извлечение текста → разбиение на чанки ~800 токенов с перекрытием 100;
   - `file_chunks` + векторы + FTS;
   - отслеживание изменений: `mtime + size + sha256` (хеш — лениво).
3. Наблюдение за изменениями — `watchdog` (ReadDirectoryChangesW) для проиндексированных папок.
4. Вопросы по документам — RAG с цитированием «файл, страница/лист».
5. Извлечение структур: таблицы из PDF (pdfplumber), реквизиты договоров (LLM structured output) → в Excel.

## 7. Офис без Office
Если Microsoft Office не установлен: создание файлов работает (python-docx/openpyxl/python-pptx); конвертация в PDF — через LibreOffice (если установлен) или недоступна с честным сообщением.

## 8. NullAdapter (Replit/Linux)
Все Windows-специфичные инструменты возвращают `ToolError(code="not_supported_on_platform")`. Файловые инструменты работают на Linux в sandbox-папке — это позволяет тестировать логику на Replit. Реальная проверка Windows-инструментов — на Zenbook (см. TESTING_STRATEGY.md §5).
