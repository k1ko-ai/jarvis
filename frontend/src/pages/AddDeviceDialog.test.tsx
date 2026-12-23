import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/Toasts";
import i18n from "../i18n";
import { AddDeviceDialog } from "./AddDeviceDialog";

const laptop = { id: "D-LAPTOP", name: "Windows", created_at: "", last_seen_at: null, revoked_at: null, current: true };
const iphone = { ...laptop, id: "D-IPHONE", name: "iPhone", current: false };

function respond(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function mount(knownIds: string[], devices: () => unknown[]) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/devices")) return respond({ items: devices() });
    if (url.endsWith("/devices/pairing") && init?.method === "POST") {
      return respond({ code: "c0de-synthetic-123456", url: "https://zenbook.tail1234.ts.net/#pair=c0de-synthetic-123456", expires_in_s: 300, remote_access: "tailnet" }, 201);
    }
    return respond(null, 204);
  });
  vi.stubGlobal("fetch", fetchMock);
  const onClose = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <AddDeviceDialog knownIds={knownIds} onClose={onClose} />
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { fetchMock, onClose };
}

describe("Add device dialog", () => {
  beforeAll(async () => {
    await i18n.changeLanguage("ru");
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("does not take the device in use for a new one before a code is issued", async () => {
    // The list had not loaded when the dialog opened: knownIds is empty, the laptop is listed.
    const { fetchMock, onClose } = mount([], () => [laptop]);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/\/devices$/), expect.anything()));
    await act(async () => new Promise((resolve) => setTimeout(resolve, 50)));
    expect(onClose).not.toHaveBeenCalled();
  });

  it("closes once a new device appears after the code is issued", async () => {
    let list = [laptop];
    const { onClose } = mount([laptop.id], () => list);
    fireEvent.change(screen.getByLabelText("PIN"), { target: { value: "482915" } });
    fireEvent.click(screen.getByRole("button", { name: "Получить код" }));
    expect(await screen.findByRole("img", { name: "Добавить устройство" })).toBeTruthy();
    expect(screen.getByText(/Действует ещё 5:00|Действует ещё 4:5\d/)).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
    list = [laptop, iphone];
    // the list refreshes every 2 s; on a busy machine that takes longer (flaky in full runs L-2 №9 and №13)
    await waitFor(() => expect(onClose).toHaveBeenCalled(), { timeout: 10_000 });
  }, 20_000);
});
