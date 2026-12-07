import type { DisplayCurrency } from "./types";

export type RsiTone = "oversold" | "overbought" | "neutral";

export const DEFAULT_EUR_USD_RATE = 1.085;

export function convertCurrencyAmount(
  amount: number,
  fromCurrency: string,
  toCurrency: DisplayCurrency,
  eurUsdRate: number,
  ratesPerEur?: Readonly<Record<string, number>>,
): { amount: number; currency: string } {
  const safeRate =
    Number.isFinite(eurUsdRate) && eurUsdRate > 0 ? eurUsdRate : DEFAULT_EUR_USD_RATE;
  const normalizedFrom = fromCurrency.trim().toUpperCase();
  if (!Number.isFinite(amount)) {
    return { amount, currency: normalizedFrom || toCurrency };
  }
  if (normalizedFrom === toCurrency) {
    return { amount, currency: toCurrency };
  }

  let eurAmount: number | null = null;
  if (normalizedFrom === "EUR") {
    eurAmount = amount;
  } else if (normalizedFrom === "USD") {
    eurAmount = amount / safeRate;
  } else if (ratesPerEur) {
    const perEur = ratesPerEur[normalizedFrom];
    if (typeof perEur === "number" && Number.isFinite(perEur) && perEur > 0) {
      eurAmount = amount / perEur;
    }
  }

  if (eurAmount === null) {
    return { amount, currency: normalizedFrom || fromCurrency };
  }
  return toCurrency === "EUR"
    ? { amount: eurAmount, currency: "EUR" }
    : { amount: eurAmount * safeRate, currency: "USD" };
}

export function formatMoney(
  val: number | null,
  fromCurrency: string,
  toCurrency: DisplayCurrency,
  eurUsdRate: number,
  ratesPerEur?: Readonly<Record<string, number>>,
): string {
  if (val === null || !Number.isFinite(val)) {
    return "—";
  }
  const converted = convertCurrencyAmount(val, fromCurrency, toCurrency, eurUsdRate, ratesPerEur);
  return `${converted.currency} ${converted.amount.toFixed(2)}`;
}

export function formatNum(val: number | null, prefix = "", suffix = ""): string {
  if (val === null || !Number.isFinite(val)) {
    return "—";
  }
  return `${prefix}${val.toFixed(2)}${suffix}`;
}

export function computeUpsidePct(price: number, target: number | null): number | null {
  if (target === null || !Number.isFinite(price) || !Number.isFinite(target) || price <= 0) {
    return null;
  }
  return Math.round(((target - price) / price) * 10000) / 100;
}

export function rsiBadgeTone(rsi: number | null): RsiTone {
  if (rsi === null || !Number.isFinite(rsi)) {
    return "neutral";
  }
  if (rsi < 30) {
    return "oversold";
  }
  if (rsi > 70) {
    return "overbought";
  }
  return "neutral";
}
