import { Component, type ErrorInfo, type ReactNode } from "react";
import i18n from "../i18n";

interface State { failed: boolean }

/** A rendering error in one screen never takes the whole UI down. */
export default class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, State> {
  state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("UI error", error.name, info.componentStack?.split("\n")[1]);
  }

  componentDidUpdate(previous: { resetKey?: string }): void {
    if (previous.resetKey !== this.props.resetKey && this.state.failed) this.setState({ failed: false });
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="panel center-text" role="alert">
        <p>{i18n.t("app.error")}</p>
        <button type="button" className="btn" onClick={() => this.setState({ failed: false })}>{i18n.t("app.retry")}</button>
      </div>
    );
  }
}
