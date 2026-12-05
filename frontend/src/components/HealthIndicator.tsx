import { useEffect, useState } from "react";

type HealthState = "checking" | "ok" | "unavailable";

type HealthIndicatorProps = {
  endpoint?: string;
};

export default function HealthIndicator({
  endpoint = "http://127.0.0.1:8000/api/v1/health",
}: HealthIndicatorProps) {
  const [state, setState] = useState<HealthState>("checking");
  const [detail, setDetail] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    fetch(endpoint, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return (await response.json()) as { status?: string; db?: string };
      })
      .then((health) => {
        if (health.status !== "ok" || health.db !== "ok") {
          throw new Error("Backend or SQLite reports degraded health");
        }
        setState("ok");
        setDetail("Backend and SQLite are available");
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setState("unavailable");
        setDetail(error instanceof Error ? error.message : "Unknown connection error");
      });

    return () => controller.abort();
  }, [endpoint]);

  return (
    <div className={`health health--${state}`} role="status" aria-live="polite">
      <span className="health__dot" aria-hidden="true" />
      <span className="health__label">
        {state === "checking" && "Checking backend…"}
        {state === "ok" && "Backend online"}
        {state === "unavailable" && "Backend unavailable"}
      </span>
      {detail && <span className="health__detail">{detail}</span>}
    </div>
  );
}
