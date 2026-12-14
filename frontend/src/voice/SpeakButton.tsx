/** «Озвучить» / «Стоп» under a JARVIS reply (Phase 3V, acceptance 4). */
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { speak } from "../api/voice";
import { useToast } from "../components/Toasts";
import { useWorkspace } from "../workspace/WorkspaceProvider";
import { player } from "./player";
import type { VoiceBlock } from "./useVoice";

export function SpeakButton({ messageId, block }: { messageId: string; block: VoiceBlock | null }) {
  const { t } = useTranslation();
  const toast = useToast();
  const { current } = useWorkspace();
  const [playing, setPlaying] = useState(player.playingId === messageId);
  const [loading, setLoading] = useState(false);
  const request = useRef<AbortController | null>(null);

  useEffect(() => player.subscribe((id) => setPlaying(id === messageId)), [messageId]);
  useEffect(() => () => request.current?.abort(), []);

  const start = async () => {
    player.stop();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    try {
      const audio = await speak(current?.id, messageId, controller.signal);
      if (!controller.signal.aborted) await player.play(messageId, audio);
    } catch (error) {
      if (!(error instanceof DOMException && error.name === "AbortError")) toast.error(error);
    } finally {
      setLoading(false);
      request.current = null;
    }
  };
  const stop = () => {
    request.current?.abort();
    player.stop();
    setLoading(false);
  };

  if (playing || loading) {
    return (
      <button type="button" className="icon-btn is-on" aria-label={t("voice.stop")} title={t("voice.stop")} onClick={stop} data-testid="speak-stop">
        ■︎
      </button>
    );
  }
  const blocked = block !== null && block !== "loading";
  const title = blocked ? t(`voice.blocked.${block}`) : t("voice.speak");
  return (
    <button type="button" className="icon-btn" aria-label={title} title={title} disabled={block !== null} onClick={() => void start()} data-testid="speak-button">
      🔊︎
    </button>
  );
}
