import { money, signed } from "./format";

export type BalanceAccount = {
  cash?: string | null;
  equity?: string | null;
  today_pnl?: string | null;
  gross_exposure?: string | null;
  balances_live?: boolean;
  balances_source?: string | null;
};

/** Real broker balances only — never seeded/local placeholder dollars. */
export function hasLiveBalances(account: BalanceAccount | null | undefined): boolean {
  return Boolean(account?.balances_live && account.balances_source === "alpaca");
}

export function equityLabel(account: BalanceAccount | null | undefined): string {
  return hasLiveBalances(account) ? money(account!.equity ?? "") : "—";
}

export function cashLabel(account: BalanceAccount | null | undefined): string {
  return hasLiveBalances(account) ? money(account!.cash ?? "") : "—";
}

export function pnlLabel(account: BalanceAccount | null | undefined): string {
  return hasLiveBalances(account) ? signed(account!.today_pnl ?? "") : "—";
}

export function exposureLabel(account: BalanceAccount | null | undefined): string {
  return hasLiveBalances(account) ? money(account!.gross_exposure ?? "0") : "—";
}

export function connectHint(account: BalanceAccount | null | undefined): string {
  return hasLiveBalances(account) ? "" : "Connect broker";
}
