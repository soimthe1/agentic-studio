import { Bell, Copy } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api";

/** For agents that start when an alert arrives: the address another system calls, with a copyable example.
 *  Shown only for such agents (the API answers 404 for the rest). A new key stops the old address at once. */
export function AlertAddress({ agentId, canChange }: { agentId: string; canChange: boolean }) {
  const { t } = useTranslation();
  const [state, setState] = useState<{ ready: boolean; url: string | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { api.alertAddress(agentId).then(setState).catch(() => setState(null)); }, [agentId]);
  if (!state) return null;
  async function make() {
    if (state?.ready && !confirm(t("alerts.newKeyConfirm"))) return;
    setBusy(true); setErr("");
    try { setState(await api.newAlertKey(agentId)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  const example = state.url ? `curl -X POST "${state.url}" -H "Content-Type: application/json" -d '{"text": "WEB02 is down"}'` : "";
  return (
    <section className="card alert-address" aria-label={t("alerts.title")}>
      <h3><Bell size={16} aria-hidden="true" /> {t("alerts.title")}</h3>
      <p className="help">{t("alerts.lead")}</p>
      {state.ready && state.url ? (
        <>
          <div className="copy-row"><code dir="ltr">{state.url}</code>
            <button className="icon-btn" title={t("alerts.copy")} aria-label={t("alerts.copy")} onClick={() => void navigator.clipboard.writeText(state.url!)}><Copy size={16} /></button></div>
          <details><summary>{t("alerts.example")}</summary><pre dir="ltr">{example}</pre></details>
          <small className="help">{t("alerts.keepSecret")}</small>
        </>
      ) : <p>{t("alerts.notYet")}</p>}
      {err && <p className="notice err" role="alert">{err}</p>}
      {canChange && <button className="btn" disabled={busy} onClick={make}>{state.ready ? t("alerts.newKey") : t("alerts.make")}</button>}
    </section>
  );
}
