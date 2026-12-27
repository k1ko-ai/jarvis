import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import type { Transcript } from "../api/voice";
import { ToastProvider } from "../components/Toasts";
import i18n from "../i18n";
import { WorkspaceProvider } from "../workspace/WorkspaceProvider";
import { MicButton } from "./MicButton";
import { MicrophoneError, type Recorder } from "./recorder";
import type { VoiceBlock } from "./useVoice";

const WORKSPACE = { id: "W1", name: "Personal", kind: "personal", color: "#000", language: "ru", currency: "UZS", contains_client_pii: false, client_chat: false, archived: false, created_at: "" };

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function fakeRecorder(options: { fail?: MicrophoneError } = {}) {
  const recorder = {
    active: false,
    start: vi.fn(async () => {
      if (options.fail) throw options.fail;
      recorder.active = true;
    }),
    stop: vi.fn(() => {
      recorder.active = false;
      return new Blob(["RIFF-fake"], { type: "audio/wav" });
    }),
    cancel: vi.fn(() => { recorder.active = false; }),
  };
  return recorder;
}

function mount(props: { block?: VoiceBlock | null; maxSeconds?: number; recorder?: ReturnType<typeof fakeRecorder>; transcript?: Transcript | { error: string; status: number } }) {
  const recorder = props.recorder ?? fakeRecorder();
  const transcript = props.transcript ?? { text: "Создай задачу: купить хлеб", language: "ru", confidence: 0.91, duration_s: 2 };
  const fetchMock = vi.fn(async (url: string) => {
    if (url.endsWith("/workspaces")) return respond({ items: [WORKSPACE] });
    if (url.includes("/voice/transcribe")) {
      return "error" in transcript ? respond({ error: { code: transcript.error, message: "" } }, transcript.status) : respond(transcript);
    }
    return respond({ error: { code: "not_found", message: "" } }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  const onText = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <WorkspaceProvider>
          <MicButton block={props.block ?? null} maxSeconds={props.maxSeconds ?? 60} onText={onText} recorderFactory={() => recorder as unknown as Recorder} />
        </WorkspaceProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { recorder, fetchMock, onText };
}

const button = () => screen.getByTestId("mic-button");

describe("MicButton", () => {
  beforeAll(async () => {
    await i18n.changeLanguage("ru");
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("press to start, press to stop: the text goes back to the composer and nothing is sent", async () => {
    const { recorder, fetchMock, onText } = mount({});
    await act(async () => fireEvent.pointerDown(button()));
    expect(recorder.start).toHaveBeenCalled();
    expect(button()).toHaveAttribute("aria-pressed", "true");
    await act(async () => fireEvent.pointerDown(button()));
    await waitFor(() => expect(onText).toHaveBeenCalledWith(expect.objectContaining({ text: "Создай задачу: купить хлеб", confidence: 0.91 }), "ru"));
    expect(recorder.stop).toHaveBeenCalled();
    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls.some((u) => u.includes("/voice/transcribe"))).toBe(true);
    expect(urls.some((u) => u.includes("/messages"))).toBe(false);
  });

  it("holding longer than half a second and letting go stops the recording", async () => {
    const { recorder, onText } = mount({});
    const now = vi.spyOn(Date, "now").mockReturnValue(1_000);
    await act(async () => fireEvent.pointerDown(button()));
    now.mockReturnValue(2_000);
    await act(async () => fireEvent.pointerUp(button()));
    await waitFor(() => expect(onText).toHaveBeenCalled());
    expect(recorder.stop).toHaveBeenCalled();
    now.mockRestore();
  });

  it("a quick tap keeps recording until the next press", async () => {
    const { recorder } = mount({});
    await act(async () => fireEvent.pointerDown(button()));
    await act(async () => fireEvent.pointerUp(button()));
    expect(recorder.stop).not.toHaveBeenCalled();
    expect(button()).toHaveAttribute("aria-pressed", "true");
  });

  it("stops by itself at the phrase limit", async () => {
    const { recorder, onText } = mount({ maxSeconds: 0 });
    await act(async () => fireEvent.pointerDown(button()));
    await waitFor(() => expect(recorder.stop).toHaveBeenCalled(), { timeout: 2000 });
    await waitFor(() => expect(onText).toHaveBeenCalled());
  });

  it.each([
    ["not_configured", "Голос не настроен: Настройки → Голос"],
    ["stopped", "Включена экстренная остановка"],
  ] as const)("is disabled with a reason when %s", (block, reason) => {
    const { recorder } = mount({ block });
    expect(button()).toBeDisabled();
    expect(button()).toHaveAttribute("title", reason);
    fireEvent.pointerDown(button());
    expect(recorder.start).not.toHaveBeenCalled();
  });

  it("is grey in a client workspace and says why when pressed (F-31)", () => {
    const { recorder } = mount({ block: "client_data" });
    const reason = "Голос выключен в клиентском пространстве (CG-1)";
    expect(button()).toHaveAttribute("aria-disabled", "true");
    expect(button()).toHaveAttribute("title", reason);
    fireEvent.pointerDown(button());
    fireEvent.click(button());
    expect(recorder.start).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(reason);
    const lang = screen.getByTestId("mic-language");
    expect(lang).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(lang);
    expect(lang).toHaveTextContent("Авто"); // the language does not change
  });

  it("explains a refused microphone", async () => {
    mount({ recorder: fakeRecorder({ fail: new MicrophoneError("mic_denied") }) });
    await act(async () => fireEvent.pointerDown(button()));
    expect(await screen.findByRole("alert")).toHaveTextContent("Разрешите доступ к микрофону в настройках браузера");
    expect(button()).toHaveAttribute("aria-pressed", "false");
  });

  it("shows a provider error and leaves the button ready", async () => {
    const { onText } = mount({ transcript: { error: "voice_unavailable", status: 502 } });
    await act(async () => fireEvent.pointerDown(button()));
    await act(async () => fireEvent.pointerDown(button()));
    expect(await screen.findByRole("alert")).toHaveTextContent("Сервис голоса недоступен");
    expect(onText).not.toHaveBeenCalled();
    expect(button()).not.toBeDisabled();
  });

  it("D-35: «Авто» by default; the button also picks RU, UZ or EN, the only language sent, and is remembered", async () => {
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
    });
    const { fetchMock } = mount({});
    const lang = screen.getByTestId("mic-language");
    expect(lang).toHaveTextContent("Авто");
    expect(lang).toHaveAttribute("aria-label", expect.stringContaining("Язык записи: автоопределение"));
    await act(async () => fireEvent.pointerDown(button()));
    await act(async () => fireEvent.pointerDown(button()));
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/voice/transcribe?language=auto"))).toBe(true));
    fireEvent.click(lang);
    expect(lang).toHaveTextContent("RU");
    fireEvent.click(lang);
    expect(lang).toHaveTextContent("UZ");
    expect(localStorage.getItem("jarvis.voice.language")).toBe("uz");
    await act(async () => fireEvent.pointerDown(button()));
    expect(lang).toBeDisabled(); // no switching mid-phrase
    await act(async () => fireEvent.pointerDown(button()));
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/voice/transcribe?language=uz"))).toBe(true));
    fireEvent.click(lang);
    fireEvent.click(lang);
    expect(lang).toHaveTextContent("Авто");
    expect(store.get("jarvis.voice.language")).toBe("auto");
    cleanup();
    store.set("jarvis.voice.language", "en");
    mount({});
    expect(screen.getByTestId("mic-language")).toHaveTextContent("EN"); // kept on this device
  });

  it("releases the microphone when the chat is closed mid-recording", async () => {
    const { recorder } = mount({});
    await act(async () => fireEvent.pointerDown(button()));
    cleanup();
    expect(recorder.cancel).toHaveBeenCalled();
  });
});
