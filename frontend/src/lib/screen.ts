/** What the device reports about its screen (F-8): shown in Settings so the owner can send a photo
 *  of the real values from the iPhone Home Screen app, which tests cannot emulate. */
export interface ScreenInfo {
  standalone: boolean;
  top: number;
  bottom: number;
  window: { width: number; height: number };
  screen: { width: number; height: number };
}

/** The safe-area insets as the browser computes them: a hidden probe padded by env(). */
function safeAreas(): { top: number; bottom: number } {
  const probe = document.createElement("div");
  probe.style.cssText =
    "position:fixed;visibility:hidden;pointer-events:none;" +
    "padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)";
  document.body.appendChild(probe);
  const style = getComputedStyle(probe);
  const result = { top: Math.round(parseFloat(style.paddingTop) || 0), bottom: Math.round(parseFloat(style.paddingBottom) || 0) };
  probe.remove();
  return result;
}

export function measureScreen(): ScreenInfo {
  const standalone =
    (navigator as { standalone?: boolean }).standalone === true || window.matchMedia?.("(display-mode: standalone)").matches === true;
  return {
    standalone,
    ...safeAreas(),
    window: { width: window.innerWidth, height: window.innerHeight },
    screen: { width: window.screen.width, height: window.screen.height },
  };
}
