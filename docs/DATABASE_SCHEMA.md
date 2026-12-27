# JARVIS 2.0 — DATABASE SCHEMA

SQLite 3, файл `%LOCALAPPDATA%\Jarvis\data\jarvis.db`.
PRAGMA при подключении: `journal_mode=WAL; foreign_keys=ON; busy_timeout=5000; synchronous=NORMAL`.
ID: ULID (TEXT, 26 символов) — сортируемы по времени. Даты: TEXT ISO-8601 UTC. JSON: TEXT с `CHECK(json_valid(x))`.
Миграции: Alembic. Таблицы по фазам отмечены [P1]…[P11] — в миграциях создаются в своей фазе. Phase 0 не создаёт БД и таблиц вообще (БД появляется в Phase 1). Правило: FK может ссылаться только на таблицу, созданную в той же или более ранней фазе.

## 1. Система и безопасность

```sql
-- [P1]
CREATE TABLE app_user (
  id INTEGER PRIMARY KEY CHECK (id = 1),          -- единственный пользователь
  display_name TEXT NOT NULL,
  pin_hash TEXT,                                  -- argon2id, nullable до настройки
  ui_language TEXT NOT NULL DEFAULT 'ru',
  timezone TEXT NOT NULL DEFAULT 'Asia/Tashkent',
  created_at TEXT NOT NULL
);

CREATE TABLE settings (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL CHECK (json_valid(value_json)),
  updated_at TEXT NOT NULL
);
-- Phase 3V (D-24), без миграции: ключи `voice.settings` (регион, языки, голоса, лимит и цены)
-- и `voice.usage` ({month, stt_seconds, tts_chars}, обнуляется в новом месяце). Ключ Azure —
-- только в SecretStore (`voice.azure.api_key`), аудио и распознанный текст в базу не пишутся
-- (текст попадает в `messages` только если владелец сам отправил сообщение).

-- [P1] D-07: per-device auth. Only the SHA-256 of the device token is stored.
CREATE TABLE devices (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  token_hash TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  last_seen_at TEXT,
  revoked_at TEXT
);

CREATE TABLE audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  actor TEXT NOT NULL,                 -- user | jarvis | automation:<id> | system
  action TEXT NOT NULL,                -- tool.call | approval.grant | settings.update | kill_switch | auth.login ...
  target TEXT,
  level INTEGER,
  decision TEXT,                       -- allow | ask | deny | approved | rejected
  data_json TEXT CHECK (data_json IS NULL OR json_valid(data_json)),  -- после redaction
  task_id TEXT,
  prev_hash TEXT NOT NULL,
  hash TEXT NOT NULL
);
CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT,'audit_log is append-only'); END;
CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT,'audit_log is append-only'); END;
CREATE INDEX ix_audit_ts ON audit_log(ts);
CREATE INDEX ix_audit_task ON audit_log(task_id);

-- [P1]
CREATE TABLE permission_grants (
  id TEXT PRIMARY KEY,
  tool TEXT NOT NULL,
  scope_json TEXT NOT NULL CHECK (json_valid(scope_json)),   -- {"path_prefix": "...", "task_id": "..."}
  max_level INTEGER NOT NULL,
  expires_at TEXT,
  created_at TEXT NOT NULL,
  revoked_at TEXT
);

-- [P4]
CREATE TABLE approvals (
  id TEXT PRIMARY KEY,
  task_id TEXT REFERENCES tasks(id),
  step_id TEXT REFERENCES task_steps(id),
  tool TEXT NOT NULL,
  level INTEGER NOT NULL,
  args_hash TEXT NOT NULL,
  preview_json TEXT NOT NULL CHECK (json_valid(preview_json)),
  reason TEXT,                          -- почему спрашиваем (L4 / tainted / no grant)
  status TEXT NOT NULL CHECK (status IN ('pending','approved','rejected','expired')),
  decided_at TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX ix_approvals_status ON approvals(status);
```

## 2. Workspaces, проекты, диалоги

