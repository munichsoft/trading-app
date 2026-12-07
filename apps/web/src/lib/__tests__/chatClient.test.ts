import { describe, expect, it } from "vitest";

import { parseSseLines, streamChatTurn } from "../chatClient";
import type { StreamEvent } from "../types";

describe("parseSseLines", () => {
  it("parses valid SSE data lines into typed StreamEvent discriminated unions and ignores invalid lines", () => {
    const raw = [
      "event: status",
      'data: {"type":"status","message":"Reasoning with Gemini..."}',
      "",
      "event: widget",
      'data: {"type":"widget","widget":{"kind":"stock_metrics","metrics":{"ticker":"NVDA","name":"Nvidia","currency":"USD","price":140,"pe_forward":30,"pe_trailing":45,"peg":1.1,"target_mean":175,"target_high":200,"target_low":120,"recommendation":"BUY","next_earnings_date":"2026-05-20","rsi_14":58,"sma_50":135,"sma_200":120,"high_52w":150,"low_52w":90,"trend":"Strong Bullish","trend_code":"strong_bullish"}}}',
      "",
      'data: {"type":"token","text":"Nvidia looks strong."}',
      'data: {"type":"tool_result","tool":"sc_search_securities","ok":false,"error":"Missing portfolio_id"}',
      "data: {bad-json",
      'data: {"type":"done"}',
      "",
    ].join("\n");

    const parsed = parseSseLines(raw);
    expect(parsed).toHaveLength(5);
    expect(parsed[0]).toEqual({ type: "status", message: "Reasoning with Gemini..." });
    expect(parsed[1]?.type).toBe("widget");
    expect(parsed[2]).toEqual({ type: "token", text: "Nvidia looks strong." });
    expect(parsed[3]).toEqual({
      type: "tool_result",
      tool: "sc_search_securities",
      ok: false,
      error: "Missing portfolio_id",
    });
    expect(parsed[4]).toEqual({ type: "done" });
  });
});

describe("streamChatTurn", () => {
  it("streams chunked SSE frames across split network buffers without losing events", async () => {
    const encoder = new TextEncoder();
    const chunks = [
      'event: status\ndata: {"type":"status","message":"Thinking"}\n\nevent: to',
      'ken\ndata: {"type":"token","text":"Hello "}\n\ndata: {"type":"token","text":"world"}\n\ndata: {"type":"done"}\n\n',
    ];

    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const c of chunks) {
          controller.enqueue(encoder.encode(c));
        }
        controller.close();
      },
    });

    const fakeFetch: typeof fetch = async () =>
      new Response(stream, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });

    const received: StreamEvent[] = [];
    for await (const ev of streamChatTurn({
      messages: [{ role: "user", content: "Hi" }],
      deepDebate: false,
      fetchImpl: fakeFetch,
    })) {
      received.push(ev);
    }

    expect(received).toEqual([
      { type: "status", message: "Thinking" },
      { type: "token", text: "Hello " },
      { type: "token", text: "world" },
      { type: "done" },
    ]);
  });

  it("emits a typed error event when HTTP response fails", async () => {
    const fakeFetch: typeof fetch = async () => new Response("Server unavailable", { status: 503 });

    const received: StreamEvent[] = [];
    for await (const ev of streamChatTurn({
      messages: [{ role: "user", content: "Hi" }],
      deepDebate: false,
      fetchImpl: fakeFetch,
    })) {
      received.push(ev);
    }

    expect(received).toEqual([
      { type: "error", code: "http_503", message: "Request failed (HTTP 503): Server unavailable" },
    ]);
  });

  it("emits a typed error event when stream reader throws mid-stream", async () => {
    const encoder = new TextEncoder();
    let reads = 0;
    const stream = new ReadableStream<Uint8Array>({
      pull(controller) {
        reads += 1;
        if (reads === 1) {
          controller.enqueue(encoder.encode('data: {"type":"token","text":"Partial"}\n\n'));
          return;
        }
        controller.error(new Error("Connection reset"));
      },
    });

    const fakeFetch: typeof fetch = async () =>
      new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } });

    const received: StreamEvent[] = [];
    for await (const ev of streamChatTurn({
      messages: [{ role: "user", content: "Hi" }],
      deepDebate: false,
      fetchImpl: fakeFetch,
    })) {
      received.push(ev);
    }

    expect(received).toEqual([
      { type: "token", text: "Partial" },
      { type: "error", code: "stream_error", message: "Connection reset" },
    ]);
  });
});

describe("logoutScalable", () => {
  it("returns ok=true when backend responds with { ok: true } and errors otherwise", async () => {
    const { logoutScalable } = await import("../chatClient");
    const okFetch: typeof fetch = async () =>
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    const badFetch: typeof fetch = async () =>
      new Response(JSON.stringify({ ok: false }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });

    expect(await logoutScalable(okFetch)).toEqual({ ok: true, data: true });
    const badRes = await logoutScalable(badFetch);
    expect(badRes.ok).toBe(false);
  });
});

