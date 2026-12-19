import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import "../i18n";
import type { JarvisMap } from "../api/map";
import type { Budget } from "../api/types";
import { labelLines } from "../map/model";
import MapPage from "./MapPage";

const budget = (scope: string, limit: number | null, spent: number): Budget => ({
  scope, limit_usd: limit, spent_usd: spent, ratio: limit ? spent / limit : null, state: "ok",
});

const MAP: JarvisMap = {
  parts: {
    remote_access: "tailnet",
    kill_switch: false,
    memory: { available: true, encrypted: true, embedder: "ready" },
    backups: { password_set: true, count: 7, last_success_at: "2026-12-17T20:00:00Z", stale: false },
  },
  services: [
    {
      id: "provider:open-ai", kind: "openai", name: "OpenAI", enabled: true, key_set: true, status: "ok",
      used_for: ["main", "fallback:fast", "talk", "stt"],
      limits: [budget("open-ai", 20, 1.5), budget("global", null, 3), budget("talk", 10, 0.92), budget("voice", 5, 0.18)],
    },
    { id: "elevenlabs", kind: "elevenlabs", name: "ElevenLabs", enabled: true, key_set: false, status: null, used_for: ["stt"], limits: [budget("voice", 5, 0.18)] },
  ],
  limits: { global_ai: budget("global", null, 3), voice: budget("voice", 5, 0.18), talk: budget("talk", 10, 0.92) },
  voice: { correct: true, engines: { ru: ["elevenlabs", "azure", "openai"] } },
  talk: { model: "gpt-realtime-2.1-mini", memory: false },
};

vi.mock("../api/map", () => ({ useJarvisMap: () => ({ data: MAP, isError: false }) }));

function mount() {
  render(<MemoryRouter><MapPage /></MemoryRouter>);
}

describe("JARVIS map (D-51)", () => {
  afterEach(cleanup);

  it("draws the parts and the services from the laptop, JARVIS selected", () => {
    mount();
    for (const name of ["iPhone", "Tailscale", "JARVIS", "Память", "Хранилище ключей", "Резервные копии", "OpenAI", "ElevenLabs"]) {
      expect(screen.getByRole("button", { name })).toBeInTheDocument();
    }
    expect(screen.getByRole("button", { name: "JARVIS" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("map-card")).toHaveTextContent("Слушает только сам ноутбук (127.0.0.1)");
  });

  it("shows what a service is used for, its limits and its links when tapped", () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: "OpenAI" }));
    const card = screen.getByTestId("map-card");
    expect(card).toHaveTextContent("Основной чат");
    expect(card).toHaveTextContent("Запасной для: Быстрая");
    expect(card).toHaveTextContent("Живой разговор");
    expect(card).toHaveTextContent("Ключ задан, работает.");
    const limits = within(screen.getByTestId("map-limits"));
    expect(limits.getByText("Бюджет этого провайдера (чат, живой разговор и распознавание)")).toBeInTheDocument();
    expect(limits.getByText("Лимит живого разговора")).toBeInTheDocument();
    expect(limits.getByText(/\$0\.92 \/ \$10\.00/)).toBeInTheDocument();
    expect(screen.getByTestId("map-flows")).toHaveTextContent("← JARVIS: текст запроса и часть разговора");
    expect(screen.getByTestId("edge-jarvis-provider:open-ai")).toHaveClass("map__edge--on");
    expect(screen.getByTestId("edge-iphone-tailscale")).not.toHaveClass("map__edge--on");
    // K-1 note: the line leaves JARVIS on its right and runs down the right edge, not through «Память»
    expect(screen.getByTestId("edge-jarvis-provider:open-ai").getAttribute("d")).toMatch(/^M 232 \d+(\.\d+)? H 353 V /);
  });

  it("marks a service without a key", () => {
    mount();
    expect(screen.getByTestId("node-elevenlabs")).toHaveClass("map__node--warn");
    fireEvent.keyDown(screen.getByRole("button", { name: "ElevenLabs" }), { key: "Enter" });
    expect(screen.getByTestId("map-state")).toHaveTextContent("Ключ не задан");
  });

  it("explains the parts on the laptop", () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Резервные копии" }));
    expect(screen.getByTestId("map-state")).toHaveTextContent("Копий: 7, свежая копия есть.");
    fireEvent.click(screen.getByRole("button", { name: "Tailscale" }));
    expect(screen.getByTestId("map-state")).toHaveTextContent("доступ только с ваших устройств");
    expect(screen.getByTestId("map-flows")).toHaveTextContent("← iPhone");
  });
});

describe("map labels and lines (K-1 notes)", () => {
  it("puts a long name on two lines instead of cutting it", () => {
    expect(labelLines("Окно на ноутбуке")).toEqual(["Окно на", "ноутбуке"]);
    expect(labelLines("Хранилище ключей")).toEqual(["Хранилище", "ключей"]);
    expect(labelLines("JARVIS")).toEqual(["JARVIS"]);
    expect(labelLines("Оченьдлинноеназваниебезпробелов")).toEqual(["Оченьдлинноена…"]);
  });
});