```sql
-- [P1]
CREATE TABLE workspaces (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  kind TEXT NOT NULL CHECK (kind IN ('personal','company','brand','project_group')),
  color TEXT NOT NULL DEFAULT '#22D3EE',
  language TEXT NOT NULL DEFAULT 'ru',
  currency TEXT NOT NULL DEFAULT 'UZS',
  contains_client_pii INTEGER NOT NULL DEFAULT 0,   -- CG-1: защитные меры; не разрешение на обработку
  archived INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  client_chat INTEGER NOT NULL DEFAULT 0 CHECK (client_chat IN (0, 1))  -- [UZ-1, 0009_uz1] «Ответы клиентам»
);

CREATE TABLE projects (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  name TEXT NOT NULL,
  description TEXT,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','done','archived')),
  created_at TEXT NOT NULL,
  UNIQUE (workspace_id, name)
);

-- [P2] (D-10: agent_id, override, archived)
CREATE TABLE conversations (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  project_id TEXT REFERENCES projects(id),
  title TEXT,
  agent_id TEXT NOT NULL DEFAULT 'personal_assistant' REFERENCES agent_profiles(id),
  override_provider_id TEXT REFERENCES providers(id),   -- выбор модели для этого разговора (NULL = роль агента)
  override_model TEXT,
  summary TEXT,                        -- rolling summary
  summary_upto_message_id TEXT,        -- последнее сообщение, вошедшее в summary
  archived INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  CHECK ((override_provider_id IS NULL) = (override_model IS NULL))
);
CREATE INDEX ix_conv_ws ON conversations(workspace_id, updated_at);

-- [P2] (D-10: client_msg_id, status, provider/agent/role, used_json, attachments_json)
CREATE TABLE messages (
  id TEXT PRIMARY KEY,
  conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  client_msg_id TEXT,                  -- ULID клиента (outbox телефона, D-08); повтор POST → тот же message
  role TEXT NOT NULL CHECK (role IN ('user','assistant','tool','system')),
  content TEXT NOT NULL,               -- для user в PII-workspace — уже замаскированный текст (CG-1)
  status TEXT NOT NULL DEFAULT 'done' CHECK (status IN ('streaming','done','cancelled','error')),
  error_code TEXT,
  language TEXT,                       -- ru | uz | en
  modality TEXT NOT NULL DEFAULT 'text' CHECK (modality IN ('text','voice')),  -- Phase 3V: 'voice' = текст надиктован (POST messages {modality})
  tool_calls_json TEXT CHECK (tool_calls_json IS NULL OR json_valid(tool_calls_json)),
  attachments_json TEXT CHECK (attachments_json IS NULL OR json_valid(attachments_json)),  -- [{upload_id,name,mime,size}]
  agent_id TEXT,
  provider_id TEXT,
  model TEXT,
  model_role TEXT,
  used_json TEXT CHECK (used_json IS NULL OR json_valid(used_json)),  -- блок «что я использовал»: агент, модель, инструменты, fallback
  tokens_in INTEGER, tokens_out INTEGER,
  run_id TEXT,
  created_at TEXT NOT NULL,
  UNIQUE (conversation_id, client_msg_id)
);
CREATE INDEX ix_messages_conv ON messages(conversation_id, created_at);

-- [P2] (D-10) Временные вложения: файл в <data>/uploads, удаляются через 24 ч, если не прикреплены
CREATE TABLE uploads (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  name TEXT NOT NULL,
  mime TEXT NOT NULL,
  size INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT                      -- NULL после прикрепления к сообщению
);
```

Оценки (`messages.feedback` из первой версии схемы) не хранятся в `messages`: единственный источник — `feedback_events` (D-10).

## 3. Провайдеры и расход

