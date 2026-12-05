import HealthIndicator from "./components/HealthIndicator";

export default function App() {
  return (
    <main className="shell">
      <section className="status-card" aria-labelledby="app-title">
        <p className="eyebrow">PERSONAL AI OPERATING SYSTEM</p>
        <h1 id="app-title">JARVIS 2.0</h1>
        <p className="description">Foundation status</p>
        <HealthIndicator />
      </section>
    </main>
  );
}
