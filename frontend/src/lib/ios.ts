/** iPhone/iPad in a Safari tab, not in the app installed on the Home Screen.
 *  The installed app keeps its own storage, separate from Safari (WebKit), so a device token
 *  saved in Safari is not seen by the installed app. */
export function isIosBrowserTab(): boolean {
  if (typeof navigator === "undefined") return false;
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent);
  const standalone =
    (navigator as { standalone?: boolean }).standalone === true || window.matchMedia?.("(display-mode: standalone)").matches === true;
  return ios && !standalone;
}

/** The pairing code from a pasted link (…#pair=CODE or …#launch=CODE) or the bare code. */
export function pairingCodeFrom(text: string): string | null {
  const trimmed = text.trim();
  const fromLink = trimmed.match(/[#&?](?:pair|launch)=([A-Za-z0-9_-]{8,128})/);
  if (fromLink) return fromLink[1];
  return /^[A-Za-z0-9_-]{8,128}$/.test(trimmed) ? trimmed : null;
}