describe("watchlist, search, and news client helpers", () => {
  it("parses searchStocks, addWatchlistTicker, and fetchWatchlistNews payloads strictly", async () => {
    const { addWatchlistTicker, fetchFxRate, fetchWatchlistNews, searchStocks } = await import(
      "../chatClient"
    );

    const searchFetch: typeof fetch = async () =>
      new Response(
        JSON.stringify({
          items: [
            { symbol: "MU", name: "Micron Technology, Inc.", exchange: "NASDAQ", quote_type: "EQUITY", sector: "Tech" },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    const sRes = await searchStocks("Micron", searchFetch);
    expect(sRes.ok).toBe(true);
    if (sRes.ok) {
      expect(sRes.data[0]?.symbol).toBe("MU");
    }

    const addFetch: typeof fetch = async () =>
      new Response(
        JSON.stringify({
          item: { ticker: "MU", name: "Micron", exchange: "NASDAQ", isin: "US5951121038", currency: "USD", price: 120, change_pct: 2.5 },
          scalable_synced: true,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    const aRes = await addWatchlistTicker({ ticker: "MU", name: "Micron" }, addFetch);
    expect(aRes.ok).toBe(true);
    if (aRes.ok) {
      expect(aRes.data.scalable_synced).toBe(true);
      expect(aRes.data.item.price).toBe(120);
    }

    const newsFetch: typeof fetch = async () =>
      new Response(
        JSON.stringify({
          items: [
            {
              id: "n1",
              tickers: ["MU"],
              title: "MU Beats Earnings",
              summary: "Guidance up.",
              publisher: "Reuters",
              published_at: "2026-12-07T10:00:00Z",
              url: "https://example.com/n1",
              importance: "important",
              category_tag: "Earnings",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    const nRes = await fetchWatchlistNews(["MU"], newsFetch);
    expect(nRes.ok).toBe(true);
    if (nRes.ok) {
      expect(nRes.data[0]?.importance).toBe("important");
    }

    let seenBody = "";
    const fxFetch: typeof fetch = async () =>
      new Response(JSON.stringify({ eur_usd: 1.092 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    const fxRes = await fetchFxRate(fxFetch);
    expect(fxRes.ok).toBe(true);
    if (fxRes.ok) {
      expect(fxRes.data.eur_usd).toBe(1.092);
    }

    const currencyChatFetch: typeof fetch = async (_url, init) => {
      seenBody = typeof init?.body === "string" ? init.body : "";
      return new Response('data: {"type":"done"}\n\n', {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });
    };
    const events: string[] = [];
    for await (const ev of streamChatTurn({
      messages: [{ role: "user", content: "Hi" }],
      deepDebate: false,
      preferredCurrency: "EUR",
      fetchImpl: currencyChatFetch,
    })) {
      events.push(ev.type);
    }
    expect(events).toEqual(["done"]);
    expect(seenBody).toContain('"preferred_currency":"EUR"');
  });

  it("handles startManualScalableAuth and completeManualScalableAuth payloads strictly", async () => {
    const { startManualScalableAuth, completeManualScalableAuth } = await import("../chatClient");

    const startFetch: typeof fetch = async () =>
      new Response(
        JSON.stringify({
          authorize_url: "https://mcp.scalable.capital/authorize?state=s1",
          redirect_uri: "http://localhost:34917/callback",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    const sRes = await startManualScalableAuth(startFetch);
    expect(sRes.ok).toBe(true);
    if (sRes.ok) {
      expect(sRes.data.authorize_url).toContain("mcp.scalable.capital/authorize");
      expect(sRes.data.redirect_uri).toBe("http://localhost:34917/callback");
    }

    const completeFetch: typeof fetch = async () =>
      new Response(JSON.stringify({ connected: true, expires_at: 1999999999 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    const cRes = await completeManualScalableAuth(
      "http://localhost:34917/callback?code=c1&state=s1",
      completeFetch,
    );
    expect(cRes.ok).toBe(true);
    if (cRes.ok) {
      expect(cRes.data.connected).toBe(true);
      expect(cRes.data.expires_at).toBe(1999999999);
    }

    const errFetch: typeof fetch = async () =>
      new Response(JSON.stringify({ detail: "OAuth state expired or invalid." }), {
        status: 400,
        headers: { "Content-Type": "application/json" },
      });
    const errRes = await completeManualScalableAuth(
      "http://localhost:34917/callback?code=c1&state=expired",
      errFetch,
    );
    expect(errRes).toEqual({ ok: false, error: "OAuth state expired or invalid." });
  });
});