```sql
-- [P2] (D-10: is_default, settings_json, monthly_budget_usd, статус и кэш моделей)
CREATE TABLE providers (
  id TEXT PRIMARY KEY,                 -- 'openai', 'anthropic', 'google', 'custom_xyz'
  kind TEXT NOT NULL CHECK (kind IN ('openai','anthropic','google','openai_compatible')),
  display_name TEXT NOT NULL,
  base_url TEXT,                       -- обязателен для openai_compatible
  secret_ref TEXT NOT NULL,            -- имя в SecretStore (provider.<id>.api_key), НЕ сам ключ
  enabled INTEGER NOT NULL DEFAULT 1,
  is_default INTEGER NOT NULL DEFAULT 0,
  settings_json TEXT CHECK (settings_json IS NULL OR json_valid(settings_json)),  -- timeout_s, organization, region …
  pricing_json TEXT CHECK (pricing_json IS NULL OR json_valid(pricing_json)),  -- {model: {in_per_mtok, out_per_mtok}} — вводит владелец
  monthly_budget_usd REAL CHECK (monthly_budget_usd IS NULL OR monthly_budget_usd >= 0),  -- NULL = без лимита провайдера
  models_json TEXT CHECK (models_json IS NULL OR json_valid(models_json)),  -- кэш списка моделей из API провайдера
  models_fetched_at TEXT,
  status TEXT NOT NULL DEFAULT 'unknown' CHECK (status IN ('unknown','ok','error','disabled')),
  status_error TEXT,                   -- код ошибки после redaction, без тела ответа
  status_checked_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_providers_default ON providers(is_default) WHERE is_default = 1;

-- [P2] Все 10 ролей создаются миграцией; provider_id/model = NULL, пока владелец не назначит (D-10)
CREATE TABLE model_roles (
  role TEXT PRIMARY KEY CHECK (role IN ('main','reasoning','coding','research','fast','summarization','voice_stt','voice_tts','embedding','vision','client')),  -- client: [UZ-1, 0010_uz1_client] D-79
  provider_id TEXT REFERENCES providers(id) ON DELETE SET NULL,
  model TEXT,
  params_json TEXT CHECK (params_json IS NULL OR json_valid(params_json)),
  fallback_provider_id TEXT REFERENCES providers(id) ON DELETE SET NULL,
  fallback_model TEXT,
  fallback_policy TEXT NOT NULL DEFAULT 'ask' CHECK (fallback_policy IN ('never','ask','auto')),
  model_status TEXT NOT NULL DEFAULT 'unknown' CHECK (model_status IN ('unknown','available','unavailable')),
  model_checked_at TEXT,
  updated_at TEXT NOT NULL
);
-- Политики по умолчанию (D-03, MVP_PHASE_SPECS): ask — main/reasoning/coding/research/voice_stt/voice_tts/vision; auto — fast/summarization; never — embedding.

-- [P2] Какие провайдеры разрешены для workspace (защитная мера CG-1)
CREATE TABLE workspace_providers (
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  provider_id TEXT NOT NULL REFERENCES providers(id),
  PRIMARY KEY (workspace_id, provider_id)
);

-- [P2] Профили агентов (MASTER_BLUEPRINT §4C)
CREATE TABLE agent_profiles (
  id TEXT PRIMARY KEY,                -- personal_assistant, research, business, strategy, file, windows, browser, marketing, finance, project_manager, learning_memory
  display_name TEXT NOT NULL,
  instructions_md TEXT NOT NULL,      -- версия, одобренная владельцем
  instructions_version INTEGER NOT NULL DEFAULT 1,
  model_role TEXT NOT NULL REFERENCES model_roles(role),
  allowed_tools_json TEXT NOT NULL CHECK (json_valid(allowed_tools_json)),  -- подмножество реестра; не может превышать policy
  max_level INTEGER NOT NULL DEFAULT 1,  -- D-02: потолок уровня риска для профиля
  enabled INTEGER NOT NULL DEFAULT 1,
  available_from_phase INTEGER NOT NULL,
  updated_at TEXT NOT NULL
);

-- [P2] Пишется для каждого вызова, включая ошибки и отменённые (D-10: run_id, agent_id, fallback, cost_known)
CREATE TABLE llm_usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  provider_id TEXT NOT NULL,
  model TEXT NOT NULL,
  role TEXT NOT NULL,
  tokens_in INTEGER NOT NULL, tokens_out INTEGER NOT NULL,
  cost_usd REAL,                       -- NULL, если владелец не ввёл цену модели
  latency_ms INTEGER,
  ok INTEGER NOT NULL,
  error_code TEXT,
  fallback INTEGER NOT NULL DEFAULT 0, -- 1 = вызов через fallback-провайдера
  run_id TEXT, agent_id TEXT,
  task_id TEXT, conversation_id TEXT, workspace_id TEXT
);
CREATE INDEX ix_usage_ts ON llm_usage(ts);
CREATE INDEX ix_usage_provider_ts ON llm_usage(provider_id, ts);

-- [P2] Перенесена из P3 (D-07); колонки провайдера/модели/роли добавлены D-10 (критерий 11 Phase 2)
CREATE TABLE feedback_events (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  kind TEXT NOT NULL CHECK (kind IN ('thumbs_up','thumbs_down','correction','edit','cancel','reject_approval','retry_rephrase')),
  message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
  conversation_id TEXT,
  task_id TEXT, skill_id TEXT,
  content TEXT,                        -- комментарий или исправленный текст (после redaction)
  agent_id TEXT, provider_id TEXT, model TEXT, model_role TEXT,  -- снимок на момент ответа
  processed INTEGER NOT NULL DEFAULT 0,  -- Phase 3L
  created_at TEXT NOT NULL
);
CREATE INDEX ix_feedback_ws ON feedback_events(workspace_id, created_at);
```

**Бюджет (D-10):** месячный лимит — на провайдера (`providers.monthly_budget_usd`) и общий (`settings` ключ `llm.monthly_budget_usd`). Месяц — календарный в часовом поясе владельца. 80% → предупреждение (WS `notification` + Dashboard), 100% → вызовы отклоняются с `budget_exceeded`. Вызовы без цены модели (`cost_usd IS NULL`) в сумму не попадают: UI показывает «цена не задана — бюджет не контролируется» для такой модели.

