# JARVIS 2.0 — MVP SCOPE (v1.1)

**MVP = Phase 0 + 1 (+1b) + 2 (+2b) + 3.** Оценка: 7–10 недель.
Цель: JARVIS, которым владелец пользуется каждый день как умным собеседником с памятью и списком задач. Безопасно, без фейков, на Zenbook.

## Входит в MVP

| Область | Функция |
|---------|---------|
| Фундамент | Репозиторий, CI, сканер секретов, тесты, логи с redaction |
| Платформа | Backend + web UI; на Windows — Tauri-оболочка, tray, автозапуск по согласию |
| Безопасность | session token, PIN, автоблокировка, Origin/Host/CORS, audit с хеш-цепочкой, Emergency Stop (UI, API, горячая клавиша) |
| Workspaces | Personal + компании (DREAMS DESTINATIONS LLC, GO FOR VISA — создаёт владелец), проекты, изоляция, флаг PII |
| Задачи | Ручной список: статусы Blueprint, приоритеты, дедлайны, проекты; Dashboard «сегодня/просрочено» |
| Чат | Стриминг, ru/uz/en, markdown, отмена, история, 👍/👎, вложения (чтение), выбор модели |
| Провайдеры | OpenAI (Phase 2), Anthropic и Google (2b), OpenAI-compatible; роли Blueprint; fallback never/ask/auto; тест соединения; расход и бюджет |
| Агенты | Personal Assistant (полностью); Learning & Memory — в части памяти |
| Память | Short-term + long-term, типы и категории, pipeline, retrieval, запомни/забудь/что помнишь, экран Memory, лимиты роста |
| Ops | Health, ежедневный зашифрованный бэкап, verify, restore, safe mode |

## Экраны MVP
Dashboard · AI Chat · Tasks · Projects · Memory · Activity · Settings. Research, Files, Agents **не показываются** до своих фаз.

## Не входит в MVP
Windows-действия и Execution Core (4), File Agent и индексирование (5), голос (6), research и браузер (7), BI-дашборды (8), автоматическое исполнение и декомпозиция задач (9), автоматизации (10), learning loop (11), wake word (12+).

## Definition of Done для MVP (Blueprint §18)
1. Acceptance criteria Phases 0–3 подтверждены. Ревью Claude по каждой фазе — PASS или PASS WITH ISSUES без критических замечаний.
2. Работает на Zenbook (Phase 1b). Ограничения среды раскрыты.
3. Владелец пользуется ≥ 5 дней: нет утечек ключей, нет смешивания workspace.
4. Бэкап создаётся автоматически, восстановление проверено.
5. Нет кнопок без функционала и демо-данных.
6. Документация обновлена.
