import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Device, Page } from "../api/types";
import { Modal } from "../components/Modal";
import { QrCode } from "../components/QrCode";
import { useErrorText, useToast } from "../components/Toasts";

interface Pairing { code: string; url: string; expires_in_s: number; remote_access: "tailnet" | "off" }

function mmss(seconds: number): string {
  const s = Math.max(0, Math.ceil(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Settings → Devices → "Add device": PIN → one-time code as QR and link (5 minutes, single use). */
export function AddDeviceDialog({ knownIds, onClose }: { knownIds: string[]; onClose(): void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const errorText = useErrorText();
  const [pin, setPin] = useState("");
  const [pairing, setPairing] = useState<Pairing | null>(null);
  const [deadline, setDeadline] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const [known] = useState(() => new Set(knownIds)); // devices before the dialog opened

  const start = useMutation({
    mutationFn: () => api<Pairing>("/devices/pairing", { method: "POST", body: { pin } }),
    onSuccess: (result) => {
      setPin("");
      setPairing(result);
      setDeadline(Date.now() + result.expires_in_s * 1000);
      setNow(Date.now());
    },
  });

  const left = (deadline - now) / 1000;
  const live = pairing !== null && left > 0;

  useEffect(() => {
    if (!pairing) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [pairing]);

  // While the code is live, watch for the new device so the owner sees it connect.
  const devices = useQuery({
    queryKey: ["devices"],
    queryFn: () => api<Page<Device>>("/devices"),
    refetchInterval: live ? 2000 : false,
  });
  // Only a device that appeared after the code was issued counts (never the one in use here).
  const paired = pairing ? devices.data?.items.find((d) => !known.has(d.id) && !d.revoked_at) : undefined;
  useEffect(() => {
    if (paired) {
      toast.show(t("settings.addDevicePaired", { name: paired.name }), "ok");
      onClose();
    }
  }, [paired, onClose, t, toast]);

  // Closing the dialog cancels a code that was not used.
  useEffect(() => () => void api("/devices/pairing", { method: "DELETE" }).catch(() => undefined), []);

  function submit(event: FormEvent) {
    event.preventDefault();
    start.mutate();
  }

  async function copy() {
    if (!pairing) return;
    try {
      await navigator.clipboard.writeText(pairing.url);
      toast.show(t("settings.addDeviceCopied"), "ok");
    } catch (error) {
      toast.error(error);
    }
  }

  return (
    <Modal title={t("settings.addDevice")} onClose={onClose}>
      {!pairing && (
        <form className="stack" onSubmit={submit}>
          <p className="small">{t("settings.addDeviceIntro")}</p>
          <label className="field"><span>{t("auth.pin")}</span>
            <input type="password" inputMode="numeric" autoComplete="off" required autoFocus maxLength={12} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
          </label>
          {start.isError && <p className="form-error">{errorText(start.error)}</p>}
          <button type="submit" className="btn btn--primary" disabled={pin.length < 4 || start.isPending}>{t("settings.addDeviceGetCode")}</button>
        </form>
      )}
      {pairing && (
        <div className="stack pairing">
          {pairing.remote_access === "off" && <p className="form-error">{t("settings.addDeviceNoTailnet")}</p>}
          {live ? (
            <>
              <QrCode text={pairing.url} label={t("settings.addDevice")} />
              <p className="small">{t("settings.addDeviceScan")}</p>
              <p className="muted small" aria-live="polite">{t("settings.addDeviceExpiresIn", { time: mmss(left) })}</p>
              <button type="button" className="btn btn--small" onClick={() => void copy()}>{t("settings.addDeviceCopy")}</button>
            </>
          ) : (
            <>
              <p className="form-error">{t("settings.addDeviceExpired")}</p>
              <button type="button" className="btn btn--primary" onClick={() => setPairing(null)}>{t("settings.addDeviceNewCode")}</button>
            </>
          )}
        </div>
      )}
    </Modal>
  );
}
