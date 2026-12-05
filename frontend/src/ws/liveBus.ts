/** In-tab fan-out of WebSocket events: the single socket in useLiveEvents publishes,
 * screens (chat, dashboard) subscribe. Keeps one connection per tab. */

export interface LiveEvent {
  type: string;
  [key: string]: unknown;
}

type Handler = (event: LiveEvent) => void;

const handlers = new Set<Handler>();

export function subscribeLive(handler: Handler): () => void {
  handlers.add(handler);
  return () => {
    handlers.delete(handler);
  };
}

export function publishLive(event: LiveEvent): void {
  handlers.forEach((handler) => {
    try {
      handler(event);
    } catch {
      /* one broken subscriber must not stop the others */
    }
  });
}
