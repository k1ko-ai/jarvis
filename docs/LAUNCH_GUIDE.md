# JARVIS 2.0 — LAUNCH GUIDE (для владельца)

Пошаговый запуск разработки. Текущее состояние на 2026-12-02: **Phase 0 в процессе**. Минимальная основа добавлена в локальную копию, но backend/frontend/Tauri tests не запускались из-за недоступных toolchain. См. `phase-reports/phase-0.md`.

## Этап A. Подготовка (один раз, ~30 минут)
1. Текущая локальная копия содержит `docs/`, `config/`, `backend/`, `frontend/`, `desktop/`, `scripts/`, корневой `README.md`, `.gitignore` и `.env.example`. Не создавайте дубликат репозитория; сначала проверьте Git status после установки Git CLI.
2. Создайте **приватный** репозиторий `jarvis` на GitHub и загрузите туда содержимое папки — REPLIT_SETUP.md §2.
3. Импортируйте репозиторий в Replit через replit.com/import → GitHub — REPLIT_SETUP.md §3. Не давайте Agent задач до шага A5.
4. Для Phase 0 API-ключи не нужны. Не добавляйте секреты в Replit, `.env.example` или конфигурационные шаблоны.
5. Вставьте в Replit Agent текст из `docs/REPLIT_MASTER_PROMPT.md` (после линии `---`).

## Этап B. План Phase 0
6. Agent присылает план Phase 0, не больше 25 строк. Кода пока нет.
7. Перешлите план мне (Claude) с сообщением: «Ревью плана Phase 0». Я сверю его с PHASE_0_SPEC и отвечу: можно утверждать или что исправить.
8. Если всё в порядке, напишите Agent ровно:
   ```
   Plan approved
   ```
   Если нужны правки:
   ```
   Plan changes required: <список>. Post the revised plan and wait.
   ```

## Этап C. Реализация Phase 0
9. Agent реализует Phase 0, запускает проверки и присылает отчёт из 10 пунктов с критериями P0-1…P0-10.
10. Сохраните результат в GitHub: панель Git в Replit → commit → push, ветка `phase-0-foundation`.
11. Сами проверьте R0-1:
    - откройте приложение в Replit → индикатор health «ok»;
    - остановите backend → индикатор «unavailable».
12. Пришлите мне:
    - отчёт Agent (текст);
    - ссылку на репозиторий GitHub, чтобы я прочитал код;
    - результат вашей проверки R0-1.

    Я проведу ревью по REVIEW_PROTOCOL.md и дам вердикт: ✅ PASS / 🟡 PASS WITH ISSUES / 🔴 BLOCKED.
13. 🔴 BLOCKED → передайте Agent мой список критических проблем:
    ```
    Review BLOCKED. Fix only these issues, re-run all checks, post an updated Phase 0 report, then STOP:
    <список>
    ```
14. ✅ PASS → слейте `phase-0-foundation` в `main` на GitHub.
15. Необязательно сейчас, но обязательно до Phase 1b — тест W0-1 на Zenbook:
    - установите Python 3.12, Node.js LTS и Git;
    - склонируйте репозиторий;
    - запустите `scripts\setup.ps1`, затем `scripts\test.ps1`;
    - пришлите мне результат.

## Этап D. Следующие фазы (по одной)
16. Перед каждой фазой я проверяю её спецификацию. Phases 1–3 уже описаны в MVP_PHASE_SPECS.md, для Phases 4+ подготовлю спецификацию перед стартом. Затем отправьте Agent:
    ```
    Start Phase N.
    Work order: docs/MVP_PHASE_SPECS.md, section "PHASE N" (and docs/DEVELOPMENT_ROADMAP.md).
    Rules: REPLIT_MASTER_PROMPT.md still applies. Only Phase N is authorized.
    Work on branch phase-N-<name>. Post the plan (≤ 25 lines) and wait for "Plan approved".
    ```
17. Перед Phase 2 (2b объединена с 2, D-07) заведите ключи разработки с маленьким лимитом расходов в кабинете провайдера. На Windows ключ вводится в Settings → AI Providers (или `scripts\set-secret.ps1`) и хранится в Windows Credential Manager. На Replit/Linux без keyring — переменные окружения `JARVIS_SECRET_PROVIDER_OPENAI_API_KEY`, `JARVIS_SECRET_PROVIDER_ANTHROPIC_API_KEY`, `JARVIS_SECRET_PROVIDER_GOOGLE_API_KEY` (имя секрета `provider.<id>.api_key`, D-10).
18. После Phase 3 MVP готов. Соберите и установите его на Zenbook (Phase 1b, DEPLOYMENT_GUIDE_WINDOWS.md) и неделю пользуйтесь им каждый день до старта Phase 4.

## Правила, которые не меняются
- Одна фаза за раз. Agent не начинает следующую без вашего `Start Phase N`.
- Без доказательств — не «готово». Статусы только PASS, FAIL или NOT VERIFIED.
- Windows-функции считаются проверенными только после ваших тестов на Zenbook.
- **CG-1 открыт:** никаких реальных данных клиентов (паспорта, биометрия, чувствительные данные) — ни в Replit, ни на Zenbook — пока вы не закроете gate после юридической проверки. Закрытие: запись в `docs/CHANGELOG_DECISIONS.md` со ссылкой на заключение и утверждённой политикой провайдеров.
- Ключи никогда не вставляются в чат — ни Agent, ни мне.
- D-01: один общий Execution Core (Phase 4) для всех агентов.
- D-02: L4 всегда ждёт вашего явного подтверждения, в том числе в режиме L3.

## Контрольный список перед стартом
- [ ] Репозиторий `jarvis` приватный, в нём `docs/` (30 документов), `config/`, `.gitignore`, `.env.example`, `README.md`
- [ ] Репозиторий импортирован в Replit, Agent ничего не строил самостоятельно
- [ ] В Secrets только `JARVIS_ENV=dev`
- [ ] Master Prompt вставлен целиком
- [ ] Agent прислал план и ждёт `Plan approved`
