/** Suggested US tickers for the typeahead — any ticker can still be typed. */
export const SUGGESTED_SYMBOLS = [
  "AAPL",
  "MSFT",
  "NVDA",
  "TSLA",
  "AMZN",
  "META",
  "GOOGL",
  "SPY",
  "QQQ",
  "IWM",
  "GLD",
  "GDX",
] as const;

/** @deprecated use SUGGESTED_SYMBOLS — kept for older imports */
export const DESK_SYMBOLS = SUGGESTED_SYMBOLS;

export type DeskSymbol = (typeof SUGGESTED_SYMBOLS)[number];

/** No SPY-only default — pages start blank until the user picks or types a ticker. */
export const DEFAULT_SYMBOL = "";

export function normalizeSymbol(value: string | null | undefined, fallback: string = ""): string {
  const next = (value || "")
    .trim()
    .toUpperCase()
    .replace(/[^A-Z0-9.\-]/g, "")
    .slice(0, 12);
  return next || fallback;
}

export function isDeskSymbol(value: string): boolean {
  return (SUGGESTED_SYMBOLS as readonly string[]).includes(value);
}
