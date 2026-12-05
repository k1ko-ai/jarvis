import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { useSystemStatus } from "../api/hooks";
import type { SystemStatus } from "../api/types";
import { Modal } from "./Modal";
import { useErrorText, useToast } from "./Toasts";

export function useKillSwitchActive(): boolean {
  return useSystemStatus().data?.kill_switch.active ?? false;
}

/** Always-visible red button. While active it turns into "Resume" (PIN required). */
export function EmergencyStopButton() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const active = useKillSwitchActive();
  const [resumeOpen, setResumeOpen] = useState(false);

  const kill = useMutation({
    mutationFn: () => api<SystemStatus>("/system/kill", { method: "POST" }),
    onSuccess: (status) => {
      queryClient.setQueryData(["system"], status);
      void queryClient.invalidateQueries({ queryKey: ["health"] });
      toast.show(t("stop.done"), "error");
    },
    onError: toast.error,
  });

  if (active) {
    return (
      <>
        <button type="button" className="btn btn--stop btn--stop-active" onClick={() => setResumeOpen(true)}>
          <span className="stop-dot" aria-hidden="true" />
          {t("stop.resume")}
        </button>
        {resumeOpen && <ResumeDialog onClose={() => setResumeOpen(false)} />}
      </>
    );
  }
  return (
    <button type="button" className="btn btn--stop" disabled={kill.isPending} onClick={() => kill.mutate()} title={t("stop.button")}>
      <span className="stop-dot" aria-hidden="true" />
      <span className="btn--stop__label">{t("stop.button")}</span>
    </button>
  );
}

function ResumeDialog({ onClose }: { onClose(): void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const errorText = useErrorText();
  const queryClient = useQueryClient();
  const [pin, setPin] = useState("");
  const resume = useMutation({
    mutationFn: () => api<SystemStatus>("/system/resume", { method: "POST", body: { pin } }),
    onSuccess: (status) => {
      queryClient.setQueryData(["system"], status);
      void queryClient.invalidateQueries({ queryKey: ["health"] });
      toast.show(t("stop.resumed"), "ok");
      onClose();
    },
    onError: () => setPin(""),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    resume.mutate();
  }

  return (
    <Modal title={t("stop.resumeTitle")} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <p className="muted">{t("stop.resumeHint")}</p>
        <label className="field">
          <span>{t("auth.pin")}</span>
          <input type="password" inputMode="numeric" autoComplete="off" autoFocus maxLength={12} value={pin}
            onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
        </label>
        {resume.isError && <p className="form-error" role="alert">{errorText(resume.error)}</p>}
        <button type="submit" className="btn btn--primary" disabled={pin.length < 4 || resume.isPending}>{t("stop.resume")}</button>
      </form>
    </Modal>
  );
}

export function KillSwitchBanner() {
  const { t } = useTranslation();
  return useKillSwitchActive() ? <div className="banner banner--danger" role="alert">{t("stop.active")}</div> : null;
}
