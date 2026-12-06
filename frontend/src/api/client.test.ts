import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, onAuthError, setSessionToken } from "./client";

function mockFetch(status: number, body: unknown) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(body === null ? null : JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  setSessionToken(null);
});

describe("api client", () => {
  it("sends the session token and workspace header", async () => {
    const fetchMock = mockFetch(200, { ok: true });
    setSessionToken("session-123");
    await api("/tasks", { workspaceId: "ws-1" });
    const headers = fetchMock.mock.calls[0][1].headers as Record<string, string>;
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/tasks");
    expect(headers.Authorization).toBe("Bearer session-123");
    expect(headers["X-Workspace-Id"]).toBe("ws-1");
  });

  it("never puts the token in the URL", async () => {
    const fetchMock = mockFetch(200, {});
    setSessionToken("session-123");
    await api("/settings");
    expect(String(fetchMock.mock.calls[0][0])).not.toContain("session-123");
  });

  it("parses the single error format", async () => {
    mockFetch(409, { error: { code: "invalid_transition", message: "no", details: { from: "inbox" } } });
    const error = await api("/tasks/1").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 409, code: "invalid_transition", details: { from: "inbox" } });
  });

  it("maps network failures to a typed error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
    await expect(api("/health")).rejects.toMatchObject({ status: 0, code: "network" });
  });

  it("treats a bare gateway error from the dev proxy as the backend being unreachable", async () => {
    mockFetch(502, null);
    await expect(api("/tasks")).rejects.toMatchObject({ status: 0, code: "network" });
    mockFetch(503, { error: { code: "maintenance", message: "Down" } });
    await expect(api("/tasks")).rejects.toMatchObject({ status: 503, code: "maintenance" });
  });

  it("notifies the auth layer on a lost session or lock, but not on a wrong PIN", async () => {
    const seen: string[] = [];
    const off = onAuthError((e) => seen.push(e.code));
    mockFetch(401, { error: { code: "unauthorized", message: "" } });
    await api("/settings").catch(() => undefined);
    mockFetch(423, { error: { code: "locked", message: "" } });
    await api("/settings").catch(() => undefined);
    mockFetch(401, { error: { code: "invalid_pin", message: "" } });
    await api("/auth/unlock", { method: "POST", body: { pin: "1" } }).catch(() => undefined);
    off();
    expect(seen).toEqual(["unauthorized", "locked"]);
  });

  it("returns undefined for 204", async () => {
    mockFetch(204, null);
    await expect(api("/tasks/1", { method: "DELETE" })).resolves.toBeUndefined();
  });
});
