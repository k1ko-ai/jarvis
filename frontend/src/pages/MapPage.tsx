/**
 * «Карта JARVIS» (D-51, stage 2): an interactive map of JARVIS's parts, the services it uses and the
 * data flows between them, with each service's limits. A tap on a part shows what it is, what data
 * it keeps or gets, its links (highlighted) and limits. No keys, addresses or texts anywhere.
 */
import { useState, type KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useJarvisMap, type JarvisMap } from "../api/map";
import { BudgetMeter } from "../components/BudgetMeter";
import { buildMap, COLUMNS, connected, labelLines, LANES, type Flow, type Lane, type MapNode } from "../map/model";

const WIDTH = 360;
const NODE_W = 104;
const NODE_H = 46; // a tap target of 44 px or more on the iPhone
const ROW_H = 58;
const LANE_HEAD = 24;
const GAP = (WIDTH - 2 * 12 - COLUMNS * NODE_W) / (COLUMNS - 1);

interface Box { x: number; y: number }

function layout(nodes: MapNode[]) {
  const boxes: Record<string, Box> = {};
  const lanes: { lane: Lane; top: number; height: number }[] = [];
  let top = 0;
  for (const lane of LANES) {
    const inLane = nodes.filter((node) => node.lane === lane);
    const rows = Math.max(1, ...inLane.map((node) => node.row + 1));
    const height = LANE_HEAD + rows * ROW_H;
    lanes.push({ lane, top, height });
    for (const node of inLane) boxes[node.id] = { x: 12 + node.col * (NODE_W + GAP), y: top + LANE_HEAD + node.row * ROW_H };
    top += height + 8;
  }
  return { boxes, lanes, height: top };
}

function edgePath(a: Box, b: Box): string {
  if (a.y === b.y) {
    const [left, right] = a.x < b.x ? [a, b] : [b, a];
    return `M ${left.x + NODE_W} ${left.y + NODE_H / 2} L ${right.x} ${right.y + NODE_H / 2}`;
  }
  const [up, down] = a.y < b.y ? [a, b] : [b, a];
  const x1 = up.x + NODE_W / 2;
  const y1 = up.y + NODE_H;
  const x2 = down.x + NODE_W / 2;
  const y2 = down.y;
  const mid = (y1 + y2) / 2;
  return `M ${x1} ${y1} C ${x1} ${mid}, ${x2} ${mid}, ${x2} ${y2}`;
}

/**
 * The lines to and from the internet services start at JARVIS's right side and run down the right edge,
 * then along the gap above each service: they never cross another part (owner's note, K-1).
 */
const TRUNK_X = WIDTH - 7;

function serviceEdgePath(jarvis: Box, service: Box): string {
  const above = service.y - (ROW_H - NODE_H) / 2;
  const x = service.x + NODE_W / 2;
  return `M ${jarvis.x + NODE_W} ${jarvis.y + NODE_H / 2} H ${TRUNK_X} V ${above} H ${x} V ${service.y}`;
}

export default function MapPage() {
  const { t } = useTranslation();
  const query = useJarvisMap();
  const [selected, setSelected] = useState("jarvis");
  if (!query.data) {
    return <section className="panel"><p className="muted">{query.isError ? t("map.error") : t("app.loading")}</p></section>;
  }
  const data = query.data;
  const { nodes, flows } = buildMap(data);
  const { boxes, lanes, height } = layout(nodes);
  const title = (node: MapNode) => node.service?.name ?? t(`map.parts.${node.id}.title`);
  const links = connected(flows, selected);
  const near = new Set(links.flatMap((flow) => [flow.from, flow.to]));
  const node = nodes.find((n) => n.id === selected) ?? nodes.find((n) => n.id === "jarvis")!;
  const press = (id: string) => (event: KeyboardEvent) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      setSelected(id);
    }
  };

  return (
    <div className="page stack" data-testid="map-page">
      <div className="page__head">
        <h1 className="page__title">{t("map.title")}</h1>
        <Link className="btn btn--small" to="/settings">← {t("settings.title")}</Link>
      </div>
      <section className="panel">
        <p className="small muted">{t("map.intro")}</p>
        <svg className="map" viewBox={`0 0 ${WIDTH} ${height}`} role="group" aria-label={t("map.title")} data-testid="map">
          {lanes.map(({ lane, top, height: h }) => (
            <g key={lane}>
              <rect className={`map__lane map__lane--${lane}`} x={2} y={top} width={WIDTH - 4} height={h} rx={10} />
              <text className="map__lane-title" x={12} y={top + 16}>{t(`map.lanes.${lane}`)}</text>
            </g>
          ))}
          {flows.map((flow) => {
            const a = boxes[flow.from];
            const b = boxes[flow.to];
            if (!a || !b) return null;
            const on = flow.from === selected || flow.to === selected;
            const d = flow.from === "jarvis" && nodes.some((n) => n.id === flow.to && n.service) ? serviceEdgePath(a, b) : edgePath(a, b);
            return <path key={`${flow.from}-${flow.to}`} d={d} className={`map__edge${on ? " map__edge--on" : ""}`} data-testid={`edge-${flow.from}-${flow.to}`} />;
          })}
          {nodes.map((n) => {
            const box = boxes[n.id];
            const warn = n.service ? !n.service.key_set || !n.service.enabled : n.id === "jarvis" && data.parts.kill_switch;
            const state = n.id === selected ? " map__node--selected" : near.has(n.id) ? " map__node--near" : "";
            return (
              <g key={n.id} className={`map__node${state}${warn ? " map__node--warn" : ""}`} role="button" tabIndex={0}
                aria-pressed={n.id === selected} aria-label={title(n)} onClick={() => setSelected(n.id)} onKeyDown={press(n.id)} data-testid={`node-${n.id}`}>
                <rect x={box.x} y={box.y} width={NODE_W} height={NODE_H} rx={8} />
                <text x={box.x + NODE_W / 2} y={box.y + NODE_H / 2 + 4 - (labelLines(title(n)).length - 1) * 6.5} textAnchor="middle">
                  {labelLines(title(n)).map((line, i) => <tspan key={i} x={box.x + NODE_W / 2} dy={i === 0 ? 0 : 13}>{line}</tspan>)}
                </text>
                {warn && <circle cx={box.x + NODE_W - 8} cy={box.y + 8} r={4} className="map__dot" />}
              </g>
            );
          })}
        </svg>
      </section>
      <Card node={node} title={title(node)} data={data} links={links} titleOf={(id) => {
        const other = nodes.find((n) => n.id === id);
        return other ? title(other) : id;
      }} />
    </div>
  );
}

