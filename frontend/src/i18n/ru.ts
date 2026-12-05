import type { Dict } from "./en";

const ru: Dict = {
  app: { name: "JARVIS", loading: "Загрузка…", retry: "Повторить", cancel: "Отмена", save: "Сохранить", saved: "Сохранено", delete: "Удалить", edit: "Изменить", create: "Создать", close: "Закрыть", confirm: "Подтвердить", all: "Все", none: "—", loadMore: "Показать ещё", error: "Что-то пошло не так", backendDown: "Backend недоступен" },
  nav: { dashboard: "Главная", tasks: "Задачи", projects: "Проекты", activity: "Журнал", settings: "Настройки", menu: "Меню" },
  status: { ok: "В сети", degraded: "Есть проблемы", offline: "Нет связи", stopped: "Остановлен" },
  stop: { button: "Экстренная остановка", active: "Экстренная остановка включена", resume: "Возобновить", resumeTitle: "Возобновить JARVIS", resumeHint: "Введите PIN, чтобы выключить экстренную остановку.", done: "Экстренная остановка включена", resumed: "JARVIS возобновлён" },
  auth: {
    welcomeTitle: "Подключите это устройство",
    welcomeText: "Откройте одноразовую ссылку запуска из консоли backend JARVIS. Ссылка работает один раз и действует 5 минут.",
    revoked: "Устройство отозвано или ссылка устарела. Откройте новую ссылку запуска из консоли backend.",
    pinSetupTitle: "Задайте PIN",
    pinSetupText: "PIN разблокирует JARVIS, возобновляет работу после экстренной остановки и защищает настройки безопасности. 4–12 цифр.",
    pinLoginTitle: "Введите PIN",
    lockedTitle: "JARVIS заблокирован",
    pin: "PIN", pinRepeat: "Повторите PIN", pinMismatch: "PIN не совпадают", pinFormat: "PIN — от 4 до 12 цифр",
    unlock: "Разблокировать", signIn: "Войти", setPin: "Задать PIN", lockNow: "Заблокировать", connecting: "Подключаем устройство…",
  },
  ws: { label: "Пространство", color: "Цвет", new: "Новое пространство", name: "Название", kind: "Тип", pii: "Содержит персональные данные клиентов (защиты CG-1)", archive: "В архив", unarchive: "Восстановить", archived: "В архиве", kinds: { personal: "Личное", company: "Компания", brand: "Бренд", project_group: "Группа проектов" } },
  dash: { morning: "Доброе утро", afternoon: "Добрый день", evening: "Добрый вечер", night: "Доброй ночи", system: "Система", version: "Версия", uptime: "Время работы", activeProjects: "Активные проекты", today: "Приоритеты на сегодня", overdue: "Просрочено", upcoming: "Ближайшие сроки (7 дней)", recent: "Последние события", seeAll: "Все", empty: "Пока пусто" },
  tasks: {
    title: "Задачи", new: "Новая задача", edit: "Изменить задачу", taskTitle: "Название", description: "Описание", priority: "Приоритет", deadline: "Срок", project: "Проект", noProject: "Без проекта", followUp: "Напоминание", status: "Статус", reason: "Причина", move: "Перевести в…", deleteConfirm: "Удалить задачу?", empty: "Задач пока нет", created: "Задача создана", updated: "Задача обновлена", deleted: "Задача удалена",
    views: { all: "Все", today: "Сегодня", overdue: "Просрочено", waiting: "Ожидают", blocked: "Заблокированы", upcoming: "Скоро" },
    statuses: { inbox: "Входящие", planned: "Запланирована", in_progress: "В работе", waiting: "Ожидает", needs_approval: "Нужно подтверждение", blocked: "Заблокирована", completed: "Выполнена", failed: "Ошибка", cancelled: "Отменена" },
    priorities: { low: "Низкий", normal: "Обычный", high: "Высокий", urgent: "Срочно" },
  },
  projects: { title: "Проекты", new: "Новый проект", edit: "Изменить проект", name: "Название", description: "Описание", status: "Статус", openTasks: "открытых задач", tasks: "Задачи", deleteConfirm: "Удалить проект?", empty: "Проектов пока нет", statuses: { active: "Активен", paused: "На паузе", done: "Завершён", archived: "В архиве" } },
  audit: { auth_bootstrap: "Устройство подключено", auth_session: "Вход", auth_unlock: "Разблокировка", auth_pin_set: "PIN задан", auth_pin_change: "PIN изменён", device_rename: "Устройство переименовано", device_revoke: "Устройство отозвано", settings_update: "Настройки изменены", kill_switch_on: "Экстренная остановка включена", kill_switch_off: "Экстренная остановка выключена", workspace_create: "Пространство создано", workspace_update: "Пространство изменено", workspace_archive: "Пространство в архиве", workspace_unarchive: "Пространство восстановлено", task_status: "Статус задачи изменён", task_delete: "Задача удалена", secret_set: "Секрет сохранён", secret_delete: "Секрет удалён", denied: "отказано" },
  activity: { title: "Журнал", empty: "Событий пока нет" },
  settings: {
    title: "Настройки", general: "Общие", displayName: "Ваше имя", language: "Язык", timezone: "Часовой пояс", autoLock: "Автоблокировка (минут)",
    pin: "PIN", currentPin: "Текущий PIN", newPin: "Новый PIN", changePin: "Сменить PIN", pinChanged: "PIN изменён",
    security: "Безопасность", verify: "Проверить журнал аудита", verifyOk: "Журнал цел: проверено записей — {{count}}", verifyBroken: "Журнал нарушен на записи №{{id}}",
    devices: "Устройства", thisDevice: "это устройство", rename: "Переименовать", revoke: "Отозвать", revokeConfirm: "Отозвать устройство? Оно сразу потеряет доступ.", revokeSelf: "Это устройство, которым вы пользуетесь сейчас. Вы выйдете из системы.", revoked: "Отозвано", lastSeen: "Последний вход", addDeviceLater: "Добавление телефона появится в Phase 3M.",
    workspaces: "Пространства",
  },
  errors: { unauthorized: "Сессия завершена, войдите снова", locked: "Заблокировано", forbidden: "Запрещено", not_found: "Не найдено", validation_error: "Проверьте введённые значения", conflict: "Конфликт", invalid_transition: "Такая смена статуса недопустима", invalid_pin: "Неверный PIN", pin_required: "Нужен PIN", rate_limited: "Слишком много попыток, подождите минуту", kill_switch_active: "Включена экстренная остановка", workspace_required: "Выберите пространство", invalid_launch_code: "Ссылка запуска недействительна, использована или устарела", internal_error: "Внутренняя ошибка", network: "Ошибка сети: backend недоступен" },
};
export default ru;
