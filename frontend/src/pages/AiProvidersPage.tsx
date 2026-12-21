import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import {
  type NewProvider, type RoleUpdate, providerApi, useGlobalBudget, useModelRoles, useProviderMutation, useProviders, useUsage,
} from "../api/ai";
import { api } from "../api/client";
import type { FallbackPolicy, ModelRole, Page, Provider, ProviderKind, Workspace } from "../api/types";
import { BudgetMeter } from "../components/BudgetMeter";
import { ConfirmDialog, Modal } from "../components/Modal";
import { useToast } from "../components/Toasts";
import { useFormatDate } from "../lib/format";
import { parseMoney } from "../lib/money";

const KINDS: ProviderKind[] = ["openai", "anthropic", "google", "openai_compatible"];
const POLICIES: FallbackPolicy[] = ["ask", "auto", "never"];


export default function AiProvidersPage() {
  const { t } = useTranslation();
  const providers = useProviders();
  const [adding, setAdding] = useState(false);
  const list = providers.data?.items ?? [];

  return (
    <div className="page">
      <div className="page__head">
        <h1 className="page__title">{t("ai.title")}</h1>
        <Link className="link" to="/settings">← {t("nav.settings")}</Link>
      </div>
      <p className="muted">{t("ai.intro")}</p>

      <section className="panel">
        <header className="card__head">
          <h2>{t("ai.providers")}</h2>
          <button type="button" className="btn btn--primary" onClick={() => setAdding(true)}>+ {t("ai.add")}</button>
        </header>
        {list.length === 0 && <p className="muted">{providers.isLoading ? t("app.loading") : t("chat.noModel")}</p>}
        {list.map((provider) => <ProviderCard key={provider.id} provider={provider} />)}
      </section>

      <RolesPanel providers={list} />
      <PiiPanel providers={list} />
      <BudgetPanel />
      {adding && <AddProviderDialog onClose={() => setAdding(false)} />}
    </div>
  );
}

