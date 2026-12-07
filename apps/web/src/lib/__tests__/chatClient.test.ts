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