## 4. Память

```sql
-- [P3]
CREATE TABLE memory_items (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  project_id TEXT REFERENCES projects(id),
  type TEXT NOT NULL CHECK (type IN ('episodic','semantic','procedural')),
  category TEXT NOT NULL CHECK (category IN ('personal','business','project','operational','knowledge')),
  kind TEXT NOT NULL CHECK (kind IN ('fact','preference','assumption','instruction','event','decision')),
  content TEXT NOT NULL,
  subject TEXT,
  confidence REAL NOT NULL DEFAULT 1.0,
  status TEXT NOT NULL CHECK (status IN ('active','pending_review','superseded','outdated','deleted')),
  source_type TEXT NOT NULL CHECK (source_type IN ('user_explicit','user_implicit','task_result','document','web','feedback')),
  source_ref TEXT,
  valid_from TEXT, valid_until TEXT,
  importance INTEGER NOT NULL DEFAULT 3,
  access_count INTEGER NOT NULL DEFAULT 0,
  last_accessed_at TEXT,
  supersedes_id TEXT REFERENCES memory_items(id),
  embedding_model TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX ix_mem_scope ON memory_items(workspace_id, status, type, category);
CREATE INDEX ix_mem_subject ON memory_items(workspace_id, subject);

CREATE VIRTUAL TABLE memory_fts USING fts5(tokens, item_id UNINDEXED, tokenize='ascii');  -- D-15: blind tokens

-- Реализовано (миграция 0003, D-14, D-15). Память хранится зашифрованной:
--   memory_items.content и subject — шифртекст AES-256-GCM "v1:<base64>", привязанный к id записи;
--   memory_fts(tokens, item_id) — «слепой» индекс: HMAC-токены основ слов, а не слова;
--   memory_embeddings.vector — nonce + шифртекст float32[dim]; поиск — numpy после расшифровки.
-- Ключ — в SecretStore (memory.key), в базе его нет. Виртуальная таблица vec0 не используется.
CREATE TABLE memory_embeddings (
  item_id TEXT PRIMARY KEY REFERENCES memory_items(id) ON DELETE CASCADE,
  model TEXT NOT NULL,              -- модель эмбеддингов; другая модель → переиндексация
  dim INTEGER NOT NULL,             -- 384 для multilingual-e5-small
  vector BLOB NOT NULL,             -- nonce + AES-256-GCM(float32[dim])
  created_at TEXT NOT NULL
);
-- memory_fts ведёт приложение в той же транзакции; триггер удаляет токены при удалении записи.

-- feedback_events создаётся в Phase 2 (§3, D-07/D-10)
```

## 5. Задачи