function ProviderCard({ provider }: { provider: Provider }) {
  const { t } = useTranslation();
  const toast = useToast();
  const formatDate = useFormatDate();
  const [key, setKey] = useState("");
  const [editingKey, setEditingKey] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [budget, setBudget] = useState(provider.monthly_budget_usd?.toString() ?? "");
  const roles = useModelRoles();
  const mutate = useProviderMutation(async (run: () => Promise<unknown>) => run());

  const act = async (run: () => Promise<unknown>, done?: string) => {
    try {
      await mutate.mutateAsync(run);
      if (done) toast.show(done, "ok");
      return true;
    } catch (error) {
      toast.error(error);
      return false;
    }
  };
  const test = async () => {
    try {
      const result = await mutate.mutateAsync(() => providerApi.test(provider.id));
      const r = result as Awaited<ReturnType<typeof providerApi.test>>;
      if (r.ok) toast.show(t("ai.testOk", { count: r.models ?? 0, ms: r.latency_ms }), "ok");
      else toast.show(`${provider.display_name}: ${t(`errors.${r.error?.code}`, { defaultValue: r.error?.message ?? "" })}`, "error");
    } catch (error) {
      toast.error(error);
    }
  };
  const status = provider.status === "ok" || provider.status === "error" ? provider.status : "unknown";
  const roleModels = (roles.data?.items ?? []).flatMap((r) => [
    r.provider_id === provider.id ? r.model : null,
    r.fallback_provider_id === provider.id ? r.fallback_model : null,
  ]).filter((m): m is string => Boolean(m));
  const priced = Array.from(new Set([...roleModels, ...Object.keys(provider.pricing)]));

  return (
    <article className="provider" aria-label={provider.display_name}>
      <div className="provider__head">
        <span className="provider__name">{provider.display_name}</span>
        <span className="tag tag--quiet mono">{provider.id} · {provider.kind}</span>
        <span className={`status status--${status === "ok" ? "ok" : status === "error" ? "offline" : "degraded"}`}>
          <span className="status__dot" />{t(`ai.status.${status}`)}{provider.status_error ? ` (${provider.status_error})` : ""}
        </span>
        {/* D-65: the date next to "key saved" is when the owner saved it; the connection check has its own line */}
        <span className={provider.key_set ? "ok-text small" : "danger small"}>
          {provider.key_set ? t("ai.keySet") : t("ai.keyMissing")}{provider.key_set && provider.key_saved_at ? ` · ${formatDate(provider.key_saved_at)}` : ""}
        </span>
        {provider.status_checked_at && <span className="small muted">{t("ai.checkedAt", { date: formatDate(provider.status_checked_at) })}</span>}
      </div>
      <div className="actions-row">
        <button type="button" className="btn btn--small" disabled={!provider.key_set || mutate.isPending} onClick={() => void test()}>{t("ai.test")}</button>
        <button type="button" className="btn btn--small" onClick={() => setEditingKey((v) => !v)}>{t("ai.replaceKey")}</button>
        {provider.key_set && (
          <button type="button" className="btn btn--small btn--ghost-danger" onClick={() => void act(() => providerApi.deleteKey(provider.id), t("app.saved"))}>{t("ai.deleteKey")}</button>
        )}
        <label className="check">
          <input type="checkbox" checked={provider.enabled} onChange={() => void act(() => providerApi.update(provider.id, { enabled: !provider.enabled }))} />
          {t("ai.enabled")}
        </label>
        <label className="check">
          <input type="checkbox" checked={provider.is_default} disabled={provider.is_default} onChange={() => void act(() => providerApi.update(provider.id, { is_default: true }))} />
          {t("ai.makeDefault")}
        </label>
        <button type="button" className="btn btn--small btn--ghost-danger" onClick={() => setConfirmDelete(true)}>{t("app.delete")}</button>
      </div>
      {editingKey && (
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            void act(() => providerApi.setKey(provider.id, key.trim()), t("app.saved")).then((ok) => {
              if (ok) {
                setKey("");
                setEditingKey(false);
              }
            });
          }}
        >
          <label className="field">
            <span>{t("ai.apiKey")}</span>
            <input type="password" autoComplete="off" spellCheck={false} value={key} onChange={(e) => setKey(e.target.value)} />
          </label>
          <button type="submit" className="btn" disabled={key.trim().length < 8} style={{ alignSelf: "end" }}>{t("app.save")}</button>
        </form>
      )}
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          const amount = parseMoney(budget);
          if (amount !== undefined) void act(() => providerApi.update(provider.id, { monthly_budget_usd: amount }), t("app.saved"));
        }}
      >
        <label className="field">
          <span>{t("ai.budget")}</span>
          <input inputMode="decimal" placeholder={t("ai.noLimit")} value={budget} aria-invalid={parseMoney(budget) === undefined} onChange={(e) => setBudget(e.target.value)} />
          {parseMoney(budget) === undefined && <span className="small warn" role="alert">{t("app.badMoney")}</span>}
        </label>
        <button type="submit" className="btn" style={{ alignSelf: "end" }} disabled={parseMoney(budget) === undefined}>{t("app.save")}</button>
      </form>
      <BudgetMeter budget={provider.budget} />
      <PricingEditor provider={provider} models={priced} onSave={(pricing) => act(() => providerApi.update(provider.id, { pricing }), t("app.saved"))} />
      <details>
        <summary className="small muted">{t("ai.models")} ({provider.models.length})</summary>
        {provider.models.length ? (
          <ul className="mini-list">{provider.models.map((m) => <li key={m.id}><span className="mini-list__title mono">{m.id}</span></li>)}</ul>
        ) : (
          <p className="small muted">{t("ai.noModels")}</p>
        )}
      </details>
      {confirmDelete && (
        <ConfirmDialog
          title={t("app.delete")}
          text={t("ai.deleteConfirm", { name: provider.display_name })}
          confirmLabel={t("app.delete")}
          danger
          onConfirm={() => void act(() => providerApi.remove(provider.id)).then(() => setConfirmDelete(false))}
          onClose={() => setConfirmDelete(false)}
        />
      )}
    </article>
  );
}

