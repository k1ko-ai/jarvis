import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useDevices, useSettings } from "../api/hooks";
import type { Device, Page, Settings, Workspace } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { EmergencyStopButton } from "../components/EmergencyStop";
import { ConfirmDialog, Modal } from "../components/Modal";
import { useErrorText, useToast } from "../components/Toasts";
import { setLanguage } from "../i18n";
import { useFormatDate } from "../lib/format";
import { WorkspaceForm, type WorkspaceDraft } from "../workspace/WorkspaceForm";
import { isIosBrowserTab } from "../lib/ios";
import { measureScreen, type ScreenInfo } from "../lib/screen";
import { useOffline } from "../offline/OfflineProvider";
import { AddDeviceDialog } from "./AddDeviceDialog";
import { OfflineSection } from "./OfflineSection";
import { TalkSection } from "./TalkSection";
import { VoiceSection } from "./VoiceSection";

const FALLBACK_ZONES = ["Asia/Tashkent", "Asia/Dubai", "Europe/Moscow", "Europe/Istanbul", "Europe/Berlin", "Europe/London", "UTC", "America/New_York"];

function timeZones(): string[] {
  try {
    const zones = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone");
    return zones?.length ? zones : FALLBACK_ZONES;
  } catch {
    return FALLBACK_ZONES;
  }
}

export default function SettingsPage() {
  const { t } = useTranslation();
  return (
    <div className="page">
      <h1 className="page__title">{t("settings.title")}</h1>
      <p className="small muted" data-testid="build">{t("settings.build", { build: __BUILD__ })}</p>
      <section className="panel">
        <div className="page__head">
          <h2>{t("ai.title")}</h2>
          <Link className="btn btn--small" to="/settings/ai">{t("ai.title")} →</Link>
        </div>
        <p className="small muted">{t("ai.intro")}</p>
      </section>
      <section className="panel">
        <div className="page__head">
          <h2>{t("map.title")}</h2>
          <Link className="btn btn--small" to="/settings/map" data-testid="open-map">{t("map.open")} →</Link>
        </div>
        <p className="small muted">{t("map.short")}</p>
      </section>
      <section className="panel">
        <div className="page__head">
          <h2>{t("profile.title")}</h2>
          <Link className="btn btn--small" to="/settings/profile" data-testid="open-profile">{t("profile.open")} →</Link>
        </div>
        <p className="small muted">{t("profile.short")}</p>
      </section>
      <section className="panel">
        <div className="page__head">
          <h2>{t("learning.title")}</h2>
          <Link className="btn btn--small" to="/settings/learning" data-testid="open-learning">{t("learning.open")} →</Link>
        </div>
        <p className="small muted">{t("learning.short")}</p>
      </section>
      <section className="panel">
        <div className="page__head">
          <h2>{t("backup.title")}</h2>
          <Link className="btn btn--small" to="/settings/backup">{t("backup.title")} →</Link>
        </div>
        <p className="small muted">{t("backup.intro")}</p>
      </section>
      <GeneralSection />
      <PinSection />
      <SecuritySection />
      <DevicesSection />
      <OfflineSection />
      <VoiceSection />
      <TalkSection />
      <WorkspacesSection />
    </div>
  );
}

function GeneralSection() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { setAutoLockMinutes } = useAuth();
  const settings = useSettings();
  const zones = useMemo(() => timeZones(), []);
  const [draft, setForm] = useState<Settings | null>(null);
  const form = draft ?? settings.data ?? null;

  const save = useMutation({
    mutationFn: (body: Partial<Settings>) => api<Settings>("/settings", { method: "PUT", body }),
    onSuccess: (data) => {
      queryClient.setQueryData(["settings"], data);
      setForm(data);
      setLanguage(data.language);
      setAutoLockMinutes(data.auto_lock_minutes);
      toast.show(t("app.saved"), "ok");
    },
    onError: toast.error,
  });

  if (!form) return <section className="panel"><p className="muted">{t("app.loading")}</p></section>;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!form) return;
    save.mutate({ display_name: form.display_name, language: form.language, timezone: form.timezone, auto_lock_minutes: form.auto_lock_minutes });
  }

  return (
    <section className="panel" aria-labelledby="general-title">
      <h2 id="general-title">{t("settings.general")}</h2>
      <form className="stack" onSubmit={submit}>
        <label className="field"><span>{t("settings.displayName")}</span>
          <input maxLength={64} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
        </label>
        <div className="row">
          <label className="field"><span>{t("settings.language")}</span>
            <select value={form.language} onChange={(e) => setForm({ ...form, language: e.target.value as Settings["language"] })}>
              <option value="ru">Русский</option>
              <option value="uz">O‘zbekcha</option>
              <option value="en">English</option>
            </select>
          </label>
          <label className="field"><span>{t("settings.autoLock")}</span>
            <input type="number" min={1} max={240} value={form.auto_lock_minutes}
              onChange={(e) => setForm({ ...form, auto_lock_minutes: Number(e.target.value) })} />
          </label>
        </div>
        <label className="field"><span>{t("settings.timezone")}</span>
          <select value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })}>
            {(zones.includes(form.timezone) ? zones : [form.timezone, ...zones]).map((z) => <option key={z} value={z}>{z}</option>)}
          </select>
        </label>
        <div><button type="submit" className="btn btn--primary" disabled={save.isPending}>{t("app.save")}</button></div>
      </form>
    </section>
  );
}

