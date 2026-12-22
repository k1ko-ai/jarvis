/** The «Разговор» button next to the microphone (Phase 3V-3): opens a live voice conversation.
 * F-29: if a conversation was paused less than 30 minutes ago, it opens again by itself. */
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { useTalkSettings } from "../api/talk";
import { useKillSwitchActive } from "../components/EmergencyStop";
import { useToast } from "../components/Toasts";
import { readPausedTalk, TalkPanel } from "../pages/TalkPanel";
import { useWorkspace } from "../workspace/WorkspaceProvider";
import { savedLanguage } from "./MicButton";
import { useLaptopUnreachable } from "./useVoice";

export function TalkButton() {
  const { t } = useTranslation();
  const { current } = useWorkspace();
  const toast = useToast();
  const settings = useTalkSettings();
  const stopped = useKillSwitchActive();
  const unreachable = useLaptopUnreachable();
  const [, setParams] = useSearchParams();
  // F-29: a conversation paused before the page was drawn again opens again by itself
  const [resume, setResume] = useState(readPausedTalk);
  const [open, setOpen] = useState(resume !== null);
  const resumeHere = resume && resume.workspaceId === current?.id ? resume : null;

  const block = unreachable ? "offline" : stopped ? "stopped" : current?.contains_client_pii ? "client_data"
    : settings.isLoading ? "loading" : !settings.data?.ready ? "not_configured" : null;
  const why = block === "not_configured" ? t("talk.errors.talk_not_configured") : block ? t(`voice.blocked.${block}`) : t("talk.button");
  // F-31: in a client workspace the button stays pressable (grey), so the iPhone can show why
  const clientData = block === "client_data";

  return (
    <>
      <button type="button" className="icon-btn" aria-label={t("talk.button")} title={why}
        disabled={(block !== null && !clientData) || !current} aria-disabled={clientData || undefined} onClick={() => {
        if (clientData) return toast.show(why);
        setResume(null);
        setOpen(true);
      }} data-testid="talk-button">
        🎧︎
      </button>
      {open && current && (!resume || resumeHere) && (
        <TalkPanel
          workspaceId={current.id}
          language={savedLanguage()}
          resume={resumeHere}
          onClose={(conversationId) => {
            setOpen(false);
            setResume(null);
            if (conversationId) setParams({ c: conversationId, w: current.id });
          }}
        />
      )}
    </>
  );
}
