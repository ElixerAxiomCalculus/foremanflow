import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";
import { readEvents, type RunEvent, splitEvents, StreamError } from "@/api/events";

const recorded = readFileSync(new URL("../fixtures/events.txt", import.meta.url));
const whole = splitEvents(recorded.toString("utf8")).events;

/** Answers each request with the next body, cut into small pieces. */
function serve(...bodies: { data: Uint8Array; size: number; breaks?: boolean }[]) {
  const asked: (string | null)[] = [];
  vi.stubGlobal("fetch", async (_url: string, options: RequestInit) => {
    asked.push(new Headers(options.headers).get("Last-Event-ID"));
    const { data, size, breaks } = bodies.shift()!;
    let at = 0;
    const body = new ReadableStream<Uint8Array>({
      pull(control) {
        if (at < data.length) control.enqueue(data.subarray(at, (at += size)));
        else if (breaks) control.error(new TypeError("network error"));
        else control.close();
      },
    });
    return new Response(body, { status: 200 });
  });
  return asked;
}

async function collect(extra = {}) {
  const got: RunEvent[] = [];
  await readEvents({ send: (path, init) => fetch(`http://x${path}`, init), runId: "r", wait: 0, onEvent: (e) => got.push(e), ...extra });
  return got;
}
afterEach(() => vi.unstubAllGlobals());

describe("event reader", () => {
  it.each([1, 7, 997, 1 << 20])("reads a stream cut into pieces of %i bytes", async (size) => {
    serve({ data: recorded, size });
    const got = await collect();
    expect(got).toHaveLength(whole.length);
    expect(got.at(-1)).toMatchObject({ kind: "end", status: "finished" });
  });

  it("goes on after a break without losing or repeating an event", async () => {
    // The second answer starts again from the first event, so most of it is a repeat.
    const asked = serve({ data: recorded.subarray(0, 9000), size: 500, breaks: true }, { data: recorded, size: 4000 });
    const got = await collect();
    expect(asked[0]).toBeNull();
    expect(Number(asked[1])).toBeGreaterThan(0);
    expect(got.map((e) => JSON.stringify(e))).toEqual(whole.map((e) => JSON.stringify({ ...JSON.parse(e.data), kind: e.type })));
  });

  it("goes on when the server closes the stream before the end", async () => {
    const asked = serve({ data: recorded.subarray(0, 5000), size: 800 }, { data: recorded, size: 4000 });
    expect(await collect()).toHaveLength(whole.length);
    expect(asked).toHaveLength(2);
  });

  it("ignores signs of life", () => {
    expect(splitEvents(": ping - 2026\r\n\r\nid: 3\r\nevent: end\r\ndata: {}\r\n\r\nid: 4").events).toHaveLength(1);
  });

  it("stops at an answer that is an error", async () => {
    const body = { code: "unauthorised", message: "a valid bearer token is required" };
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify(body), { status: 401 }));
    await expect(collect()).rejects.toMatchObject({ status: 401, code: "unauthorised" } satisfies Partial<StreamError>);
  });

  it("ends quietly when the page is left", async () => {
    const stop = new AbortController();
    stop.abort();
    expect(await collect({ signal: stop.signal })).toEqual([]);
  });
});
