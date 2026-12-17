/**
 * A dollar amount typed by the owner (F-30): «0,90» and «0.90» both mean 0.9, whatever the
 * keyboard's separator. Empty text → null; anything else that is not a plain amount → undefined,
 * so the form shows an error instead of dropping a character or saving something else.
 */
export function parseMoney(text: string): number | null | undefined {
  const value = text.trim().replace(",", ".");
  if (value === "") return null;
  return /^(\d+\.?\d*|\.\d+)$/.test(value) ? Number(value) : undefined;
}
