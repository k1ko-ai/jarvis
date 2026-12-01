# JARVIS 2.0 — DEPLOYMENT GUIDE (WINDOWS)

Документ для разработчика: как собрать и выпустить JARVIS для ASUS Zenbook (Windows 11 x64). Пользовательская установка — INSTALLATION_GUIDE.md.

## 1. Почему сборка не на Replit
Replit — Linux-среда в облаке. Там разрабатываются и тестируются backend и frontend (в режиме local web). Windows-инструменты, Tauri-сборка, PyInstaller для Windows и проверка на реальном ноутбуке выполняются **на Windows** (сам Zenbook или GitHub Actions `windows-latest`).

Поток: Replit (разработка) → GitHub (репозиторий) → Windows (сборка, тесты `-m windows`, установщик).

## 2. Инструменты сборочной машины
| Инструмент | Назначение |
|-----------|-----------|
| Git | клонирование |
| Python 3.12 x64 (python.org) | backend; официальная сборка поддерживает загрузку SQLite-расширений |
| uv | зависимости Python |
| Node.js LTS + pnpm/npm | frontend |
| Rust (rustup, MSVC toolchain) | Tauri |
| Visual Studio Build Tools (C++ workload) | компиляция Rust/нативных пакетов |
| WebView2 Runtime | уже есть в Windows 11 |

## 3. Сборка backend (sidecar)
```powershell
cd backend
uv sync --group windows --group voice
uv run pytest -m "not live"
uv run pyinstaller --noconfirm --onedir --name jarvis-core `
  --collect-all sqlite_vec --collect-all openwakeword `
  --add-data "app/core/prompts;app/core/prompts" `
  --add-data "migrations;migrations" `
  app/main.py
```
Результат: `backend/dist/jarvis-core/`. Режим `onedir` (а не `onefile`) — быстрее старт и меньше ложных срабатываний антивируса.

Проверка: `dist\jarvis-core\jarvis-core.exe --check` → печатает версии, путь данных, результат загрузки sqlite-vec, миграции.

## 4. Сборка frontend
```powershell
cd frontend
npm ci
npm run build      # → frontend/dist
npm run test
```

## 5. Tauri
`desktop/src-tauri/tauri.conf.json` (ключевое):
- `bundle.externalBin` / resources: каталог `jarvis-core` как sidecar-ресурс.
- `app.security.csp`: `default-src 'self'; connect-src 'self' http://127.0.0.1:* ws://127.0.0.1:*; img-src 'self' data: blob:; media-src 'self' blob:`.
- Плагины: `shell` (только sidecar, без произвольных команд), `global-shortcut`, `notification`, `autostart`, `single-instance`, `updater`.
- Capabilities: минимальные; WebView не имеет доступа к fs/shell напрямую.

`main.rs` (ответственность):
1. single-instance;
2. запуск sidecar `jarvis-core.exe --port 0 --launch-code <random>`;
3. чтение первой строки stdout `{"port":…, "ready":true}`;
4. передача порта и launch-кода во WebView (IPC) → frontend вызывает `/auth/bootstrap`;
5. tray: Открыть · Пауза автоматизаций · STOP (kill switch) · Выход;
6. hotkeys: `Ctrl+Space`, `Ctrl+Shift+Space`, `Ctrl+Alt+Pause`;
7. при выходе — graceful shutdown core (`POST /system/shutdown`, ожидание 5 с, затем завершение процесса).

```powershell
cd desktop
npm run tauri build   # → MSI / NSIS установщик
```

## 6. Подпись и SmartScreen
- Для личного использования допускается неподписанная сборка (SmartScreen покажет предупреждение один раз).
- Для стабильности рекомендуется сертификат подписи кода (OV/EV) или Azure Trusted Signing; подписываются `jarvis-core.exe`, Tauri exe и установщик.
- Обновления (Tauri updater) подписываются ключом updater обязательно.

## 7. Параметры запуска core
| Флаг | Назначение |
|------|-----------|
| `--port 0` | случайный свободный порт |
| `--launch-code` | одноразовый код для bootstrap |
| `--data-dir` | по умолчанию `%LOCALAPPDATA%\Jarvis` |
| `--check` | самодиагностика и выход |
| `--safe-mode` | запуск с kill switch ON, без scheduler и wake word (восстановление) |

## 8. Выпуск версии (чек-лист)
1. Все тесты (Linux CI + Windows) зелёные.
2. Миграции проверены на копии рабочей БД.
3. Автоматический бэкап перед миграцией при первом запуске новой версии.
4. CHANGELOG.
5. Тег `vX.Y.Z`, сборка установщика, подпись.
6. Установка поверх старой версии на Zenbook → данные на месте, `audit/verify` ok.

## 9. Производительность Zenbook
- Режим питания Windows «Сбалансированный»: фоновые задачи с пониженным приоритетом процесса (`psutil.Process().nice(BELOW_NORMAL_PRIORITY_CLASS)` для индексатора).
- Локальные модели (Ollama) — не устанавливаются по умолчанию.