function PricingEditor({ provider, models, onSave }: { provider: Provider; models: string[]; onSave(pricing: Record<string, { in_per_mtok: number; out_per_mtok: number }>): Promise<boolean> }) {
  const { t } = useTranslation();
  const initial = Object.fromEntries(
    models.map((m) => [m, { in: provider.pricing[m]?.in_per_mtok?.toString() ?? "", out: provider.pricing[m]?.out_per_mtok?.toString() ?? "" }]),
  );
  const [draft, setDraft] = useState<Record<string, { in: string; out: string }> | null>(null);
  const values = draft ?? initial;
  if (models.length === 0) return null;
  const bad = Object.values(values).some((v) => parseMoney(v.in) === undefined || parseMoney(v.out) === undefined);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const pricing: Record<string, { in_per_mtok: number; out_per_mtok: number }> = {};
    for (const [model, v] of Object.entries(values)) {
      const input = parseMoney(v.in);
      const output = parseMoney(v.out);
      if (input != null && output != null) pricing[model] = { in_per_mtok: input, out_per_mtok: output };
    }
    void onSave(pricing).then((ok) => ok && setDraft(null));
  };
  return (
    <form className="stack" style={{ gap: 6 }} onSubmit={submit}>
      <span className="small muted">{t("ai.pricing")}</span>
      {models.map((model) => (
        <div className="price-row" key={model}>
          <span className="mono small">{model}{!provider.pricing[model] && <span className="warn"> · {t("ai.unknownPrice")}</span>}</span>
          <input aria-label={`${model} in`} inputMode="decimal" value={values[model]?.in ?? ""} onChange={(e) => setDraft({ ...values, [model]: { ...values[model], in: e.target.value } })} />
          <input aria-label={`${model} out`} inputMode="decimal" value={values[model]?.out ?? ""} onChange={(e) => setDraft({ ...values, [model]: { ...values[model], out: e.target.value } })} />
        </div>
      ))}
      {bad && <span className="small warn" role="alert">{t("app.badMoney")}</span>}
      <div><button type="submit" className="btn btn--small" disabled={draft === null || bad}>{t("app.save")}</button></div>
    </form>
  );
}

function AddProviderDialog({ onClose }: { onClose(): void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const [form, setForm] = useState({ id: "", kind: "openai" as ProviderKind, display_name: "", base_url: "", api_key: "", budget: "" });
  const create = useProviderMutation((body: NewProvider) => providerApi.create(body));
  const set = (patch: Partial<typeof form>) => setForm((f) => ({ ...f, ...patch }));
  const valid = /^[a-z0-9][a-z0-9-]{0,39}$/.test(form.id) && form.display_name.trim() && (form.kind !== "openai_compatible" || form.base_url.trim());

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    try {
      await create.mutateAsync({
        id: form.id, kind: form.kind, display_name: form.display_name.trim(),
        base_url: form.kind === "openai_compatible" ? form.base_url.trim() : null,
        api_key: form.api_key.trim() || undefined, monthly_budget_usd: parseMoney(form.budget) ?? null,
      });
      setForm((f) => ({ ...f, api_key: "" })); // the key leaves memory as soon as it is stored
      toast.show(t("app.saved"), "ok");
      onClose();
    } catch (error) {
      toast.error(error);
    }
  };
  return (
    <Modal
      title={t("ai.add")}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn--ghost" onClick={onClose}>{t("app.cancel")}</button>
          <button type="submit" form="add-provider" className="btn btn--primary" disabled={!valid || parseMoney(form.budget) === undefined || create.isPending}>{t("app.create")}</button>
        </>
      }
    >
      <form id="add-provider" className="stack" onSubmit={(e) => void submit(e)}>
        <label className="field">
          <span>{t("ai.kind")}</span>
          <select value={form.kind} onChange={(e) => {
            const kind = e.target.value as ProviderKind;
            set({ kind, id: form.id || kind.replace("_", "-"), display_name: form.display_name || kind });
          }}>
            {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
        </label>
        <label className="field"><span>{t("ai.id")}</span><input value={form.id} onChange={(e) => set({ id: e.target.value.toLowerCase() })} maxLength={40} /></label>
        <label className="field"><span>{t("ai.name")}</span><input value={form.display_name} onChange={(e) => set({ display_name: e.target.value })} maxLength={80} /></label>
        {form.kind === "openai_compatible" && (
          <label className="field"><span>{t("ai.baseUrl")}</span><input type="url" value={form.base_url} onChange={(e) => set({ base_url: e.target.value })} /></label>
        )}
        <label className="field">
          <span>{t("ai.apiKey")}</span>
          <input type="password" autoComplete="off" spellCheck={false} value={form.api_key} onChange={(e) => set({ api_key: e.target.value })} />
        </label>
        <label className="field"><span>{t("ai.budget")}</span><input inputMode="decimal" placeholder={t("ai.noLimit")} value={form.budget} aria-invalid={parseMoney(form.budget) === undefined} onChange={(e) => set({ budget: e.target.value })} />{parseMoney(form.budget) === undefined && <span className="small warn" role="alert">{t("app.badMoney")}</span>}</label>
      </form>
    </Modal>
  );
}

function toUpdate(role: ModelRole): RoleUpdate {
  return {
    provider_id: role.provider_id, model: role.model, fallback_provider_id: role.fallback_provider_id,
    fallback_model: role.fallback_model, fallback_policy: role.fallback_policy,
    params: Object.keys(role.params).length ? role.params : undefined,
  };
}

