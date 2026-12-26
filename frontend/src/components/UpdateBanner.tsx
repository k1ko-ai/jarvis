/** F-49: «Вышла новая версия JARVIS — Обновить» on every screen when the laptop serves a newer build. */
import { useTranslation } from "react-i18next";
import { useAutoReload, useNewVersion } from "../lib/version";

export function UpdateBanner() {
  const { t } = useTranslation();
  const fresh = useNewVersion(__BUILD_ID__, import.meta.env.PROD);
  useAutoReload(fresh);
  if (!fresh) return null;
  return (
    <p className="banner banner--ok update-banner" role="status" data-testid="update-banner">
      {t("app.newVersion")}{" "}
      <button type="button" className="btn btn--small" onClick={() => window.location.reload()} data-testid="update-reload">{t("app.reload")}</button>
    </p>
  );
}
