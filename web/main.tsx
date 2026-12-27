import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  Cpu,
  MemoryStick,
  HardDrive,
  Layers,
  LogOut,
  Server,
} from "lucide-react";
import "./style.css";

export type Sample = {
  id: number;
  ts: string;
  cpu: number;
  ram: number;
  disk: number;
  swap: number;
  rx: number;
  tx: number;
  services: Record<string, string> | null;
  processes: { name: string; pid: number; rss: number }[];
};
const metrics = [
  ["cpu", "CPU", Cpu],
  ["ram", "Memory", MemoryStick],
  ["swap", "Swap", Layers],
  ["disk", "Root disk", HardDrive],
] as const;
export function append(rows: Sample[], next: Sample) {
  return (rows.at(-1)?.id ?? 0) >= next.id ? rows : [...rows.slice(-359), next];
}
const time = (s: Sample) => new Date(s.ts).toLocaleTimeString();
export function Overview({ rows }: { rows: Sample[] }) {
  const [metric, select] = useState<(typeof metrics)[number][0]>("cpu");
  const [filter, search] = useState("");
  const s = rows.at(-1);
  if (!s) return <p>Waiting for the first sample…</p>;
  const span = Date.parse(s.ts) - Date.parse(rows[0].ts);
  const x = (r: Sample) =>
    span ? (900 * (Date.parse(r.ts) - Date.parse(rows[0].ts))) / span : 900;
  const points = rows.map((r) => x(r) + "," + (100 - r[metric])).join(" ");
  return (
    <>
      <section>
        {metrics.map(([key, title, Icon]) => (
          <button
            key={key}
            aria-pressed={metric === key}
            onClick={() => select(key)}
          >
            <Icon size={18} /> {title}
            <strong>{s[key].toFixed(1)}%</strong>
            <meter value={s[key]} max={100} aria-label={title} />
          </button>
        ))}
      </section>
      <article>
        <h2>{metrics.find((m) => m[0] === metric)?.[1]} history</h2>
        <div className="plot">
          <svg
            viewBox="0 0 900 100"
            preserveAspectRatio="none"
            role="img"
            aria-label={metric + " utilization from 0 to 100 percent"}
          >
            <polygon points={"0,100 " + points + " 900,100"} fill="#17aa8d20" />
            <polyline
              points={points}
              fill="none"
              stroke="#00846e"
              strokeWidth="2.5"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
        </div>
        <footer>
          {time(rows[0])}
          <span>{rows.length} samples</span>
          {time(s)}
        </footer>
      </article>
      <article>
        <h2>Network counters</h2>Received {(s.rx / 1048576).toFixed(2)} MiB ·
        Sent {(s.tx / 1048576).toFixed(2)} MiB
      </article>
      <div className="split">
        <article>
          <h2>Processes by memory</h2>
          <table>
            <thead>
              <tr>
                <th>Process</th>
                <th>PID</th>
                <th>RSS (MiB)</th>
              </tr>
            </thead>
            <tbody>
              {s.processes.map((p) => (
                <tr key={p.pid}>
                  <td>{p.name}</td>
                  <td>{p.pid}</td>
                  <td>{(p.rss / 1048576).toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </article>
        <article>
          <h2>System services</h2>
          {s.services === null ? (
            "systemd unavailable"
          ) : (
            <>
              <input
                type="search"
                aria-label="Filter services"
                placeholder="Filter services"
                value={filter}
                onChange={(e) => search(e.target.value)}
              />
              {Object.entries(s.services)
                .filter(([name]) =>
                  name.toLowerCase().includes(filter.toLowerCase()),
                )
                .map(([name, state]) => (
                  <footer key={name}>
                    {name}
                    <b className={state}>{state}</b>
                  </footer>
                ))}
            </>
          )}
        </article>
      </div>
    </>
  );
}

function Stream({ host, token }: { host: string; token: string }) {
  const [rows, set] = useState<Sample[]>([]);
  const [status, update] = useState("Connecting");
  const [now, tick] = useState(Date.now());
  useEffect(() => {
    let stopped = false,
      timer: number,
      socket: WebSocket;
    function connect() {
      socket = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/api/live/" +
          host,
      );
      socket.onopen = () => socket.send(token);
      socket.onmessage = (e) => {
        const row = JSON.parse(e.data);
        set((prev) => append(prev, row));
        update("Live");
      };
      socket.onclose = (e) => {
        if (stopped) return;
        if (e.code === 1008) {
          update("Access denied");
          return;
        }
        update("Reconnecting");
        timer = window.setTimeout(connect, 3000);
      };
    }
    connect();
    const clock = setInterval(() => tick(Date.now()), 5000);
    return () => {
      stopped = true;
      clearTimeout(timer);
      clearInterval(clock);
      socket.close();
    };
  }, [host, token]);
  const last = rows.at(-1);
  return (
    <>
      <footer role="status">
        {status === "Live" && last && now - Date.parse(last.ts) > 30000
          ? "Stale data"
          : status}{" "}
        {last && (
          <span>Last sample · {new Date(last.ts).toLocaleString()}</span>
        )}
      </footer>
      <Overview rows={rows} />
    </>
  );
}

function App() {
  const [session, login] = useState<{ token: string; hosts: string[] }>();
  const [host, choose] = useState("");
  const [error, show] = useState("");
  return (
    <>
      <header>
        <Activity /> PySentinel{" "}
        {session && (
          <button onClick={() => login(undefined)}>
            <LogOut size={16} /> Sign out
          </button>
        )}
      </header>
      <main>
        {session ? (
          <>
            <nav>
              <h1>Fleet overview</h1>
              <label>
                <Server size={18} />{" "}
                <select
                  aria-label="Host"
                  value={host}
                  onChange={(e) => choose(e.target.value)}
                >
                  {session.hosts.map((h) => (
                    <option key={h}>{h}</option>
                  ))}
                </select>
              </label>
            </nav>
            <Stream key={host} host={host} token={session.token} />
          </>
        ) : (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const token = String(new FormData(e.currentTarget).get("token"));
              try {
                const response = await fetch("/api/hosts", {
                  headers: { Authorization: "Bearer " + token },
                });
                if (!response.ok) throw Error();
                const hosts = await response.json();
                choose(hosts[0]);
                login({ token, hosts });
                show("");
              } catch {
                show("Check your operator token and API connection.");
              }
            }}
          >
            <h1>Operator access</h1>
            <label>
              Operator token
              <input name="token" type="password" required autoComplete="off" />
            </label>
            <button>View fleet</button>
            <p role="alert">{error}</p>
          </form>
        )}
      </main>
    </>
  );
}
if (typeof document !== "undefined")
  createRoot(document.getElementById("root")!).render(<App />);
