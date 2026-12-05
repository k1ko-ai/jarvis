import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { getSessionToken } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { type LiveEvent, publishLive } from "./liveBus";

const WS_UNAUTHORIZED = 4401;

/** One WebSocket per signed-in tab. Auth is the first message, never the URL. */
export function useLiveEvents(): void {
  const { state, signOutRevoked, retry } = useAuth();
  const queryClient = useQueryClient();
  const ready = state.kind === "ready";

  useEffect(() => {
    if (!ready) return;
    let socket: WebSocket | null = null;
    let stopped = false;
    let delay = 1000;
    let timer: number | undefined;
    let pingTimer: number | undefined;

    const connect = () => {
      const token = getSessionToken();
      if (!token || stopped) return;
      const scheme = window.location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${scheme}://${window.location.host}/api/v1/ws`);
      socket.onopen = () => {
        delay = 1000;
        socket?.send(JSON.stringify({ type: "auth", token }));
        pingTimer = window.setInterval(() => socket?.send(JSON.stringify({ type: "ping" })), 25_000);
      };
      socket.onmessage = (message) => {
        let event: LiveEvent;
        try {
          event = JSON.parse(String(message.data));
        } catch {
          return;
        }
        if (event.type === "system.kill_switch" || event.type === "auth.ok") {
          void queryClient.invalidateQueries({ queryKey: ["system"] });
          void queryClient.invalidateQueries({ queryKey: ["health"] });
        }
        if (event.type === "chat.done") void queryClient.invalidateQueries({ queryKey: ["providers-status"] });
        if (typeof event.type === "string") publishLive(event);
      };
      socket.onclose = (close) => {
        window.clearInterval(pingTimer);
        if (stopped) return;
        if (close.code === WS_UNAUTHORIZED) {
          // Revoked or session ended: re-check with the server instead of reconnecting blindly.
          retry();
          return;
        }
        timer = window.setTimeout(connect, delay);
        delay = Math.min(delay * 2, 30_000);
      };
    };

    connect();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      window.clearInterval(pingTimer);
      socket?.close();
    };
  }, [ready, queryClient, signOutRevoked, retry]);
}
