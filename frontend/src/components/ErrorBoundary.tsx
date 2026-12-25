import { Component, type ErrorInfo, type ReactNode } from "react";

/** Keeps a rendering failure from leaving a blank page. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("CloudForge view failed", error, info.componentStack);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="empty-state" role="alert">
        <h1>This page stopped working</h1>
        <p>Nothing was changed in your AWS account. Reload to try again, or go back to your projects.</p>
        <div className="badge-row">
          <button className="button button-primary" type="button" onClick={() => window.location.reload()}>
            Reload page
          </button>
          <a className="button button-secondary" href="/projects">Go to projects</a>
        </div>
      </div>
    );
  }
}
