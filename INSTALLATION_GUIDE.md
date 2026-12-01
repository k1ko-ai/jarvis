# JARVIS 2.0 — INSTALLATION GUIDE

## A. Установка на ASUS Zenbook (пользователь)

### Требования
- Windows 11 x64, 16 GB RAM (8 GB — минимально, без локальных моделей), 2 GB свободного места.
- Интернет для облачных моделей.
- API-ключ хотя бы одного провайдера (OpenAI, Anthropic или Google). Для голоса на узбекском — ключ и регион Azure Speech.

### Шаги
1. Рекомендуется включить **BitLocker** (Параметры → Конфиденциальность и защита → Шифрование устройства).
2. Запустите `Jarvis_x.y.z_x64-setup.exe` → установка в профиль пользователя (права администратора не нужны).
3. Первый запуск — мастер настройки:
   1. Язык интерфейса (Русский / O‘zbekcha / English).
   2. Имя и PIN (4–8 цифр; используется для разблокировки и подтверждения критических действий).
   3. Провайдер ИИ: вставьте API-ключ → «Проверить» → ключ сохраняется в Диспетчере учётных данных Windows.
   4. Назначение ролей моделей (можно оставить рекомендованные).
   5. Месячный лимит расходов (USD).
   6. Компании и проекты: создайте workspaces (например, DREAMS DESTINATIONS LLC, GO FOR VISA); для бизнесов с данными клиентов включите «Содержит персональные данные клиентов» и выберите разрешённых AI-провайдеров.
   7. Папки, которые JARVIS может читать / в которые может записывать (можно позже).
   8. Голос: push-to-talk (после Phase 6); wake word — в будущих версиях, только по согласию.
   9. Бэкап: папка (по умолчанию `%LOCALAPPDATA%\Jarvis\backups`; можно указать папку OneDrive — бэкап шифруется паролем).
4. JARVIS появится в трее. `Ctrl+Space` — открыть, `Ctrl+Alt+Pause` — Emergency Stop.

### Разрешения Windows
- Микрофон: Параметры → Конфиденциальность → Микрофон → разрешить для настольных приложений (запрос появится при первом push-to-talk).
- Уведомления: разрешить для JARVIS.

### Удаление
Параметры → Приложения → JARVIS → Удалить. Данные (`%LOCALAPPDATA%\Jarvis`) **не удаляются** автоматически — удалите папку вручную, если нужно. Ключи — в Диспетчере учётных данных, записи `Jarvis`.

## B. Запуск для разработки на Replit

1. Создать Repl из GitHub-репозитория (или пустой, если начинаете с REPLIT_MASTER_PROMPT.md).
2. Secrets (вкладка Secrets Replit): `OPENAI_API_KEY` и/или `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`; опционально `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION`, `SEARCH_API_KEY`; `JARVIS_ENV=dev`.
3. Запуск:
   ```bash
   cd backend && uv sync && uv run alembic upgrade head
   cd ../frontend && npm install && npm run build
   cd ../backend && uv run python -m app.main --host 0.0.0.0 --port 8000 --dev
   ```
   В dev-режиме backend раздаёт `frontend/dist` и печатает ссылку со стартовым токеном.
   **Внимание:** на Replit адрес публичный — dev-режим обязательно требует токен; не храните там реальные личные данные.
4. Тесты: `cd backend && uv run pytest` · `cd frontend && npm test`.

## C. Запуск из исходников на Windows (разработчик)
```powershell
git clone <repo> jarvis; cd jarvis
cd backend; uv sync --group windows --group voice; uv run alembic upgrade head
cd ..\frontend; npm ci; npm run build
cd ..\backend; uv run python -m app.main --dev
```
Для desktop-оболочки: `cd desktop; npm run tauri dev`.

## D. Частые проблемы
| Симптом | Решение |
|---------|---------|
| «Vector store: numpy fallback» в Health | sqlite-vec не загрузился; работает медленнее на больших объёмах; переустановите с официальным Python 3.12 |
| Провайдер «unavailable» | Settings → Providers → Проверить; проверьте ключ, лимиты аккаунта, сеть/прокси |
| Нет голоса на узбекском | Назначьте роль TTS = Azure Speech, проверьте ключ/регион |
| Приложение не стартует после обновления | Запуск с `--safe-mode` (ярлык «JARVIS Safe Mode»), затем восстановление из бэкапа |
