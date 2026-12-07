import { describe, expect, it } from "vitest";

import {
  convertCurrencyAmount,
  DEFAULT_EUR_USD_RATE,
  formatMoney,
} from "../formatters";

describe("currency conversion formatters", () => {
  it("converts between USD and EUR accurately using EUR/USD rate", () => {
    const toEur = convertCurrencyAmount(108.5, "USD", "EUR", 1.085);
    expect(toEur.currency).toBe("EUR");
    expect(toEur.amount).toBeCloseTo(100, 6);

    const toUsd = convertCurrencyAmount(100, "EUR", "USD", 1.085);
    expect(toUsd.currency).toBe("USD");
    expect(toUsd.amount).toBeCloseTo(108.5, 6);

    const same = convertCurrencyAmount(100, "EUR", "EUR", 1.085);
    expect(same.currency).toBe("EUR");
    expect(same.amount).toBe(100);
  });

  it("keeps non-USD/EUR currencies untouched and falls back on bad rates", () => {
    const chf = convertCurrencyAmount(50, "CHF", "EUR", 1.085);
    expect(chf.currency).toBe("CHF");
    expect(chf.amount).toBe(50);

    const badRate = convertCurrencyAmount(108.5, "USD", "EUR", 0);
    expect(badRate.amount).toBeCloseTo(108.5 / DEFAULT_EUR_USD_RATE, 6);

    const chfToEur = convertCurrencyAmount(9.35, "CHF", "EUR", 1.085, {
      EUR: 1.0,
      USD: 1.085,
      CHF: 0.935,
    });
    expect(chfToEur.currency).toBe("EUR");
    expect(chfToEur.amount).toBeCloseTo(10.0, 6);
  });

  it("formats converted money cleanly and renders dash on null", () => {
    expect(formatMoney(108.5, "USD", "EUR", 1.085)).toBe("EUR 100.00");
    expect(formatMoney(100, "EUR", "USD", 1.085)).toBe("USD 108.50");
    expect(formatMoney(null, "USD", "EUR", 1.085)).toBe("—");
  });
});
