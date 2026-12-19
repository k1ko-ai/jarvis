/**
 * «Карта JARVIS» (D-51): the parts, where they sit and the data flows between them. The laptop adds
 * the services (AI providers, Azure, ElevenLabs). A new phase that adds a part adds it here.
 */
import type { JarvisMap, MapService } from "../api/map";

export type Lane = "phone" | "network" | "laptop" | "cloud";
export const LANES: Lane[] = ["phone", "network", "laptop", "cloud"];

export interface MapNode { id: string; lane: Lane; row: number; col: number; service?: MapService }
/** `what` are keys of map.flows.* — what goes along the line. */
export interface Flow { from: string; to: string; what: string[] }

const PARTS: MapNode[] = [
  { id: "iphone", lane: "phone", row: 0, col: 0 },
  { id: "desktop", lane: "phone", row: 0, col: 2 },
  { id: "tailscale", lane: "network", row: 0, col: 0 },
  { id: "autostart", lane: "laptop", row: 0, col: 0 },
  { id: "jarvis", lane: "laptop", row: 0, col: 1 },
  { id: "database", lane: "laptop", row: 1, col: 0 },
  { id: "memory", lane: "laptop", row: 1, col: 1 },
  { id: "secrets", lane: "laptop", row: 1, col: 2 },
  { id: "backups", lane: "laptop", row: 2, col: 0 },
];

const PART_FLOWS: Flow[] = [
  { from: "iphone", to: "tailscale", what: ["phone"] },
  { from: "tailscale", to: "jarvis", what: ["serve"] },
  { from: "desktop", to: "jarvis", what: ["local"] },
  { from: "autostart", to: "jarvis", what: ["autostart"] },
  { from: "jarvis", to: "database", what: ["database"] },
  { from: "jarvis", to: "memory", what: ["memory"] },
  { from: "jarvis", to: "secrets", what: ["secrets"] },
  { from: "database", to: "backups", what: ["backups"] },
];

export const COLUMNS = 3;

/** What goes from JARVIS to a service, from what it is used for. */
function serviceFlow(service: MapService): Flow {
  const what: string[] = [];
  const roles = service.used_for.filter((use) => !["talk", "stt", "tts"].includes(use));
  if (roles.length > 0) what.push("ai");
  if (service.used_for.includes("talk")) what.push("talk");
  if (service.used_for.includes("stt")) what.push("stt");
  if (service.used_for.includes("tts")) what.push("tts");
  return { from: "jarvis", to: service.id, what: what.length > 0 ? what : ["ai"] };
}

export function buildMap(data: JarvisMap): { nodes: MapNode[]; flows: Flow[] } {
  const services = data.services.map((service, index): MapNode => ({
    id: service.id, lane: "cloud", row: Math.floor(index / COLUMNS), col: index % COLUMNS, service,
  }));
  return { nodes: [...PARTS, ...services], flows: [...PART_FLOWS, ...data.services.map(serviceFlow)] };
}

export const connected = (flows: Flow[], id: string) => flows.filter((flow) => flow.from === id || flow.to === id);

const LINE_CHARS = 15;

/** A name in one or two lines, cut only if it is still too long (K-1: «Окно на ноутбу…»). */
export function labelLines(text: string): string[] {
  const cut = (line: string) => (line.length > LINE_CHARS ? `${line.slice(0, LINE_CHARS - 1)}…` : line);
  if (text.length <= LINE_CHARS) return [text];
  const spaces = [...text.matchAll(/ /g)].map((m) => m.index);
  if (spaces.length === 0) return [cut(text)];
  const middle = spaces.reduce((best, at) => (Math.abs(at - text.length / 2) < Math.abs(best - text.length / 2) ? at : best));
  return [cut(text.slice(0, middle)), cut(text.slice(middle + 1))];
}