function PinSection() {
  const { t } = useTranslation();
  const toast = useToast();
  const errorText = useErrorText();
  const [oldPin, setOldPin] = useState("");
  const [newPin, setNewPin] = useState("");
  const offline = useOffline();
  const change = useMutation({
    mutationFn: () => api("/auth/pin", { method: "POST", body: { old_pin: oldPin, new_pin: newPin } }),
    onSuccess: () => {
      offline.rememberPin(newPin); // the offline cache moves to a key from the new PIN
      setOldPin(""); setNewPin(""); toast.show(t("settings.pinChanged"), "ok");
    },
  });
  const digits = (v: string) => v.replace(/\D/g, "");
  return (
    <section className="panel" aria-labelledby="pin-title">
      <h2 id="pin-title">{t("settings.pin")}</h2>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); change.mutate(); }}>
        <div className="row">
          <label className="field"><span>{t("settings.currentPin")}</span>
            <input type="password" inputMode="numeric" autoComplete="off" maxLength={12} value={oldPin} onChange={(e) => setOldPin(digits(e.target.value))} />
          </label>
          <label className="field"><span>{t("settings.newPin")}</span>
            <input type="password" inputMode="numeric" autoComplete="off" maxLength={12} value={newPin} onChange={(e) => setNewPin(digits(e.target.value))} />
          </label>
        </div>
        {change.isError && <p className="form-error" role="alert">{errorText(change.error)}</p>}
        <div><button type="submit" className="btn" disabled={oldPin.length < 4 || newPin.length < 4 || change.isPending}>{t("settings.changePin")}</button></div>
      </form>
    </section>
  );
}

function SecuritySection() {
  const { t } = useTranslation();
  const { lock } = useAuth();
  const toast = useToast();
  const [result, setResult] = useState<string | null>(null);
  const verify = useMutation({
    mutationFn: () => api<{ ok: boolean; checked: number; broken_at?: number }>("/audit/verify"),
    onSuccess: (r) => setResult(r.ok ? t("settings.verifyOk", { count: r.checked }) : t("settings.verifyBroken", { id: r.broken_at })),
    onError: toast.error,
  });
  return (
    <section className="panel" aria-labelledby="sec-title">
      <h2 id="sec-title">{t("settings.security")}</h2>
      <div className="actions-row">
        <EmergencyStopButton />
        <button type="button" className="btn" disabled={verify.isPending} onClick={() => verify.mutate()}>{t("settings.verify")}</button>
        <button type="button" className="btn" onClick={() => void lock()}>{t("auth.lockNow")}</button>
      </div>
      {result && <p className={verify.data?.ok ? "ok-text" : "form-error"} role="status">{result}</p>}
    </section>
  );
}

