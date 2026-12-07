import { useTranslation } from "react-i18next";
import { ApiError } from "../api/client";
import { useMemoryActions, useMemoryItem } from "../api/memory";
import type { MemoryCandidates } from "../api/types";
import { useToast } from "../components/Toasts";
import { MemoryBadge } from "../pages/MemoryPage";

/**
 * "Forget …" / "that's outdated" in the chat: the entries found are listed under the reply and
 * nothing changes until the owner presses a button on each one (MEMORY_ARCHITECTURE §9).
 */
export function MemoryCandidatesCard({ candidates }: { candidates: MemoryCandidates }) {
  const { t } = useTranslation();
  const forget = candidates.action === "forget";
  return (
    <section className="memory-card" aria-label={t(forget ? "memory.cardForget" : "memory.cardOutdated")}>
      <p className="memory-card__title">
        {candidates.ids.length ? t(forget ? "memory.cardForget" : "memory.cardOutdated") : t("memory.cardNothing")}
      </p>
      {candidates.ids.length > 0 && (
        <>
          <ul>
            {candidates.ids.map((id) => <Candidate key={id} id={id} forget={forget} />)}
          </ul>
          <p className="muted memory-card__done">{t("memory.cardHint")}</p>
        </>
      )}
    </section>
  );
}

function Candidate({ id, forget }: { id: string; forget: boolean }) {
  const { t } = useTranslation();
  const toast = useToast();
  const item = useMemoryItem(id);
  const actions = useMemoryActions();
  if (item.isLoading) return <li className="muted">{t("app.loading")}</li>;
  const gone = item.error instanceof ApiError && item.error.status === 404;
  if (gone || !item.data || item.data.status === "deleted" || item.data.status === "superseded") {
    return <li className="memory-card__done">— {t("memory.gone")}</li>;
  }
  const data = item.data;
  const done = !forget && data.status === "outdated";
  return (
    <li>
      <span className="memory-card__text">{data.content} <MemoryBadge item={data} /></span>
      {forget ? (
        <button
          type="button"
          className="btn btn--small btn--ghost-danger"
          disabled={actions.remove.isPending}
          onClick={() => actions.remove.mutate({ id }, { onSuccess: () => toast.show(t("memory.deleted"), "ok"), onError: toast.error })}
        >
          {t("app.delete")}
        </button>
      ) : done ? (
        <span className="memory-card__done">{t("memory.outdatedDone")}</span>
      ) : (
        <button
          type="button"
          className="btn btn--small"
          disabled={actions.status.isPending}
          onClick={() =>
            actions.status.mutate({ id, status: "outdated", via: "chat" }, { onSuccess: () => toast.show(t("memory.outdatedDone"), "ok"), onError: toast.error })
          }
        >
          ⏳ {t("memory.markOutdated")}
        </button>
      )}
    </li>
  );
}
