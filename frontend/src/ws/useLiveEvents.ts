import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { getSessionToken } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { type LiveEvent, publishLive } from "./liveBus";

const WS_UNAUTHORIZED = 4401;

/**
 * Queries to refetch for a live event. After a reconnect the events sent while the socket was
 * down (a reply finishing, a run failing) are lost, so messages and conversations are re-read
 * from the server: it stays the source of truth (R2-14: Chrome drops every socket, the local one
 * too, when Wi-Fi goes off).
 */
export function invalidationsFor(type: unknown, reconnected: boolean): string[][] {
  if (type === "system.kill_switch") return [["system"], ["health"]];
  if (type === "auth.ok") return reconnected ? [["system"], ["health"], ["messages"], ["conversations"], ["memory"]] : [["system"], ["health"]];
  if (type === "chat.done") return [["providers-status"], ["memory"]];
  if (type === "memory.written") return [["memory"]];
  return [];
}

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
    let opened = false; // a socket was open before: the next auth.ok follows a reconnect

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
        for (const queryKey of invalidationsFor(event.type, opened)) void queryClient.invalidateQueries({ queryKey });
        if (event.type === "auth.ok") opened = true;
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