```sql
-- [P1: ручной список задач; P4: Execution Core (task_steps, tool_calls); P9: Task Engine (planner, dependencies)]
CREATE TABLE tasks (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  project_id TEXT REFERENCES projects(id),
  conversation_id TEXT REFERENCES conversations(id),  -- [P2] ALTER TABLE в миграции 0002; задача, созданная из чата
  title TEXT NOT NULL,
  description TEXT,
  goal TEXT,
  success_criteria_json TEXT CHECK (success_criteria_json IS NULL OR json_valid(success_criteria_json)),
  status TEXT NOT NULL DEFAULT 'inbox' CHECK (status IN ('inbox','planned','in_progress','waiting','needs_approval','blocked','completed','failed','cancelled')),
  status_reason TEXT,
  priority TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high','urgent')),
  deadline TEXT,
  assigned_agent TEXT NOT NULL DEFAULT 'owner',   -- 'owner' | id профиля агента
  executable INTEGER NOT NULL DEFAULT 0,
  progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  follow_up TEXT,
  follow_up_at TEXT,
  plan_json TEXT CHECK (plan_json IS NULL OR json_valid(plan_json)),
  plan_version INTEGER NOT NULL DEFAULT 0,
  origin TEXT NOT NULL CHECK (origin IN ('chat','voice','automation','workflow','manual','api')),  -- Phase 3V: tasks.create из голосового сообщения → 'voice'
  tainted INTEGER NOT NULL DEFAULT 0,
  result_summary TEXT,
  result_refs_json TEXT,
  error TEXT,
  verification TEXT CHECK (verification IN ('passed','failed','partial','skipped')),
  budget_tokens INTEGER, used_tokens INTEGER NOT NULL DEFAULT 0,
  budget_steps INTEGER NOT NULL DEFAULT 50, used_steps INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, started_at TEXT, completed_at TEXT, updated_at TEXT NOT NULL
);
CREATE INDEX ix_tasks_status ON tasks(status, priority);
CREATE INDEX ix_tasks_ws ON tasks(workspace_id, created_at);
CREATE INDEX ix_tasks_deadline ON tasks(workspace_id, deadline);

CREATE TABLE task_dependencies (
  task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  depends_on_task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  PRIMARY KEY (task_id, depends_on_task_id),
  CHECK (task_id <> depends_on_task_id)
);

CREATE TABLE task_steps (
  id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  idx INTEGER NOT NULL,
  plan_version INTEGER NOT NULL,
  title TEXT NOT NULL,
  tool TEXT,
  args_json TEXT CHECK (args_json IS NULL OR json_valid(args_json)),
  level INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL CHECK (status IN ('pending','running','waiting_approval','done','failed','skipped','interrupted','unverified')),
  idempotency_key TEXT NOT NULL,
  attempt INTEGER NOT NULL DEFAULT 0,
  output_ref TEXT,
  verification_json TEXT,
  error TEXT,
  started_at TEXT, finished_at TEXT,
  UNIQUE (task_id, plan_version, idx)
);

CREATE TABLE task_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  ts TEXT NOT NULL,
  type TEXT NOT NULL,
  data_json TEXT
);

CREATE TABLE tool_calls (
  id TEXT PRIMARY KEY,
  idempotency_key TEXT UNIQUE,
  task_id TEXT, step_id TEXT, conversation_id TEXT,
  tool TEXT NOT NULL,
  level INTEGER NOT NULL,
  args_json TEXT,                      -- после redaction
  decision TEXT NOT NULL,
  ok INTEGER,
  output_json TEXT,                    -- или ссылка на файл, если > 256 KB
  verified INTEGER,
  undo_json TEXT,
  error TEXT,
  started_at TEXT NOT NULL, finished_at TEXT
);
```

## 6. Навыки и обучение

```sql
-- [P4: workflows владельца; P11: предложения learning]
CREATE TABLE skills (
  id TEXT PRIMARY KEY,                 -- slug
  workspace_id TEXT REFERENCES workspaces(id),   -- NULL = глобальный
  name TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('draft','testing','awaiting_approval','active','deprecated')),
  active_version INTEGER,
  runs INTEGER NOT NULL DEFAULT 0, successes INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE skill_versions (
  skill_id TEXT NOT NULL REFERENCES skills(id),
  version INTEGER NOT NULL,
  definition_yaml TEXT NOT NULL,
  change_note TEXT,
  created_by TEXT NOT NULL CHECK (created_by IN ('user','learning')),
  approved_at TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (skill_id, version)
);
CREATE TABLE skill_test_runs (
  id TEXT PRIMARY KEY,
  skill_id TEXT NOT NULL, version INTEGER NOT NULL,
  sandbox_path TEXT NOT NULL,
  status TEXT NOT NULL,
  report_json TEXT,
  created_at TEXT NOT NULL
);
```

**L-1 (миграция `0005_learning`, D-62), сделано.** Карточки и разборы обучения; текст карточки зашифрован ключом памяти.

```sql
CREATE TABLE learning_proposals (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),  -- только Personal
  kind TEXT NOT NULL,                  -- L-1: 'memory_add'; остальные виды — этапы L-2…L-6
  body_enc TEXT NOT NULL,              -- {title, rule, kind, reason, before, after}, AES-GCM ключом памяти
  evidence_json TEXT NOT NULL,         -- [{id, kind, message_id, conversation_id, created_at}] — без текста
  risk TEXT NOT NULL,                  -- low | medium | high
  status TEXT NOT NULL,                -- pending | accepted | rejected | rolled_back | expired
  topic_hash TEXT NOT NULL,            -- sha256(workspace:тема): повторы и блок на 60 дней после 2 отказов
  run_id TEXT,
  applied_json TEXT,                   -- {item, created, replaced}: запись памяти и заменённая ею
  created_at TEXT NOT NULL, decided_at TEXT,
  expires_at TEXT NOT NULL             -- created_at + 30 дней
);
CREATE INDEX ix_learning_proposals_status ON learning_proposals (workspace_id, status, created_at);
CREATE INDEX ix_learning_proposals_topic ON learning_proposals (workspace_id, topic_hash);
CREATE TABLE learning_runs (
  id TEXT PRIMARY KEY,
  trigger TEXT NOT NULL,               -- nightly | manual
  started_at TEXT NOT NULL, finished_at TEXT,
  signals INTEGER NOT NULL DEFAULT 0, proposals INTEGER NOT NULL DEFAULT 0,
  cost_usd REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL,                -- running | ok | no_signals | daily_cap | limit_reached | no_model | failed
  error_code TEXT
);
CREATE INDEX ix_learning_runs_started ON learning_runs (started_at);
ALTER TABLE llm_usage ADD COLUMN purpose TEXT;  -- 'learning' у фоновых вызовов; NULL у чата и остального
```

