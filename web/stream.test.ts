import { afterEach, expect, test, vi } from "vitest";
import { append, type Sample } from "./main";
import { connectStream } from "./stream";

class Socket {
  static instances: Socket[] = [];
  onopen?: () => void;
  onmessage?: (event: { data: string }) => void;
  onclose?: (event: { code: number }) => void;
  send = vi.fn();
  close = vi.fn(() => this.onclose?.({ code: 1000 }));
  constructor(public url: string) {
    Socket.instances.push(this);
  }
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  Socket.instances = [];
});

test("reconnects after a delay and ignores replayed samples", () => {
  vi.useFakeTimers();
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("location", { protocol: "https:", host: "example.invalid" });
  vi.stubGlobal("WebSocket", Socket);
  const statuses: string[] = [];
  const gap = vi.fn();
  let rows: Sample[] = [];
  const stop = connectStream(
    "host1",
    "token",
    (row) => {
      rows = append(rows, row);
    },
    (status) => statuses.push(status),
    gap,
  );
  const first = Socket.instances[0];
  expect(first.url).toBe("wss://example.invalid/api/live/host1?gap_notice=true");
  first.onopen?.();
  expect(first.send).toHaveBeenCalledWith("token");
  first.onmessage?.({ data: JSON.stringify({ id: 1 }) });
  first.onclose?.({ code: 1006 });
  expect(statuses).toEqual(["Live", "Reconnecting"]);
  vi.advanceTimersByTime(2999);
  expect(Socket.instances).toHaveLength(1);
  vi.advanceTimersByTime(1);
  const second = Socket.instances[1];
  expect(second.url).toBe("wss://example.invalid/api/live/host1?gap_notice=true&after=1");
  second.onopen?.();
  expect(second.send).toHaveBeenCalledWith("token");
  second.onmessage?.({ data: JSON.stringify({ type: "retention_gap", through: 1 }) });
  expect(gap).toHaveBeenCalledOnce();
  second.onmessage?.({ data: JSON.stringify({ id: 1 }) });
  second.onmessage?.({ data: JSON.stringify({ id: 2 }) });
  expect(rows.map((row) => row.id)).toEqual([1, 2]);
  expect(statuses.at(-1)).toBe("Live");
  stop();
  vi.advanceTimersByTime(3000);
  expect(Socket.instances).toHaveLength(2);
});

test("access denial does not reconnect", () => {
  vi.useFakeTimers();
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("location", { protocol: "http:", host: "localhost" });
  vi.stubGlobal("WebSocket", Socket);
  const statuses: string[] = [];
  const stop = connectStream(
    "host1",
    "token",
    () => {},
    (s) => statuses.push(s),
  );
  Socket.instances[0].onclose?.({ code: 1008 });
  expect(statuses).toEqual(["Access denied"]);
  vi.advanceTimersByTime(3000);
  expect(Socket.instances).toHaveLength(1);
  stop();
});
