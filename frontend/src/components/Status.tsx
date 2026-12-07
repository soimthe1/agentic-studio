import { Component, type ReactNode } from "react";
import i18n from "i18next";
import { useTranslation } from "react-i18next";

export function Loading() {
  const { t } = useTranslation();
  return <p className="empty" role="status">{t("loading")}</p>;
}

export function Failed({ message, retry }: { message: string; retry: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="empty" role="alert">
      <p className="error">{message}</p>
      <button className="btn" onClick={retry}>{t("retry")}</button>
    </div>
  );
}

export function Empty({ title, text, children }: { title: string; text: string; children?: React.ReactNode }) {
  return (
    <div className="empty">
      <b>{title}</b>
      <p>{text}</p>
      {children}
    </div>
  );
}


/** One page failing to draw must not blank the whole app: show what broke and a way back. Reset on navigation. */
export class PageGuard extends Component<{ children: ReactNode; resetKey: string }, { error: string }> {
  state = { error: "" };
  static getDerivedStateFromError(e: Error) { return { error: e.message || String(e) }; }
  componentDidUpdate(prev: { resetKey: string }) { if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: "" }); }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="empty" role="alert">
        <p className="error">{i18n.t("pageFailed")}</p>
        <small className="help" dir="ltr">{this.state.error}</small>
        <button className="btn" onClick={() => window.location.reload()}>{i18n.t("reload")}</button>
      </div>
    );
  }
}
