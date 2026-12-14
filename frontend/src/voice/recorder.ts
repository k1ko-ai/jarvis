/**
 * Microphone recording for push-to-talk (Phase 3V). The microphone is opened only when start() is
 * called from a button press, and every track is stopped as soon as recording ends or fails, so the
 * system microphone indicator goes off at once (acceptance 7). Audio stays in memory.
 */
import { encodeWav, joinChunks, resample } from "./wav";

export type MicError = "mic_denied" | "mic_unavailable";

/** The first quarter second after the press is dropped: the tap and the microphone switching on (F-14). */
export const SKIP_SECONDS = 0.25;

/** Asked of the browser explicitly (F-14): cleaner voice in a noisy room. */
export const AUDIO_CONSTRAINTS: MediaTrackConstraints = {
  channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true,
};

export class MicrophoneError extends Error {
  constructor(public code: MicError) {
    super(code);
  }
}

export class Recorder {
  private stream: MediaStream | null = null;
  private context: AudioContext | null = null;
  private processor: ScriptProcessorNode | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private chunks: Float32Array[] = [];
  private skip = 0;

  get active(): boolean {
    return this.stream !== null;
  }

  async start(): Promise<void> {
    if (this.stream) return;
    if (!navigator.mediaDevices?.getUserMedia) throw new MicrophoneError("mic_unavailable");
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: AUDIO_CONSTRAINTS });
    } catch (error) {
      const name = error instanceof DOMException ? error.name : "";
      throw new MicrophoneError(name === "NotAllowedError" || name === "SecurityError" ? "mic_denied" : "mic_unavailable");
    }
    try {
      this.chunks = [];
      this.context = new AudioContext();
      await this.context.resume();
      this.skip = Math.round(this.context.sampleRate * SKIP_SECONDS);
      this.source = this.context.createMediaStreamSource(this.stream);
      // ScriptProcessorNode works in every browser JARVIS supports, iOS Safari included.
      this.processor = this.context.createScriptProcessor(4096, 1, 1);
      this.processor.onaudioprocess = (event) => {
        const data = event.inputBuffer.getChannelData(0);
        if (this.skip >= data.length) {
          this.skip -= data.length;
          return;
        }
        this.chunks.push(new Float32Array(data.subarray(this.skip)));
        this.skip = 0;
      };
      this.source.connect(this.processor);
      this.processor.connect(this.context.destination);
    } catch {
      this.release();
      throw new MicrophoneError("mic_unavailable");
    }
  }

  /** Stops recording, releases the microphone and returns the phrase as a WAV file. */
  stop(): Blob | null {
    const rate = this.context?.sampleRate ?? 0;
    const samples = joinChunks(this.chunks);
    this.release();
    if (!rate || samples.length === 0) return null;
    return new Blob([encodeWav(resample(samples, rate))], { type: "audio/wav" });
  }

  /** Drops the recording and releases the microphone. */
  cancel(): void {
    this.release();
  }

  private release(): void {
    if (this.processor) this.processor.onaudioprocess = null;
    this.processor?.disconnect();
    this.source?.disconnect();
    this.stream?.getTracks().forEach((track) => track.stop());
    void this.context?.close().catch(() => undefined);
    this.stream = null;
    this.context = null;
    this.processor = null;
    this.source = null;
    this.chunks = [];
  }
}