function DevicesSection() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { signOutRevoked } = useAuth();
  const formatDate = useFormatDate();
  const devices = useDevices();
  const [renaming, setRenaming] = useState<Device | null>(null);
  const [revoking, setRevoking] = useState<Device | null>(null);
  const [adding, setAdding] = useState(false);
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["devices"] });

  const revoke = useMutation({
    mutationFn: (device: Device) => api<Device>(`/devices/${device.id}/revoke`, { method: "POST" }),
    onSuccess: (device) => {
      setRevoking(null);
      if (device.current) signOutRevoked();
      else void refresh();
    },
    onError: toast.error,
  });

  return (
    <section className="panel" aria-labelledby="dev-title">
      <div className="page__head">
        <h2 id="dev-title">{t("settings.devices")}</h2>
        <button type="button" className="btn btn--small" disabled={!devices.data} onClick={() => setAdding(true)}>+ {t("settings.addDevice")}</button>
      </div>
      {isIosBrowserTab() && <p className="muted small">{t("settings.installIos")}</p>}
      <ScreenLine />
      <ul className="device-list">
        {devices.data?.items.map((device) => (
          <li key={device.id} className={device.revoked_at ? "device device--revoked" : "device"}>
            <div>
              <p className="device__name">{device.name} {device.current && <span className="tag">{t("settings.thisDevice")}</span>}</p>
              <p className="muted small">
                {device.revoked_at ? `${t("settings.revoked")} ${formatDate(device.revoked_at)}` : `${t("settings.lastSeen")}: ${formatDate(device.last_seen_at)}`}
              </p>
            </div>
            {!device.revoked_at && (
              <div className="card__actions">
                <button type="button" className="btn btn--small" onClick={() => setRenaming(device)}>{t("settings.rename")}</button>
                <button type="button" className="btn btn--small btn--ghost-danger" onClick={() => setRevoking(device)}>{t("settings.revoke")}</button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {adding && (
        <AddDeviceDialog
          knownIds={(devices.data?.items ?? []).map((d) => d.id)}
          onClose={() => { setAdding(false); void refresh(); }}
        />
      )}
      {renaming && <RenameDialog device={renaming} onClose={() => setRenaming(null)} onDone={() => { setRenaming(null); void refresh(); }} />}
      {revoking && (
        <ConfirmDialog
          title={t("settings.revoke")}
          text={revoking.current ? `${t("settings.revokeConfirm")} ${t("settings.revokeSelf")}` : t("settings.revokeConfirm")}
          confirmLabel={t("settings.revoke")}
          danger
          busy={revoke.isPending}
          onClose={() => setRevoking(null)}
          onConfirm={() => revoke.mutate(revoking)}
        />
      )}
    </section>
  );
}

/** F-8: what this device reports about its screen, for a photo from the iPhone Home Screen app. */
function ScreenLine() {
  const { t } = useTranslation();
  const [info, setInfo] = useState<ScreenInfo | null>(null);
  useEffect(() => {
    const update = () => setInfo(measureScreen());
    update();
    window.addEventListener("resize", update);
    window.addEventListener("orientationchange", update);
    return () => {
      window.removeEventListener("resize", update);
      window.removeEventListener("orientationchange", update);
    };
  }, []);
  if (!info) return null;
  return (
    <p className="muted small" data-testid="screen-info">
      {t("settings.screen", {
        standalone: t(info.standalone ? "settings.screenYes" : "settings.screenNo"),
        top: info.top,
        bottom: info.bottom,
        ww: info.window.width,
        wh: info.window.height,
        sw: info.screen.width,
        sh: info.screen.height,
      })}
    </p>
  );
}

function RenameDialog({ device, onClose, onDone }: { device: Device; onClose(): void; onDone(): void }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [name, setName] = useState(device.name);
  const rename = useMutation({
    mutationFn: () => api(`/devices/${device.id}`, { method: "PATCH", body: { name: name.trim() } }),
    onSuccess: onDone,
  });
  return (
    <Modal title={t("settings.rename")} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); rename.mutate(); }}>
        <label className="field"><span>{t("ws.name")}</span>
          <input required autoFocus maxLength={64} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        {rename.isError && <p className="form-error">{errorText(rename.error)}</p>}
        <button type="submit" className="btn btn--primary" disabled={!name.trim() || rename.isPending}>{t("app.save")}</button>
      </form>
    </Modal>
  );
}

function WorkspacesSection() {
  const { t } = useTranslation();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<Workspace | "new" | null>(null);
  // Prefix ["workspaces"] is shared with the workspace switcher, so one invalidation refreshes both.
  const allQuery = useQuery({
    queryKey: ["workspaces", "all"],
    queryFn: () => api<Page<Workspace>>("/workspaces?include_archived=true"),
  });
  const all = allQuery.data?.items ?? null;
  useEffect(() => {
    if (allQuery.error) toast.error(allQuery.error);
  }, [allQuery.error, toast]);
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["workspaces"] });
  };

  async function submit(draft: WorkspaceDraft) {
    if (editing === "new") await api("/workspaces", { method: "POST", body: draft });
    else if (editing) await api(`/workspaces/${editing.id}`, { method: "PATCH", body: draft });
    setEditing(null);
    toast.show(t("app.saved"), "ok");
    await refresh();
  }

  async function toggleArchive(workspace: Workspace) {
    try {
      await api(`/workspaces/${workspace.id}/archive?archived=${!workspace.archived}`, { method: "POST" });
      await refresh();
    } catch (e) {
      toast.error(e);
    }
  }

  return (
    <section className="panel" aria-labelledby="ws-title">
      <div className="page__head">
        <h2 id="ws-title">{t("settings.workspaces")}</h2>
        <button type="button" className="btn btn--small" onClick={() => setEditing("new")}>+ {t("ws.new")}</button>
      </div>
      <ul className="device-list">
        {all?.map((workspace) => (
          <li key={workspace.id} className={workspace.archived ? "device device--revoked" : "device"}>
            <div>
              <p className="device__name"><span className="ws-switch__dot" style={{ background: workspace.color }} /> {workspace.name}</p>
              <p className="muted small">
                {t(`ws.kinds.${workspace.kind}`)}
                {workspace.contains_client_pii && " · CG-1"}
                {workspace.archived && ` · ${t("ws.archived")}`}
              </p>
            </div>
            <div className="card__actions">
              <button type="button" className="btn btn--small" onClick={() => setEditing(workspace)}>{t("app.edit")}</button>
              {workspace.kind !== "personal" && (
                <button type="button" className="btn btn--small" onClick={() => void toggleArchive(workspace)}>
                  {workspace.archived ? t("ws.unarchive") : t("ws.archive")}
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {editing && (
        <WorkspaceForm
          title={editing === "new" ? t("ws.new") : t("app.edit")}
          initial={editing === "new" ? undefined : editing}
          onClose={() => setEditing(null)}
          onSubmit={submit}
        />
      )}
    </section>
  );
}