function RolesPanel({ providers }: { providers: Provider[] }) {
  const { t } = useTranslation();
  const toast = useToast();
  const roles = useModelRoles();
  const [draft, setDraft] = useState<Record<string, RoleUpdate> | null>(null);
  const save = useProviderMutation((body: Record<string, RoleUpdate>) => providerApi.saveRoles(body));
  const items = roles.data?.items ?? [];
  const current: Record<string, RoleUpdate> = draft ?? Object.fromEntries(items.map((r) => [r.role, toUpdate(r)]));
  const change = (role: string, patch: Partial<RoleUpdate>) => {
    const next = { ...current[role], ...patch };
    // A model belongs to its provider: changing the provider clears the model.
    if (patch.provider_id !== undefined) next.model = patch.provider_id ? next.model : null;
    if (patch.fallback_provider_id !== undefined) next.fallback_model = patch.fallback_provider_id ? next.fallback_model : null;
    setDraft({ ...current, [role]: next });
  };
  const modelsOf = (id: string | null) => providers.find((p) => p.id === id)?.models ?? [];

  const submit = async () => {
    const body = Object.fromEntries(
      Object.entries(current).map(([role, r]) => [role, {
        ...r,
        provider_id: r.provider_id && r.model?.trim() ? r.provider_id : null,
        model: r.provider_id && r.model?.trim() ? r.model.trim() : null,
        fallback_provider_id: r.fallback_provider_id && r.fallback_model?.trim() ? r.fallback_provider_id : null,
        fallback_model: r.fallback_provider_id && r.fallback_model?.trim() ? r.fallback_model.trim() : null,
      }]),
    );
    try {
      await save.mutateAsync(body);
      setDraft(null);
      toast.show(t("app.saved"), "ok");
    } catch (error) {
      toast.error(error);
    }
  };

  return (
    <section className="panel">
      <header className="card__head">
        <h2>{t("ai.roles")}</h2>
        <button type="button" className="btn btn--primary" disabled={draft === null || save.isPending} onClick={() => void submit()}>{t("ai.saveRoles")}</button>
      </header>
      <div style={{ overflowX: "auto" }}>
        <table className="roles">
          <thead>
            <tr><th>{t("ai.role")}</th><th>{t("ai.model")}</th><th>{t("ai.fallback")}</th><th>{t("ai.policy")}</th></tr>
          </thead>
          <tbody>
            {items.map((role) => {
              const r = current[role.role];
              if (!r) return null;
              const label = t(`ai.roleNames.${role.role}`, { defaultValue: role.role });
              return (
                <tr key={role.role}>
                  <td>
                    {label}
                    {role.provider_id && role.model_status && !["ok", "available", "unknown"].includes(role.model_status) && (
                      <span className="badge badge--warn">{t(`ai.modelStatus.${role.model_status}`, { defaultValue: role.model_status })}</span>
                    )}
                  </td>
                  <td>
                    <div className="row" style={{ gap: 6 }}>
                      <select aria-label={`${label}: ${t("ai.providers")}`} value={r.provider_id ?? ""} onChange={(e) => change(role.role, { provider_id: e.target.value || null })}>
                        <option value="">{t("ai.unassigned")}</option>
                        {providers.map((p) => <option key={p.id} value={p.id}>{p.display_name}</option>)}
                      </select>
                      {r.provider_id && (
                        <ModelInput label={`${label}: ${t("ai.model")}`} value={r.model ?? ""} models={modelsOf(r.provider_id).map((m) => m.id)} onChange={(model) => change(role.role, { model })} />
                      )}
                    </div>
                  </td>
                  <td>
                    <div className="row" style={{ gap: 6 }}>
                      <select aria-label={`${label}: ${t("ai.fallback")}`} value={r.fallback_provider_id ?? ""} onChange={(e) => change(role.role, { fallback_provider_id: e.target.value || null })}>
                        <option value="">—</option>
                        {providers.map((p) => <option key={p.id} value={p.id}>{p.display_name}</option>)}
                      </select>
                      {r.fallback_provider_id && (
                        <ModelInput label={`${label}: ${t("ai.fallback")} ${t("ai.model")}`} value={r.fallback_model ?? ""} models={modelsOf(r.fallback_provider_id).map((m) => m.id)} onChange={(model) => change(role.role, { fallback_model: model })} />
                      )}
                    </div>
                  </td>
                  <td>
                    <select aria-label={`${label}: ${t("ai.policy")}`} value={r.fallback_policy} onChange={(e) => change(role.role, { fallback_policy: e.target.value as FallbackPolicy })}>
                      {POLICIES.map((p) => <option key={p} value={p}>{t(`ai.policies.${p}`)}</option>)}
                    </select>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** Free text with suggestions: a model id the list does not know yet can still be typed. */
function ModelInput({ label, value, models, onChange }: { label: string; value: string; models: string[]; onChange(value: string): void }) {
  const listId = `models-${label.replace(/[^a-z0-9]/gi, "")}`;
  return (
    <>
      <input aria-label={label} list={listId} value={value} maxLength={200} onChange={(e) => onChange(e.target.value)} />
      <datalist id={listId}>{models.map((m) => <option key={m} value={m} />)}</datalist>
    </>
  );
}

function BudgetPanel() {
  const { t } = useTranslation();
  const toast = useToast();
  const budget = useGlobalBudget();
  const usage = useUsage("month");
  const [value, setValue] = useState<string | null>(null);
  const save = useProviderMutation((v: number | null) => providerApi.saveBudget(v));
  const shown = value ?? budget.data?.monthly_budget_usd?.toString() ?? "";
  const global = usage.data?.budgets.find((b) => b.scope === "global");

  return (
    <section className="panel">
      <h2>{t("ai.spent")}</h2>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          const amount = parseMoney(shown);
          if (amount === undefined) return;
          save.mutateAsync(amount).then(() => {
            setValue(null);
            toast.show(t("app.saved"), "ok");
          }, toast.error);
        }}
      >
        <label className="field">
          <span>{t("ai.budgetGlobal")}</span>
          <input inputMode="decimal" placeholder={t("ai.noLimit")} value={shown} aria-invalid={parseMoney(shown) === undefined} onChange={(e) => setValue(e.target.value)} />
          {parseMoney(shown) === undefined && <span className="small warn" role="alert">{t("app.badMoney")}</span>}
        </label>
        <button type="submit" className="btn" style={{ alignSelf: "end" }} disabled={parseMoney(shown) === undefined}>{t("app.save")}</button>
      </form>
      <p className="small muted">{t("ai.spentIncludes")}</p>
      {global && <BudgetMeter budget={global} />}
      {usage.data?.items.length ? (
        <dl className="kv">
          {usage.data.items.map((row) => (
            <div key={row.key} style={{ display: "contents" }}>
              <dt>{row.key}</dt>
              <dd className="mono">
                {row.calls} · {row.tokens_in + row.tokens_out} tok · ${row.cost_usd.toFixed(4)}
                {row.cost_unknown_calls > 0 && <span className="warn"> · {t("ai.unknownPrice")}</span>}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
    </section>
  );
}

/** CG-1: a workspace with client data may only use the providers the owner allowed for it. */
function PiiPanel({ providers }: { providers: Provider[] }) {
  const { t } = useTranslation();
  const workspaces = useQuery({ queryKey: ["workspaces", "all"], queryFn: () => api<Page<Workspace>>("/workspaces?include_archived=true") });
  const pii = (workspaces.data?.items ?? []).filter((w) => w.contains_client_pii && !w.archived);
  if (!pii.length || !providers.length) return null;
  return (
    <section className="panel">
      <h2>{t("ai.piiTitle")}</h2>
      <p className="small muted">{t("ai.piiText")}</p>
      {pii.map((w) => <PiiWorkspace key={w.id} workspace={w} providers={providers} />)}
    </section>
  );
}

function PiiWorkspace({ workspace, providers }: { workspace: Workspace; providers: Provider[] }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const key = ["workspace-providers", workspace.id];
  const allowed = useQuery({ queryKey: key, queryFn: () => api<{ provider_ids: string[] }>(`/workspaces/${workspace.id}/providers`) });
  const ids = allowed.data?.provider_ids ?? [];
  const toggle = async (id: string, on: boolean) => {
    const next = on ? [...ids, id] : ids.filter((x) => x !== id);
    try {
      await api(`/workspaces/${workspace.id}/providers`, { method: "PUT", body: { provider_ids: next } });
      await queryClient.invalidateQueries({ queryKey: key });
    } catch (error) {
      toast.error(error);
    }
  };
  return (
    <div className="stack" style={{ gap: 4 }}>
      <p className="device__name"><span className="ws-switch__dot" style={{ background: workspace.color }} /> {workspace.name}</p>
      <div className="row">
        {providers.map((p) => (
          <label key={p.id} className="check">
            <input type="checkbox" checked={ids.includes(p.id)} disabled={allowed.isLoading} onChange={() => void toggle(p.id, !ids.includes(p.id))} />
            {p.display_name}
          </label>
        ))}
      </div>
    </div>
  );
}
