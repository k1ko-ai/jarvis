/**
 * Live voice conversation (Phase 3V-3, D-32): the microphone goes to the laptop as 24 kHz 16-bit
 * PCM over a WebSocket, the answer comes back the same way and is played at once. When the owner
 * starts speaking the laptop sends «interrupt» and playback stops. Nothing is stored; the microphone
 * is released as soon as the conversation ends.
 *
 * F-29 (D-39): when the app goes to the background the conversation is paused (pause()), and when the
 * owner comes back it is started again with `resume` = the conversation id: the laptop gives OpenAI the
 * history and Jarvis finishes a broken-off answer or answers an unanswered question. If iOS will not
 * open the microphone or sound without a touch, start() throws NeedsTouch.
 */
import { getSessionToken } from "../api/client";
import type { SpeechLanguage } from "../api/voice";
import { AUDIO_CONSTRAINTS, MicrophoneError } from "./recorder";
import { resample } from "./wav";

export const TALK_RATE = 24_000;

export type TalkEvent =
  | { type: "ready"; model: string; max_seconds: number; conversation_id?: string | null; talk_id?: string; resumed?: boolean }
  | { type: "history"; items: { role: "user" | "assistant"; text: string }[] }
  | { type: "listening" } // the phone's own: the microphone really goes to the laptop now
  | { type: "conversation"; id: string }
  | { type: "user" | "assistant"; text: string }
  | { type: "interrupt" }
  | { type: "duck" } // F-39: the owner may be saying «стоп»: Jarvis quieter at once
  | { type: "unduck" } // it was not «стоп»: his voice is loud again
  | { type: "trim"; text: string } // F-36: the last answer was cut: only the words the owner heard
  | { type: "confirm"; id: string; action: "create_task"; title: string; priority: string; deadline: string | null }
  | { type: "confirm.result"; id: string; ok: boolean }
  | { type: "usage"; session_usd: number; month_usd: number; limit_usd: number }
  | { type: "error"; code: string; detail?: string | null }
  | { type: "end"; reason: string; conversation_id: string | null }
  | { type: "closed"; code: number };

/** Float samples in −1…1 to little-endian 16-bit PCM. */
export function toPcm16(samples: Float32Array): ArrayBuffer {
  const out = new DataView(new ArrayBuffer(samples.length * 2));
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    out.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return out.buffer;
}

export function fromPcm16(buffer: ArrayBuffer): Float32Array<ArrayBuffer> {
  const view = new DataView(buffer);
  const out = new Float32Array(Math.floor(buffer.byteLength / 2));
  for (let i = 0; i < out.length; i++) out[i] = view.getInt16(i * 2, true) / 0x8000;
  return out;
}

/** Coming back without a touch: iOS kept the microphone or the sound off. */
export class NeedsTouch extends Error {
  constructor() {
    super("needs_touch");
  }
}

const MIC_WAIT_MS = 3000;
/** F-39: Jarvis's volume while the owner's words over him are being written down. */
export const DUCK_VOLUME = 0.2;
/** If the laptop never says, the volume comes back by itself after this long. */
const DUCK_MAX_MS = 6000;
/** The microphone's first second (switching on, the touch) is not sent: it stopped answers (F-29). */
export const MIC_SETTLE_S = 1.0;
const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));

/**
 * iOS (Safari 16.4+): ask for a two-way voice session. After the app came back from the background the
 * phone heard Jarvis's own voice and took it for the owner (F-29, 4th check): this keeps echo
 * cancellation on. Elsewhere it does nothing.
 */
export function talkAudioSession(): void {
  const session = (navigator as Navigator & { audioSession?: { type: string } }).audioSession;
  if (!session) return;
  try {
    session.type = "play-and-record";
  } catch {
    // an older iOS: nothing to set
  }
}

