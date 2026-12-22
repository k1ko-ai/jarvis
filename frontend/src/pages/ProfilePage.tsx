/**
 * Settings → Профиль (L-2, D-66): «Владелец» and «DREAMS», the size counter, versions and rollback,
 * «Заполнить анкетой». The server checks every field: a password, key, PIN, passport or card number
 * is refused with the field and the reason, and nothing is saved.
 */
import { useState, type ChangeEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  FIELDS, LONG_FIELDS, refusalOf, useInterview, useProfiles, useRollback, useSaveProfile, useVersions,
  type ProfileData, type ProfileName, type Refusal,
} from "../api/profile";
import { useToast } from "../components/Toasts";
import { useFormatDate } from "../lib/format";

const TABS: ProfileName[] = ["owner", "dreams"];

/** «похоже на пароль» / «длиннее 100 знаков» for a refused field. */
export function refusalText(refusal: Refusal, t: (key: string, values?: Record<string, unknown>) => string): string {
  if (refusal.limit !== undefined) {
    return refusal.field === "total"
      ? t("profile.tooLongTotal", { limit: refusal.limit, used: refusal.used })
      : t("profile.tooLong", { limit: refusal.limit, used: refusal.used });
  }
  return t("profile.refused", { reason: t(`profile.reasons.${refusal.reason ?? "secret"}`) });
}

export default function ProfilePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const tab: ProfileName = params.get("tab") === "dreams" ? "dreams" : "owner";
  const profiles = useProfiles();
  const interview = useInterview();
  const data = profiles.data;

  const openInterview = () =>
    interview.mutate({ step: "start" }, { onSuccess: () => navigate("/settings/profile/interview"), onError: toast.error });

  return (
    <div className="page" data-testid="profile-page">
      <p className="small"><Link className="link" to="/settings">← {t("settings.title")}</Link></p>
      <h1 className="page__title">{t("profile.title")}</h1>
      <p className="small muted" data-testid="profile-note">{t("profile.note")}</p>
      {profiles.isLoading && <p className="muted">{t("app.loading")}</p>}
      {profiles.isError && <p className="form-error">{t("app.error")}</p>}
      {data && (
        <>
          <section className="panel">
            <div className="page__head">
              <p className="small" data-testid="profile-draft">
                {data.interview.status === "none" ? t("profile.interviewShort") : t("profile.draftWaiting")}
              </p>
              <button type="button" className="btn btn--primary" disabled={interview.isPending} onClick={openInterview} data-testid="profile-interview">
                {data.interview.status === "none" ? t("profile.fillByInterview") : t("profile.continueInterview")}
              </button>
            </div>
          </section>
          <div className="chips" role="tablist" aria-label={t("profile.title")}>
            {TABS.map((v) => (
              <button key={v} type="button" role="tab" aria-selected={tab === v} className="chip"
                onClick={() => setParams(v === "owner" ? {} : { tab: v })}>
                {t(`profile.tabs.${v}`)}
              </button>
            ))}
          </div>
          <ProfileForm key={`${tab}-${data[tab].version ?? 0}`} profile={tab} data={data[tab]} timezone={data.timezone} />
          <History profile={tab} />
        </>
      )}
    </div>
  );
}

function ProfileForm({ profile, data, timezone }: { profile: ProfileName; data: ProfileData; timezone: string }) {
  const { t } = useTranslation();
  const toast = useToast();
  const save = useSaveProfile();
  const [values, setValues] = useState<Record<string, string>>(data.fields);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const used = Object.values(values).reduce((sum, v) => sum + v.trim().length, 0);

  const submit = () => {
    setRefusal(null);
    save.mutate(
      { profile, fields: values },
      {
        onSuccess: (result) => toast.show(result.saved ? t("profile.saved", { version: result.version }) : t("profile.unchanged"), "ok"),
        onError: (error) => {
          const found = refusalOf(error);
          if (found) setRefusal(found);
          else toast.error(error);
        },
      },
    );
  };

  return (
    <section className="panel" aria-labelledby={`profile-${profile}`}>
      <div className="page__head">
        <h2 id={`profile-${profile}`}>{t(`profile.tabs.${profile}`)}</h2>
        <span className="tag tag--quiet" data-testid="profile-version">
          {data.version ? t("profile.version", { version: data.version }) : t("profile.notSaved")}
        </span>
      </div>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        {FIELDS[profile].map((key) => {
          const bad = refusal && refusal.field === key ? refusal : null;
          const common = {
            name: key,
            value: values[key] ?? "",
            placeholder: t(`profile.fields.${key}.hint`),
            "aria-invalid": bad ? true : undefined,
            onChange: (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setValues({ ...values, [key]: e.target.value }),
          };
          return (
            <label key={key} className="field">
              <span>{t(`profile.fields.${key}.label`)}</span>
              {LONG_FIELDS.has(key) ? <textarea rows={3} {...common} /> : <input {...common} />}
              {bad && <span className="form-error" data-testid="profile-refusal">{refusalText(bad, t)}</span>}
            </label>
          );
        })}
        {profile === "owner" && (
          <p className="small muted">
            {t("profile.timezone", { zone: timezone })} <Link className="link" to="/settings">{t("profile.timezoneLink")}</Link>
          </p>
        )}
        {refusal?.field === "total" && <p className="form-error" data-testid="profile-refusal">{refusalText(refusal, t)}</p>}
        <p className={used > data.total_limit ? "small danger" : "small muted"} data-testid="profile-counter">
          {t("profile.counter", { used, limit: data.total_limit })}
        </p>
        <div><button type="submit" className="btn btn--primary" disabled={save.isPending}>{t("app.save")}</button></div>
      </form>
    </section>
  );
}

function History({ profile }: { profile: ProfileName }) {
  const { t } = useTranslation();
  const formatDate = useFormatDate();
  const toast = useToast();
  const versions = useVersions(profile);
  const rollback = useRollback();
  const items = versions.data?.items ?? [];
  if (!items.length) return null;

  const source = (value: string) => {
    const back = /^rollback:(\d+)$/.exec(value);
    return back ? t("profile.sources.rollback", { version: back[1] }) : t(`profile.sources.${value}`, { defaultValue: value });
  };
  const restore = (version: number) =>
    rollback.mutate(
      { profile, version },
      {
        onSuccess: (data) => toast.show(t("profile.restored", { version, now: data.version }), "ok"),
        onError: (error) => {
          const found = refusalOf(error);
          toast.show(found ? refusalText(found, t) : String(error), "error");
        },
      },
    );

  return (
    <section className="panel" aria-labelledby={`history-${profile}`}>
      <h2 id={`history-${profile}`}>{t("profile.history")}</h2>
      <ul className="mini-list profile-history" data-testid="profile-history">
        {items.map((item) => (
          <li key={item.version}>
            <span className="mini-list__title">
              {t("profile.version", { version: item.version })} · {source(item.source)}
              {item.status === "active" && <span className="tag">{t("profile.inUse")}</span>}
            </span>
            <span className="mini-list__meta">
              <span className="mono">{formatDate(item.created_at)}</span>
              {item.changed_fields.length > 0 && ` · ${item.changed_fields.map((f) => t(`profile.fields.${f}.label`)).join(", ")}`}
            </span>
            {item.status !== "active" && (
              <button type="button" className="btn btn--small" disabled={rollback.isPending} onClick={() => restore(item.version)}>
                {t("profile.restore")}
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