function Card({ node, title, data, links, titleOf }: {
  node: MapNode; title: string; data: JarvisMap; links: Flow[]; titleOf(id: string): string;
}) {
  const { t } = useTranslation();
  const service = node.service;
  const about = service ? t(`map.kinds.${service.kind}`, { defaultValue: t("map.kinds.other") }) : t(`map.parts.${node.id}.about`);
  return (
    <section className="panel stack" aria-live="polite" data-testid="map-card">
      <h2>{title}</h2>
      <p>{about}</p>
      <p className="small" data-testid="map-state">{state(node, data, t)}</p>
      {service && service.used_for.length > 0 && (
        <div className="stack" style={{ gap: 4 }}>
          <span className="small muted">{t("map.usedFor")}</span>
          <ul className="map__list">{service.used_for.map((use) => <li key={use}>{labelOfUse(use, t)}</li>)}</ul>
        </div>
      )}
      {service && (
        <div className="stack" style={{ gap: 8 }} data-testid="map-limits">
          <span className="small muted">{t("map.limitsTitle")}</span>
          {service.limits.map((limit) => (
            <div key={limit.scope} className="stack" style={{ gap: 2 }}>
              <span className="small">{t(`map.limits.${["global", "voice", "talk"].includes(limit.scope) ? limit.scope : "provider"}`)}</span>
              <BudgetMeter budget={limit} />
            </div>
          ))}
        </div>
      )}
      {links.length > 0 && (
        <div className="stack" style={{ gap: 4 }}>
          <span className="small muted">{t("map.flowsTitle")}</span>
          <ul className="map__list" data-testid="map-flows">
            {links.map((flow) => {
              const out = flow.from === node.id;
              return (
                <li key={`${flow.from}-${flow.to}`}>
                  {out ? "→" : "←"} <strong>{titleOf(out ? flow.to : flow.from)}</strong>: {flow.what.map((w) => t(`map.flows.${w}`)).join("; ")}
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </section>
  );
}

type T = ReturnType<typeof useTranslation>["t"];

function labelOfUse(use: string, t: T): string {
  if (use.startsWith("fallback:")) return t("map.uses.fallback", { role: t(`ai.roleNames.${use.slice(9)}`) });
  if (["talk", "stt", "tts"].includes(use)) return t(`map.uses.${use}`);
  return t(`ai.roleNames.${use}`);
}

function state(node: MapNode, data: JarvisMap, t: T): string {
  const service = node.service;
  if (service) return !service.enabled ? t("map.state.off") : !service.key_set ? t("map.state.noKey") : t("map.state.ready");
  const parts = data.parts;
  switch (node.id) {
    case "jarvis":
      return parts.kill_switch ? t("map.state.stopped") : t("map.state.running");
    case "tailscale":
      return parts.remote_access === "tailnet" ? t("map.state.tailnet") : t("map.state.localOnly");
    case "memory":
      return parts.memory.available ? t("map.state.memoryOk") : t("map.state.memoryLocked");
    case "backups":
      if (!parts.backups.password_set) return t("map.state.backupsNoPassword");
      return parts.backups.stale ? t("map.state.backupsStale", { count: parts.backups.count }) : t("map.state.backupsOk", { count: parts.backups.count });
    default:
      return t(`map.parts.${node.id}.state`);
  }
}
