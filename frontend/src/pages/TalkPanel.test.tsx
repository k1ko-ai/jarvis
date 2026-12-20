import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { NeedsTouch, type TalkClient, type TalkEvent } from "../voice/talk";
import { readPausedTalk, RESUME_WINDOW_MS, TalkPanel, type PausedTalk } from "./TalkPanel";

function mount(resume: PausedTalk | null = null) {
  let emit: (event: TalkEvent) => void = () => undefined;
  let speak: (on: boolean) => void = () => undefined;
  const fake = {
    start: vi.fn(async (..._args: unknown[]) => undefined),
    answer: vi.fn(), stop: vi.fn(), end: vi.fn(), close: vi.fn(), pause: vi.fn(() => 2.5), // 2.5 s of the answer not yet played
  };
  const onClose = vi.fn();
  const view = render(
    <QueryClientProvider client={new QueryClient()}>
      <TalkPanel
        workspaceId="W1"
        language="ru"
        onClose={onClose}
        resume={resume}
        clientFactory={(onEvent, onSpeaking) => {
          emit = onEvent;
          speak = onSpeaking;
          return fake as unknown as TalkClient;
        }}
      />
    </QueryClientProvider>,
  );
  return { fake, onClose, view, emit: (event: TalkEvent) => act(() => emit(event)), speak: (on: boolean) => act(() => speak(on)) };
}

beforeAll(async () => {
  await i18n.changeLanguage("ru");
});
beforeEach(() => {
  const kept = new Map<string, string>(); // the phone's storage, fresh for each test
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  visible(true, false);
});

/** The app goes to the background (false) or comes back (true). */
function visible(on: boolean, dispatch = true) {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => (on ? "visible" : "hidden") });
  if (dispatch) act(() => void document.dispatchEvent(new Event("visibilitychange")));
}

