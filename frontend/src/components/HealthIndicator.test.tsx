import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import HealthIndicator from "./HealthIndicator";

describe("HealthIndicator", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows checking while the request is pending", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => undefined)));
    render(<HealthIndicator />);
    expect(screen.getByText("Checking backend…")).toBeTruthy();
  });

  it("shows healthy backend and database", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: true, json: async () => ({ status: "ok", db: "ok" }) }),
    );
    render(<HealthIndicator />);
    expect(await screen.findByText("Backend online")).toBeTruthy();
  });

  it("shows a connection error when the backend is unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    render(<HealthIndicator />);
    await waitFor(() => expect(screen.getByText("Backend unavailable")).toBeTruthy());
    expect(screen.getByText("offline")).toBeTruthy();
  });
});
