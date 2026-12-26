/** A sum that never breaks across lines («2 834,96 USD» stays whole on a narrow iPhone screen). */
import { formatMoney } from "../../api/crm";

export function Money({ minor, currency }: { minor: number; currency: string }) {
  return <span className="money-amount">{formatMoney(minor, currency)}</span>;
}
