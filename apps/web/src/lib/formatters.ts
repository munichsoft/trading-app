export type RsiTone = "oversold" | "overbought" | "neutral";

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
