import type { Sample } from "./main";

export function connectStream(
  host: string,
  token: string,
  onSample: (sample: Sample) => void,
  onStatus: (status: string) => void,
) {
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
      onSample(JSON.parse(e.data));
      onStatus("Live");
    };
    socket.onclose = (e) => {
      if (stopped) return;
      if (e.code === 1008) {
        onStatus("Access denied");
        return;
      }
      onStatus("Reconnecting");
      timer = window.setTimeout(connect, 3000);
    };
  }
  connect();
  return () => {
    stopped = true;
    clearTimeout(timer);
    socket.close();
  };
}
