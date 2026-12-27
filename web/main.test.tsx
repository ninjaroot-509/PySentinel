import { expect, test } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { append, Overview, type Sample } from "./main";
const sample: Sample = {
  id: 1,
  ts: new Date().toISOString(),
  cpu: 15,
  ram: 21,
  swap: 0,
  disk: 40,
  rx: 0,
  tx: 0,
  services: null,
  processes: [{ pid: 3, name: "<worker>", rss: 1024 }],
};
test("caps history and ignores replays after reconnect", () => {
  const rows = Array.from({ length: 360 }, (_, i) => ({
    ...sample,
    id: i + 1,
  }));
  expect(append(rows, sample)).toBe(rows);
  expect(append(rows, { ...sample, id: 361 }).map((r) => r.id)).toEqual(
    rows.map((r) => r.id + 1),
  );
});
test("renders percentages, missing systemd and escaped names", () => {
  const html = renderToStaticMarkup(<Overview rows={[sample]} />);
  expect(html).toContain("15.0%");
  expect(html).toContain("systemd unavailable");
  expect(html).toContain("&lt;worker&gt;");
});
