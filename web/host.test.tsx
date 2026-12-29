import { act, create, type ReactTestRenderer } from "react-test-renderer";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./main";

class Socket {
  static instances: Socket[] = [];
  onmessage?: (event: { data: string }) => void;
  close = vi.fn();
  constructor(public url: string) {
    Socket.instances.push(this);
  }
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  Socket.instances = [];
});

test("empty host waits for data and switching hosts clears the old sample", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("location", { protocol: "http:", host: "localhost" });
  vi.stubGlobal("WebSocket", Socket);
  vi.stubGlobal(
    "FormData",
    class {
      get() {
        return "token";
      }
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => ["a", "b"] })),
  );
  let tree!: ReactTestRenderer;
  await act(async () => {
    tree = create(<App />);
  });
  await act(async () => {
    await tree.root.findByType("form").props.onSubmit({
      preventDefault() {},
      currentTarget: {},
    });
  });
  expect(JSON.stringify(tree.toJSON())).toContain(
    "Waiting for the first sample",
  );
  expect(JSON.stringify(tree.toJSON())).toContain("Connecting");
  expect(Socket.instances[0].url).toContain("/api/live/a");
  await act(async () => {
    Socket.instances[0].onmessage?.({
      data: JSON.stringify({
        id: 1,
        ts: new Date().toISOString(),
        cpu: 42,
        ram: 1,
        swap: 0,
        disk: 2,
        rx: 0,
        tx: 0,
        services: null,
        processes: [],
      }),
    });
  });
  expect(JSON.stringify(tree.toJSON())).toContain('"42.0"');
  await act(async () => {
    Socket.instances[0].onmessage?.({
      data: JSON.stringify({ type: "retention_gap", through: 2 }),
    });
  });
  expect(JSON.stringify(tree.toJSON())).toContain("Some samples were removed");
  await act(async () => {
    tree.root.findByType("select").props.onChange({ target: { value: "b" } });
  });
  expect(Socket.instances[0].close).toHaveBeenCalledOnce();
  expect(Socket.instances[1].url).toContain("/api/live/b");
  expect(JSON.stringify(tree.toJSON())).toContain(
    "Waiting for the first sample",
  );
  expect(JSON.stringify(tree.toJSON())).not.toContain('"42.0"');
  await act(async () => {
    tree.unmount();
  });
});