Настройки (`settings`): `learning.enabled` (true), `learning.hour` (3), `learning.monthly_limit_usd` (2.0). Сигналы — `feedback_events` пространства Personal (`processed` = 1 после разбора) и поправки в чате («не так», «я же просил»).

**L-2 (миграция `0006_profiles`, D-66), сделано.** Профили «Владелец» и «DREAMS»: каждая правка — новая версия, откат — тоже новая версия; текст полей зашифрован ключом памяти и привязан к id строки.

```sql
CREATE TABLE profile_versions (
  id TEXT PRIMARY KEY,
  profile TEXT NOT NULL,               -- owner | dreams | interview (черновик анкеты)
  version INTEGER NOT NULL,            -- 1, 2, 3 … по профилю; у черновика 0
  status TEXT NOT NULL,                -- active | superseded; у черновика draft | confirmed | discarded | expired
  fields_enc TEXT NOT NULL,            -- {поле: текст}; у черновика {owner, dreams, step}; AES-GCM ключом памяти
  source TEXT NOT NULL,                -- settings | interview | rollback:<версия>
  changed_fields TEXT NOT NULL DEFAULT '[]',  -- только имена полей
  conversation_id TEXT,
  created_at TEXT NOT NULL, decided_at TEXT,
  expires_at TEXT                      -- черновик: created_at + 7 дней
);
CREATE INDEX ix_profile_versions_profile ON profile_versions (profile, status, version);
```

## 7. Автоматизации

```sql
-- [P10; напоминания — P9]
CREATE TABLE automations (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('schedule','reminder','monitor','research_watch','file_watch')),
  trigger_json TEXT NOT NULL,
  action_json TEXT NOT NULL,
  approved_tools_json TEXT NOT NULL,
  max_level INTEGER NOT NULL,
  missed_run_policy TEXT NOT NULL DEFAULT 'run_once',
  enabled INTEGER NOT NULL DEFAULT 1,
  next_run_at TEXT, last_run_at TEXT, last_status TEXT,
  approved_at TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX ix_auto_next ON automations(enabled, next_run_at);
CREATE TABLE automation_runs (
  id TEXT PRIMARY KEY,
  automation_id TEXT NOT NULL REFERENCES automations(id) ON DELETE CASCADE,
  scheduled_for TEXT NOT NULL,
  started_at TEXT, finished_at TEXT,
  status TEXT NOT NULL,
  task_id TEXT,
  summary TEXT, error TEXT,
  UNIQUE (automation_id, scheduled_for)
);
```

## 8. Файлы и исследования

```sql
-- [P4] Журнал recovery-папки (вместо удаления)
CREATE TABLE recovery_items (
  id TEXT PRIMARY KEY,
  original_path TEXT NOT NULL,
  recovery_path TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  size INTEGER NOT NULL,
  task_id TEXT, tool_call_id TEXT,
  moved_at TEXT NOT NULL,
  restored_at TEXT,
  purged_at TEXT                         -- только вручную владельцем
);
```


```sql
-- [P5]
CREATE TABLE indexed_folders (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  path TEXT NOT NULL UNIQUE,
  recursive INTEGER NOT NULL DEFAULT 1,
  include_globs TEXT, exclude_globs TEXT,
  last_scan_at TEXT
);
CREATE TABLE files (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  path TEXT NOT NULL UNIQUE,
  mime TEXT, size INTEGER, mtime TEXT, sha256 TEXT,
  contains_client_pii INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL CHECK (status IN ('pending','indexed','error','removed')),
  error TEXT,
  indexed_at TEXT
);
CREATE TABLE file_chunks (
  id TEXT PRIMARY KEY,
  file_id TEXT NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  workspace_id TEXT NOT NULL,
  idx INTEGER NOT NULL,
  locator TEXT,                         -- "page 3" / "sheet KPI!A1:F20"
  content TEXT NOT NULL
);
CREATE VIRTUAL TABLE chunk_fts USING fts5(content, chunk_id UNINDEXED, tokenize='unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE chunk_vec USING vec0(chunk_id TEXT PRIMARY KEY, embedding float[1536]);

-- [P7]
CREATE TABLE research_reports (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  task_id TEXT REFERENCES tasks(id),
  question TEXT NOT NULL,
  report_md TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE research_sources (
  id TEXT PRIMARY KEY,
  report_id TEXT REFERENCES research_reports(id) ON DELETE CASCADE,
  url TEXT NOT NULL,
  title TEXT, publisher TEXT, published_at TEXT,
  accessed_at TEXT NOT NULL,
  reliability TEXT CHECK (reliability IN ('primary','secondary','low')),
  excerpt TEXT                          -- короткая выдержка для проверки утверждения
);
CREATE TABLE research_claims (
  id TEXT PRIMARY KEY,
  report_id TEXT NOT NULL REFERENCES research_reports(id) ON DELETE CASCADE,
  claim TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('confirmed','single_source','assumption','conflicting','outdated')),
  source_ids_json TEXT NOT NULL
);
```

