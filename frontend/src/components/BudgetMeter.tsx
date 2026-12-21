import { useTranslation } from "react-i18next";
import type { Budget } from "../api/types";
import { usd } from "../lib/format";

/** Spend against a limit; shared by the dashboard widget and the AI providers page. */
export function BudgetMeter({ budget }: { budget: Budget }) {
  const { t } = useTranslation();
  const percent = budget.ratio === null ? 0 : Math.min(100, Math.round(budget.ratio * 100));
  return (
    <div className="stack" style={{ gap: 4 }}>
      <div className={`meter meter--${budget.state}`} role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-label={t(`ai.states.${budget.state}`)}>
        <span style={{ width: `${percent}%` }} />
      </div>
      <span className="small muted">
        ${usd(budget.spent_usd)} {budget.limit_usd !== null ? `/ $${usd(budget.limit_usd)}` : `(${t("ai.noLimit")})`} · {t(`ai.states.${budget.state}`)}
      </span>
    </div>
  );
}