describe("TalkPanel", () => {
  it("F-39: while Jarvis speaks a big «Стоп» stops him and keeps the conversation open", async () => {
    const { fake, emit, speak } = mount();
    await act(async () => undefined);
    emit({ type: "ready", conversation_id: null, talk_id: "T1", resumed: false } as unknown as TalkEvent);
    expect(screen.queryByTestId("talk-stop")).toBeNull(); // nothing to stop yet
    speak(true);
    fireEvent.click(screen.getByTestId("talk-stop"));
    expect(fake.stop).toHaveBeenCalledTimes(1);
    expect(fake.end).not.toHaveBeenCalled(); // not «Закончить»
    speak(false);
    expect(screen.queryByTestId("talk-stop")).toBeNull();
    expect(screen.getByTestId("talk-end")).toBeTruthy(); // the conversation goes on
  });

  it("shows the conversation, who is speaking and what it costs", () => {
    const { fake, emit, speak } = mount();
    expect(fake.start).toHaveBeenCalledWith("W1", "ru", null, true, 0);
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Подключаюсь…");
    emit({ type: "ready", model: "gpt-realtime-2.1-mini", max_seconds: 600 });
    // the microphone's first second is dropped, so «Слушаю» waits for it (D-48)
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Подключаюсь…");
    emit({ type: "listening" });
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Слушаю — говорите");
    emit({ type: "user", text: "Какие у меня задачи?" });
    emit({ type: "assistant", text: "Одна: позвонить в отель." });
    speak(true);
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Jarvis говорит — можно перебить");
    expect(screen.getByTestId("talk-log")).toHaveTextContent("Вы: Какие у меня задачи?");
    expect(screen.getByTestId("talk-log")).toHaveTextContent("Jarvis: Одна: позвонить в отель.");
    emit({ type: "usage", session_usd: 0.012, month_usd: 0.5, limit_usd: 10 });
    expect(screen.getByTestId("talk-cost")).toHaveTextContent("Этот разговор ≈ $0.01 · за месяц $0.50 из $10.00");
    fireEvent.click(screen.getByTestId("talk-end"));
    expect(fake.end).toHaveBeenCalled();
  });

  it("«Закончить» ends it on the screen at once; the laptop saves in the background (F-34)", () => {
    const { fake, emit, speak } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "listening" });
    emit({ type: "user", text: "Привет" });
    emit({ type: "conversation", id: "C1" });
    speak(true);
    fireEvent.click(screen.getByTestId("talk-end"));
    expect(fake.end).toHaveBeenCalledTimes(1);
    // no waiting for the laptop: the status and the button change before «end» arrives
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Разговор закончен");
    expect(screen.queryByTestId("talk-end")).toBeNull();
    expect(screen.getByTestId("talk-close")).toHaveTextContent("Открыть текст разговора");
    emit({ type: "end", reason: "owner", conversation_id: "C1" });
    emit({ type: "closed", code: 1000 });
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Разговор закончен");
    expect(screen.queryByTestId("talk-continue")).toBeNull(); // ended, not paused
  });

  it("keeps only the heard words of an answer stopped while it played (F-36)", () => {
    const { emit } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "user", text: "Расскажи историю" });
    emit({ type: "assistant", text: "Он шёл без карты. И тогда путь стал разговором с миром." });
    emit({ type: "trim", text: "Он шёл без карты. …" });
    expect(screen.getByTestId("talk-log")).toHaveTextContent("Jarvis: Он шёл без карты. …");
    expect(screen.getByTestId("talk-log")).not.toHaveTextContent("разговором с миром");
    emit({ type: "trim", text: "" });
    expect(screen.getByTestId("talk-log")).not.toHaveTextContent("Jarvis:");
  });

  it("creates a task only through the on-screen button", () => {
    const { fake, emit } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "confirm", id: "call_1", action: "create_task", title: "Купить билеты", priority: "high", deadline: null });
    expect(screen.getByTestId("talk-confirm")).toHaveTextContent("Создать задачу «Купить билеты»?");
    expect(screen.getByTestId("talk-confirm")).toHaveTextContent("Голосом подтвердить нельзя — только кнопкой.");
    fireEvent.click(screen.getByRole("button", { name: "Подтвердить" }));
    expect(fake.answer).toHaveBeenCalledWith("call_1", true);
    emit({ type: "confirm.result", id: "call_1", ok: true });
    expect(screen.queryByTestId("talk-confirm")).toBeNull();
    expect(screen.getByTestId("talk-notice")).toHaveTextContent("Задача создана");
  });

  it("says why it ended and opens the text of the conversation", () => {
    const { emit, onClose, fake } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "end", reason: "silence", conversation_id: "C1" });
    emit({ type: "closed", code: 1000 });
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Разговор закончен: 30 секунд тишины");
    fireEvent.click(screen.getByTestId("talk-close"));
    expect(fake.close).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalledWith("C1");
  });

  it("names the real reason when OpenAI refuses", () => {
    const { emit } = mount();
    emit({ type: "error", code: "voice_no_credit" });
    emit({ type: "closed", code: 4403 });
    expect(screen.getByTestId("talk-status")).toHaveTextContent("На счёте OpenAI нет денег — пополните баланс");
  });

  it("names the setting OpenAI did not accept (F-22)", () => {
    const { emit } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "error", code: "talk_rejected", detail: "session.audio.input.transcription.language" });
    emit({ type: "end", reason: "talk_rejected", conversation_id: null });
    emit({ type: "closed", code: 1000 });
    expect(screen.getByTestId("talk-status")).toHaveTextContent(
      "OpenAI не принял настройку разговора «session.audio.input.transcription.language» — это ошибка JARVIS",
    );
  });

  it("pauses in the background and continues by itself on coming back (F-29)", async () => {
    const { fake, emit } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "user", text: "Расскажи про море" });
    emit({ type: "conversation", id: "C1" });
    visible(false);
    expect(fake.pause).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Пауза — разговор продолжится, когда вы вернётесь");
    visible(true);
    expect(fake.start).toHaveBeenLastCalledWith("W1", "ru", "C1", false, 2.5); // no press needed; the unheard part goes along
    emit({ type: "ready", model: "m", max_seconds: 600, conversation_id: "C1", resumed: true });
    emit({ type: "listening" });
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Слушаю — говорите");
    expect(screen.getByTestId("talk-log")).toHaveTextContent("Вы: Расскажи про море"); // what was said stays
    expect(screen.queryByTestId("talk-continue")).toBeNull();
  });

  it("asks for one press when iOS will not start the sound by itself (F-29)", async () => {
    const { fake, emit } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600, conversation_id: null });
    emit({ type: "conversation", id: "C1" });
    visible(false);
    fake.start.mockRejectedValueOnce(new NeedsTouch());
    visible(true);
    const button = await screen.findByTestId("talk-continue");
    expect(button).toHaveTextContent("▶ Продолжить");
    fireEvent.click(button);
    expect(fake.start).toHaveBeenLastCalledWith("W1", "ru", "C1", true, 2.5);
  });

  it("offers to continue when the line drops while the app is open (F-29)", () => {
    const { fake, emit } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "conversation", id: "C1" });
    emit({ type: "closed", code: 1006 });
    fireEvent.click(screen.getByTestId("talk-continue"));
    expect(fake.start).toHaveBeenLastCalledWith("W1", "ru", "C1", true, 0);
  });

  it("after 30 minutes away the conversation is closed and its text is in the chat (F-29)", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const { fake, emit, onClose } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "conversation", id: "C1" });
    visible(false);
    vi.setSystemTime(Date.now() + RESUME_WINDOW_MS + 1000);
    visible(true);
    expect(fake.start).toHaveBeenCalledTimes(1); // not started again
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Разговор закрыт: больше 30 минут в фоне. Текст — в чате");
    fireEvent.click(screen.getByTestId("talk-close"));
    expect(onClose).toHaveBeenCalledWith("C1");
  });

  it("the laptop's refusal to continue is shown (F-29)", () => {
    const { emit } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "conversation", id: "C1" });
    visible(false);
    visible(true);
    emit({ type: "error", code: "kill_switch_active" });
    emit({ type: "closed", code: 4403 });
    expect(screen.getByTestId("talk-status")).toHaveTextContent("Включена экстренная остановка");
    expect(screen.queryByTestId("talk-continue")).toBeNull();
  });

  it("if the page is drawn again, the conversation is paused, not ended, and opens again (F-29, 2nd check)", () => {
    const { fake, emit, view } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "conversation", id: "C1" });
    view.unmount();
    expect(fake.pause).toHaveBeenCalledTimes(1);
    expect(fake.close).not.toHaveBeenCalled();
    const saved = readPausedTalk();
    expect(saved).toMatchObject({ workspaceId: "W1", conversationId: "C1" });
    const again = mount(saved);
    expect(again.fake.start).toHaveBeenLastCalledWith("W1", "ru", "C1", false, 2.5); // by itself
    again.emit({ type: "ready", model: "m", max_seconds: 600, conversation_id: "C1", resumed: true });
    expect(readPausedTalk()).toBeNull();
  });

  it("closing the panel ends the conversation for good (F-29)", () => {
    const { fake, emit } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600 });
    emit({ type: "conversation", id: "C1" });
    visible(false);
    expect(readPausedTalk()).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /закрыть|close/i }));
    expect(fake.close).toHaveBeenCalled();
    expect(readPausedTalk()).toBeNull();
  });

  it("comes back even if the app was left before anything reached the phone (F-29, 6th check)", () => {
    const { fake, emit } = mount();
    emit({ type: "ready", model: "m", max_seconds: 600, conversation_id: null, talk_id: "T1" });
    visible(false); // «Сколько планет…?» said, the app left at once: no «user», no «conversation» yet
    visible(true);
    expect(fake.start).toHaveBeenLastCalledWith("W1", "ru", "T1", false, 2.5);
    emit({ type: "ready", model: "m", max_seconds: 600, conversation_id: "T1", talk_id: "T1", resumed: true });
    emit({ type: "history", items: [{ role: "user", text: "Сколько планет в Солнечной системе?" }] });
    expect(screen.getByTestId("talk-log")).toHaveTextContent("Вы: Сколько планет в Солнечной системе?");
  });
});