## 9a. CRM (миграция `0007_crm`, CRM-1, D-74)

Имя, телефон, заметки и комментарий закрытия — `v1:` AES-256-GCM ключом памяти, привязаны к id строки. `phone_hmac` — HMAC-SHA256 индексным ключом памяти от `phone:+998…`: по нему ищется дубль, открытого номера в базе нет.

```sql
CREATE TABLE crm_managers (id TEXT PRIMARY KEY, name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
  user_id INTEGER, created_at TEXT NOT NULL);                -- user_id пуст до входа менеджеров (CRM-3)
CREATE TABLE crm_clients (
  id TEXT PRIMARY KEY, name_enc TEXT NOT NULL, phone_enc TEXT NOT NULL, phone_hmac TEXT NOT NULL,
  country TEXT NOT NULL, language TEXT NOT NULL, source TEXT NOT NULL, note_enc TEXT,
  archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_crm_clients_phone ON crm_clients (phone_hmac);
CREATE TABLE crm_cases (
  id TEXT PRIMARY KEY, client_id TEXT NOT NULL REFERENCES crm_clients(id),
  brand TEXT NOT NULL, direction TEXT NOT NULL, visa_country TEXT NOT NULL, visa_type TEXT NOT NULL,
  manager_id TEXT REFERENCES crm_managers(id),
  stage INTEGER NOT NULL DEFAULT 1 CHECK (stage BETWEEN 1 AND 9), outcome TEXT,      -- visa | refusal (этапы 8–9)
  price_minor INTEGER, price_currency TEXT, note_enc TEXT,
  closed_at TEXT, close_reason TEXT, close_comment_enc TEXT, closed_stage INTEGER,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE crm_case_events (                               -- история дела: created, stage, closed, reopened, payment
  id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL REFERENCES crm_cases(id), ts TEXT NOT NULL,
  actor TEXT NOT NULL, kind TEXT NOT NULL, from_stage INTEGER, to_stage INTEGER, data_json TEXT
);
CREATE TABLE crm_payments (
  id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES crm_cases(id),
  kind TEXT NOT NULL,                                        -- service | consular_fee (не доход)
  label TEXT NOT NULL, amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
  currency TEXT NOT NULL,                                    -- USD (центы) | UZS (сумы)
  due_date TEXT NOT NULL, status TEXT NOT NULL,              -- expected | received
  received_date TEXT, usd_rate TEXT, rate_source TEXT, rate_date TEXT,  -- курс ЦБ или manual, на день получения
  usd_minor INTEGER,                                         -- сумма в USD, фиксируется один раз
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE crm_fx_rates (date TEXT NOT NULL, currency TEXT NOT NULL, rate TEXT NOT NULL,
  set_date TEXT NOT NULL, fetched_at TEXT NOT NULL, PRIMARY KEY (date, currency));  -- курсы cbu.uz, без данных клиентов
```

## 9b. CRM-2 (миграция `0008_crm2`, D-75)

Заметки к документам, вузам и комиссиям — `v1:` AES-256-GCM ключом памяти. Названия шаблонов, документов, вузов и статусов — открытым текстом (не данные клиентов). Сканов и фото документов нет.