export class TalkClient {
  private socket: WebSocket | null = null;
  private stream: MediaStream | null = null;
  private context: AudioContext | null = null;
  private processor: ScriptProcessorNode | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private playing = new Set<AudioBufferSourceNode>();
  private nextTime = 0;
  private ready = false;
  private muted = false; // F-39: «Стоп» pressed: audio still on its way is not played
  private volume: GainNode | null = null; // F-39: every answer plays through it
  private duckTimer: ReturnType<typeof setTimeout> | null = null;
  private micFrom = 0;

  constructor(
    private onEvent: (event: TalkEvent) => void,
    private onSpeaking: (speaking: boolean) => void,
  ) {}

  /**
   * Opens the microphone, then the conversation. `resume` continues a paused conversation; `touched`
   * is false when it is started without a button press (coming back to the app).
   */
  async start(
    workspaceId: string,
    language: SpeechLanguage,
    resume: string | null = null,
    touched = true,
    unplayed = 0,
  ): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia) throw new MicrophoneError("mic_unavailable");
    talkAudioSession();
    try {
      const asked = navigator.mediaDevices.getUserMedia({ audio: AUDIO_CONSTRAINTS });
      // without a touch iOS may never answer (F-29, 2nd check): then ask for one press
      if (touched) {
        this.stream = await asked;
      } else {
        let late = false;
        void asked.then((stream) => late && stream.getTracks().forEach((track) => track.stop())).catch(() => undefined);
        const timeout = wait(MIC_WAIT_MS).then(() => {
          late = true;
          throw new NeedsTouch();
        });
        this.stream = await Promise.race([asked, timeout]);
      }
    } catch (error) {
      if (error instanceof NeedsTouch) throw error;
      const name = error instanceof DOMException ? error.name : "";
      if (!touched && name === "NotAllowedError") throw new NeedsTouch();
      throw new MicrophoneError(name === "NotAllowedError" || name === "SecurityError" ? "mic_denied" : "mic_unavailable");
    }
    this.context = new AudioContext();
    // without a touch iOS may leave the sound suspended (and resume() may never settle)
    await Promise.race([this.context.resume(), wait(1000)]);
    if (!touched && this.context.state !== "running") {
      this.release();
      throw new NeedsTouch();
    }
    this.source = this.context.createMediaStreamSource(this.stream);
    this.processor = this.context.createScriptProcessor(4096, 1, 1);
    const rate = this.context.sampleRate;
    this.processor.onaudioprocess = (event) => {
      if (!this.ready || this.socket?.readyState !== WebSocket.OPEN) return;
      if ((this.context?.currentTime ?? 0) < this.micFrom) return;
      this.socket.send(toPcm16(resample(event.inputBuffer.getChannelData(0), rate, TALK_RATE)));
    };
    this.source.connect(this.processor);
    this.processor.connect(this.context.destination);
    this.volume = this.context.createGain();
    this.volume.connect(this.context.destination);

    const scheme = window.location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${scheme}://${window.location.host}/api/v1/voice/talk`);
    socket.binaryType = "arraybuffer";
    this.socket = socket;
    socket.onopen = () => socket.send(JSON.stringify({ type: "auth", token: getSessionToken(), workspace_id: workspaceId, language, ...(resume ? { resume, unplayed_s: unplayed } : {}) }));
    socket.onmessage = (message) => {
      if (message.data instanceof ArrayBuffer) {
        if (!this.muted) this.play(message.data);
        return;
      }
      let event: TalkEvent;
      try {
        event = JSON.parse(String(message.data)) as TalkEvent;
      } catch {
        return;
      }
      if (event.type === "ready") {
        this.ready = true;
        this.micFrom = (this.context?.currentTime ?? 0) + MIC_SETTLE_S;
        // «Слушаю — говорите» only once the microphone's first second is over and the sound really
        // goes to the laptop: words said earlier were lost («Сколько» of «Сколько планет…», F-29)
        setTimeout(() => {
          if (this.socket === socket) this.onEvent({ type: "listening" });
        }, MIC_SETTLE_S * 1000);
      }
      if (event.type === "interrupt") {
        this.stopPlaying();
        this.muted = false; // the laptop stopped the answer: what comes next is a new answer
        this.setVolume(1);
      }
      if (event.type === "duck") {
        this.setVolume(DUCK_VOLUME);
        this.duckTimer = setTimeout(() => this.setVolume(1), DUCK_MAX_MS);
      }
      if (event.type === "unduck") this.setVolume(1);
      this.onEvent(event);
    };
    socket.onclose = (close) => {
      this.release();
      this.onEvent({ type: "closed", code: close.code });
    };
  }

  /**
   * The «Стоп» button (F-39): silent at once, here on the phone, without waiting for speech
   * recognition; the laptop stops the answer and keeps its heard part for «продолжи».
   */
  stop(): void {
    this.stopPlaying();
    if (this.socket?.readyState !== WebSocket.OPEN) return;
    this.muted = true;
    this.socket.send(JSON.stringify({ type: "stop" }));
  }

  /** The owner's answer to an on-screen question: the only way an action is confirmed. */
  answer(id: string, ok: boolean): void {
    this.socket?.send(JSON.stringify({ type: "confirm", id, ok }));
  }

  /**
   * «Закончить» (F-34): the microphone and the sound go off at once; the laptop saves the text and
   * closes OpenAI in the background, then closes this connection.
   */
  end(): void {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify({ type: "end" }));
    else this.socket?.close();
    this.release();
  }

  /**
   * The app went to the background: tell the laptop how much of the answer was not heard, then go
   * quiet. Returns those seconds: iOS may send the message late, so they go with the resume as well.
   */
  pause(): number {
    const socket = this.socket;
    const unplayed = this.context ? Math.max(0, this.nextTime - this.context.currentTime) : 0;
    if (socket) {
      socket.onmessage = null;
      socket.onclose = null;
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "pause", unplayed_s: unplayed }));
      socket.close();
    }
    this.socket = null;
    this.release();
    return unplayed;
  }

  /** Closing for good: the conversation is ended, not paused. */
  close(): void {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify({ type: "end" }));
    this.socket?.close();
    this.release();
  }

  private play(buffer: ArrayBuffer): void {
    const context = this.context;
    if (!context) return;
    const samples = fromPcm16(buffer);
    if (!samples.length) return;
    const audio = context.createBuffer(1, samples.length, TALK_RATE);
    audio.copyToChannel(samples, 0);
    const node = context.createBufferSource();
    node.buffer = audio;
    node.connect(this.volume ?? context.destination);
    const at = Math.max(context.currentTime + 0.02, this.nextTime);
    node.start(at);
    this.nextTime = at + audio.duration;
    this.playing.add(node);
    this.onSpeaking(true);
    node.onended = () => {
      this.playing.delete(node);
      if (!this.playing.size) this.onSpeaking(false);
    };
  }

  private setVolume(level: number): void {
    if (this.duckTimer) clearTimeout(this.duckTimer);
    this.duckTimer = null;
    if (this.volume && this.context) this.volume.gain.setValueAtTime(level, this.context.currentTime);
  }

  private stopPlaying(): void {
    for (const node of this.playing) {
      try {
        node.stop();
      } catch {
        // already stopped
      }
    }
    this.playing.clear();
    this.nextTime = 0;
    this.onSpeaking(false);
  }

  private release(): void {
    this.ready = false;
    this.stopPlaying();
    if (this.processor) this.processor.onaudioprocess = null;
    this.source?.disconnect();
    this.processor?.disconnect();
    this.setVolume(1);
    this.volume?.disconnect();
    this.volume = null;
    this.stream?.getTracks().forEach((track) => track.stop());
    void this.context?.close().catch(() => undefined);
    this.stream = null;
    this.context = null;
    this.processor = null;
    this.source = null;
  }
}
