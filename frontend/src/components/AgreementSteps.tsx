// The agreement before building: every decision the agent needs, as steps settled with clicks (no typing needed).
// The steps come from the server (agreement.py); Build opens only when every step is settled.
import { CheckCircle2, CircleDot, Info, OctagonAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Design, Prefs, Step, StepAction } from "../designApi";
import { useState } from "react";
import { ToolDrawer } from "./ToolDrawer";

type Props = {
  design: Design; busy: string; send: (text: string) => void; setPrefs: (p: Partial<Prefs>) => void;
  answer: (question: string, value: string) => void; focusComposer: () => void; confirm: () => void;
};

const ICON = { done: CheckCircle2, todo: CircleDot, blocked: OctagonAlert, info: Info } as const;

export function AgreementSteps({ design, busy, send, setPrefs, answer, focusComposer, confirm }: Props) {
  const { t } = useTranslation();
  const [drawer, setDrawer] = useState<{ need: string; canWrite: boolean } | null>(null);
  const steps = design.agreement ?? [];
  if (!steps.length) return null;
  const agreed = design.prefs?.agreed ?? [];
  const assumed = steps.filter((s) => s.kind === "template" && s.status === "done");
  const main = steps.filter((s) => !assumed.includes(s));
  const open = steps.filter((s) => s.status === "todo" || s.status === "blocked").length;
  const settled = steps.length - open;

  function act(s: Step, a: StepAction) {
    switch (a.do) {
      case "confirm": return confirm();
      case "agree": return setPrefs({ agreed: [...new Set([...agreed, s.id])] });
      case "pick": return setPrefs({ ...(a.value as Partial<Prefs>), agreed: [...new Set([...agreed, s.id])] });
      case "noskills": return setPrefs({ skills: [], agreed: [...new Set([...agreed, s.id])] });
      case "drop": return setPrefs({ capabilities: (design.prefs?.capabilities ?? []).filter((c) => c !== a.value) });
      case "skip": return send(`Continue without: ${a.value}`);
      case "answer": return answer(a.question!, String(a.value));
      case "say": return focusComposer();
      default: return undefined;
    }
  }

  return (
    <section className="reply-panel wide agreement" aria-label={t("agree.title")}>
      <header>
        <span className="rp-icon"><CheckCircle2 /></span>
        <div><h3>{t("agree.title")}</h3><p>{open ? t("agree.lead", { done: settled, all: steps.length }) : t("agree.allDone")}</p></div>
      </header>
      <ol className="agree-steps">
        {main.map((s) => {
          const Icon = ICON[s.status];
          return (
            <li key={s.id} className={`agree-step ${s.status}`}>
              <Icon className="agree-icon" aria-hidden="true" />
              <div className="agree-body">
                <strong dir="auto">{s.title}{s.how && s.status === "done" && s.how !== "explicit" && <small className="tech">{t(`agree.how.${s.how}`)}</small>}</strong>
                {s.detail && <p className="help" dir="auto">{s.detail}</p>}
                {s.status !== "done" && s.status !== "info" && s.actions.length > 0 && (
                  <div className="nc-choices">
                    {s.actions.some((a) => a.do === "find") && (
                      <button type="button" className="on" disabled={!!busy}
                        onClick={() => setDrawer({ need: String(s.actions.find((a) => a.do === "find")!.value), canWrite: s.actions.some((a) => a.do === "write") })}>
                        {t("drawer.open")}</button>
                    )}
                    {s.actions.map((a) => {
                      if (a.do === "find" || a.do === "write" || a.do === "connect") return null;   // inside the drawer
                      if (a.do === "open") return <Link key={a.label} className="btn" to={String(a.value)}>{a.label}</Link>;
                      return <button key={a.label} type="button" dir="auto" disabled={!!busy} className={a.do === "agree" || a.do === "confirm" ? "on" : ""}
                        onClick={() => act(s, a)}>{a.label}</button>;
                    })}
                  </div>
                )}
              </div>
            </li>
          );
        })}
      </ol>
      {assumed.length > 0 && (
        <details className="agree-assumed">
          <summary>{t("agree.assumed", { n: assumed.length })}</summary>
          <ul>
            {assumed.map((s) => (
              <li key={s.id}>
                <span dir="auto"><b>{s.title}</b> {s.detail}</span>
                <div className="nc-choices">
                  {s.actions.map((a) => (
                    <button key={a.label} type="button" dir="auto" disabled={!!busy} className={a.label === s.detail ? "on" : ""}
                      aria-pressed={a.label === s.detail} onClick={() => act(s, a)}>{a.label}</button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
      {drawer && <ToolDrawer need={drawer.need} canWrite={drawer.canWrite} designId={design.id} send={send}
        onClose={() => setDrawer(null)} onSkip={() => send(`Continue without: ${drawer.need}`)} />}
    </section>
  );
}