```sql
ALTER TABLE crm_cases ADD COLUMN lead_status_id INTEGER;     -- статус лида (номер, имя можно переименовать)
ALTER TABLE crm_cases ADD COLUMN call_date TEXT;             -- «Gaplashilgan sana», последний разговор
ALTER TABLE crm_cases ADD COLUMN doc_template_id TEXT;       -- из какого шаблона чек-лист
CREATE TABLE crm_doc_templates (id TEXT PRIMARY KEY, country TEXT NOT NULL, direction TEXT NOT NULL,
  visa_type TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE crm_doc_template_items (id TEXT PRIMARY KEY, template_id TEXT NOT NULL REFERENCES crm_doc_templates(id),
  position INTEGER NOT NULL, title TEXT NOT NULL, required INTEGER NOT NULL DEFAULT 1, has_expiry INTEGER NOT NULL DEFAULT 0);
CREATE TABLE crm_case_docs (                                 -- копия пунктов в деле: шаблон потом меняется, дело — нет
  id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES crm_cases(id), template_item_id TEXT,  -- NULL: свой пункт
  position INTEGER NOT NULL, title TEXT NOT NULL, required INTEGER NOT NULL, has_expiry INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'missing',                    -- missing | present | not_needed
  valid_until TEXT, note_enc TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE crm_universities (id TEXT PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL,
  kind TEXT NOT NULL, percent_bp INTEGER, fixed_minor INTEGER, currency TEXT,   -- percent (базисные пункты) | fixed
  note_enc TEXT, archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE crm_commissions (                               -- комиссия вуза по делу «Учёба», только Personal
  id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES crm_cases(id), university_id TEXT NOT NULL REFERENCES crm_universities(id),
  kind TEXT NOT NULL, percent_bp INTEGER, tuition_minor INTEGER, amount_minor INTEGER NOT NULL,
  currency TEXT NOT NULL,                                    -- USD | UZS | EUR | CAD | GBP
  due_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'expected',
  received_date TEXT, received_minor INTEGER, currency_rate TEXT, usd_rate TEXT, rate_source TEXT, rate_date TEXT,
  usd_minor INTEGER,                                         -- в USD, фиксируется при получении
  partner_name TEXT, partner_kind TEXT, partner_value INTEGER,  -- доля партнёрской платформы
  note_enc TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE crm_lead_statuses (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, hint TEXT NOT NULL,
  color TEXT NOT NULL, group_code TEXT NOT NULL, position INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL);                                 -- 10 начальных статусов владельца, удаления нет
CREATE TABLE crm_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);   -- goal_minor, goal_start
```

## 9. Business

```sql
-- [P8]
CREATE TABLE datasets (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('sales','expenses','customers','inventory','custom')),
  schema_json TEXT NOT NULL,
  source TEXT NOT NULL,
  row_count INTEGER NOT NULL DEFAULT 0,
  imported_at TEXT NOT NULL
);
CREATE TABLE dataset_rows (
  dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
  row_idx INTEGER NOT NULL,
  row_json TEXT NOT NULL,
  PRIMARY KEY (dataset_id, row_idx)
);
CREATE TABLE kpi_definitions (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  name TEXT NOT NULL,
  formula TEXT NOT NULL,
  unit TEXT, currency TEXT,
  target REAL,
  direction TEXT NOT NULL CHECK (direction IN ('up','down')),
  period TEXT NOT NULL CHECK (period IN ('day','week','month','quarter')),
  dataset_id TEXT REFERENCES datasets(id),
  created_at TEXT NOT NULL
);
CREATE TABLE kpi_values (
  kpi_id TEXT NOT NULL REFERENCES kpi_definitions(id) ON DELETE CASCADE,
  period_start TEXT NOT NULL,
  value REAL NOT NULL,
  computed_at TEXT NOT NULL,
  source TEXT NOT NULL,
  PRIMARY KEY (kpi_id, period_start)
);
CREATE TABLE risks (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  title TEXT NOT NULL, description TEXT,
  probability INTEGER CHECK (probability BETWEEN 1 AND 5),
  impact INTEGER CHECK (impact BETWEEN 1 AND 5),
  mitigation TEXT, owner TEXT,
  status TEXT NOT NULL DEFAULT 'open',
  created_at TEXT NOT NULL
);
```

## 10. Сиды (единственные начальные данные)
- `workspaces`: одна запись `Personal` (kind=personal). Компании (DREAMS DESTINATIONS LLC, GO FOR VISA) создаёт владелец в мастере настройки — в код не зашиваются.
- `agent_profiles` (Phase 2): 11 профилей из MASTER_ARCHITECTURE §5.1 с базовыми инструкциями (`available_from_phase` определяет, когда профиль появляется в UI; в Phase 2 доступен только `personal_assistant`).
- `model_roles` (Phase 2): 10 ролей без провайдера и модели, с политиками fallback по умолчанию. Провайдеры не сидируются: их добавляет владелец.
- `model_roles` (UZ-1, 0010_uz1_client): роль `client` — Claude Opus 5.5 первого включённого поставщика Anthropic (если он есть), без запасной модели, политика `never` (D-79, D-82).
- `settings`: значения по умолчанию из конфига.
- Никаких демо-KPI, демо-задач, демо-памяти.
