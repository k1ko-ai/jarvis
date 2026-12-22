/**
 * «Анкета профиля» (L-2 plan §3.1, D-66): one question per field, no model. A refused answer is not
 * kept anywhere: the field is cleared and the same question is asked again. At the end the draft card
 * «Подтвердить / Исправить / Отменить»; nothing is used by JARVIS before «Подтвердить».
 */
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import {
  FIELDS, refusalOf, useInterview, useProfiles, type InterviewState, type InterviewStep, type ProfileName,
} from "../api/profile";
import { useToast } from "../components/Toasts";
import { refusalText } from "./ProfilePage";

const ORDER: [ProfileName, string][] = (["owner", "dreams"] as ProfileName[]).flatMap((p) => FIELDS[p].map((f) => [p, f] as [ProfileName, string]));

export default function ProfileInterview() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const toast = useToast();
  const profiles = useProfiles();
  const interview = useInterview();
  const state: InterviewState | undefined = profiles.data?.interview;
  const [refused, setRefused] = useState<{ text: string; tries: number } | null>(null);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const step = state?.step ?? 0;

  const go = (which: InterviewStep, text?: string, after?: () => void) =>
    interview.mutate(
      { step: which, text },
      {
        onSuccess: () => { setRefused(null); setConfirmError(null); after?.(); },
        onError: (error) => {
          const found = refusalOf(error);
          if (!found) return toast.error(error);
          // a length refusal says what to shorten; «Напишите без этого» is only for data that cannot be kept
          const why = refusalText(found, t);
          const text = found.limit !== undefined ? why : t("profile.interviewRefused", { why });
          // «Подтвердить» refused: the reason stays on the draft card, next to the button
          if (which === "confirm") return setConfirmError(`${t(`profile.tabs.${found.profile}`)}: ${text}`);
          // the refused answer is not kept, not even in the field (a new field is drawn)
          setRefused((was) => ({ text, tries: (was?.tries ?? 0) + 1 }));
        },
      },
    );

  if (profiles.isLoading) return <div className="page"><p className="muted">{t("app.loading")}</p></div>;
  if (!state || state.status === "none") {
    return (
      <div className="page" data-testid="interview-page">
        <p className="small"><Link className="link" to="/settings/profile">← {t("profile.title")}</Link></p>
        <h1 className="page__title">{t("profile.interviewTitle")}</h1>
        <p className="muted">{t("profile.interviewShort")}</p>
        <button type="button" className="btn btn--primary" onClick={() => go("start")}>{t("profile.fillByInterview")}</button>
      </div>
    );
  }

  const answers = state.answers ?? { owner: {}, dreams: {} };
  const done = ORDER.slice(0, Math.min(step, ORDER.length));

  return (
    <div className="page" data-testid="interview-page">
      <p className="small"><Link className="link" to="/settings/profile">← {t("profile.title")}</Link></p>
      <h1 className="page__title">{t("profile.interviewTitle")}</h1>
      <div className="stack chat-thread__messages" data-testid="interview-thread">
        {done.map(([profile, field]) => (
          <div key={`${profile}.${field}`} className="stack">
            <div className="msg"><div className="msg__bubble"><span className="msg__text">{t(`profile.fields.${field}.question`)}</span></div></div>
            <div className="msg msg--user">
              <div className="msg__bubble"><span className="msg__text">{answers[profile][field] ?? t("profile.skipped")}</span></div>
            </div>
          </div>
        ))}
        {refused && (
          <div className="msg msg--error" data-testid="interview-refused">
            <div className="msg__bubble"><span className="msg__text">{refused.text}</span></div>
          </div>
        )}
        {state.status === "asking" && state.field && (
          <div className="msg" data-testid="interview-question">
            <div className="msg__bubble">
              <span className="msg__meta">{t("profile.step", { step: step + 1, total: state.total })} · {t(`profile.tabs.${state.profile}`)}</span>
              <span className="msg__text">{t(`profile.fields.${state.field}.question`)}</span>
              <span className="msg__meta">{t(`profile.fields.${state.field}.hint`)}</span>
            </div>
          </div>
        )}
      </div>
      {state.status === "asking" && (
        <AnswerForm key={`${step}-${refused?.tries ?? 0}`} initial={refused ? "" : state.value ?? ""} busy={interview.isPending}
          first={step === 0} onStep={(which, text) => go(which, text)} />
      )}
      {state.status === "review" && (
        <section className="panel" data-testid="interview-draft">
          <h2>{t("profile.draftTitle")}</h2>
          <p className="small muted">{t("profile.draftNote")}</p>
          {(["owner", "dreams"] as ProfileName[]).map((profile) => (
            <div key={profile} className="stack">
              <h3>{t(`profile.tabs.${profile}`)}</h3>
              {state.used && state.limits && (
                <p className={`small ${state.used[profile] > state.limits[profile] ? "warn" : "muted"}`} data-testid={`interview-used-${profile}`}>
                  {t("profile.counter", { used: state.used[profile], limit: state.limits[profile] })}
                </p>
              )}
              <dl className="kv small profile-draft">
                {Object.keys(answers[profile]).length === 0 && (<><dt>—</dt><dd>{t("profile.noAnswers")}</dd></>)}
                {FIELDS[profile].filter((f) => answers[profile][f]).map((f) => (
                  <div key={f} style={{ display: "contents" }}>
                    <dt>{t(`profile.fields.${f}.label`)}</dt><dd>{answers[profile][f]}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
          {confirmError && <p className="warn" role="alert" data-testid="interview-confirm-error">{confirmError}</p>}
          <div className="row">
            <button type="button" className="btn btn--primary" disabled={interview.isPending}
              onClick={() => go("confirm", undefined, () => { toast.show(t("profile.confirmed"), "ok"); navigate("/settings/profile"); })}>
              {t("profile.confirm")}
            </button>
            <button type="button" className="btn" disabled={interview.isPending} onClick={() => go("edit")}>{t("profile.edit")}</button>
            <button type="button" className="btn btn--ghost" disabled={interview.isPending}
              onClick={() => go("discard", undefined, () => { toast.show(t("profile.discarded"), "ok"); navigate("/settings/profile"); })}>
              {t("profile.discard")}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}

interface AnswerFormProps { initial: string; busy: boolean; first: boolean; onStep(which: InterviewStep, text?: string): void }

/** The answer field of one question; drawn anew for each question, so it starts with that question's answer. */
function AnswerForm({ initial, busy, first, onStep }: AnswerFormProps) {
  const { t } = useTranslation();
  const [text, setText] = useState(initial);
  const submit = (event: FormEvent) => { event.preventDefault(); onStep("answer", text); };
  return (
    <form className="stack" onSubmit={submit}>
      <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} aria-label={t("profile.answer")} data-testid="interview-answer" />
      <div className="row">
        <button type="submit" className="btn btn--primary" disabled={busy}>{t("profile.send")}</button>
        <button type="button" className="btn" disabled={busy} onClick={() => onStep("skip")}>{t("profile.skip")}</button>
        <button type="button" className="btn" disabled={busy || first} onClick={() => onStep("back")}>{t("profile.back")}</button>
        <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => onStep("finish")}>{t("profile.finish")}</button>
      </div>
    </form>
  );
}
