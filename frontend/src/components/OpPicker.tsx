import { ChevronRight, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { LearnedOp } from "../api";

type View = "picked" | "read" | "change" | "all";

/** The area an operation belongs to: the first path word after api/v1 ("/api/v1/vuln/exposures" -> "vuln"). */
export function areaOf(path: string): string {
  const words = path.split("/").filter((w) => w && !w.startsWith("{") && !/^(api|v\d+)$/i.test(w));
  return words[0] || "/";
}

/** Choosing what agents may use from a system that can do hundreds of things: what the AI picked for the goal comes
 *  first; everything else waits in areas (by address) with search and filters, so nobody scrolls through 300 boxes. */
export function OpPicker({ ops, picked, setPicked }: { ops: LearnedOp[]; picked: Record<string, boolean>; setPicked: (p: Record<string, boolean>) => void }) {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const [view, setView] = useState<View>(ops.some((o) => picked[o.id]) ? "picked" : "all");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const n = ops.filter((o) => picked[o.id]).length;

  const shown = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return ops.filter((o) => (view === "all" || (view === "picked" ? picked[o.id] : o.kind === view))
      && words.every((w) => `${o.summary} ${o.path} ${o.method}`.toLowerCase().includes(w)));
  }, [ops, q, view, picked]);
  const areas = useMemo(() => {
    const m = new Map<string, LearnedOp[]>();
    for (const o of shown) m.set(areaOf(o.path), [...(m.get(areaOf(o.path)) ?? []), o]);
    return [...m.entries()].sort((a, b) => b[1].filter((o) => picked[o.id]).length - a[1].filter((o) => picked[o.id]).length || a[0].localeCompare(b[0]));
  }, [shown, picked]);
  const flat = view === "picked" || areas.length <= 1 || shown.length <= 12;   // few results: no need to group
  const toggle = (id: string) => setPicked({ ...picked, [id]: !picked[id] });
  const setMany = (list: LearnedOp[], on: boolean) => setPicked({ ...picked, ...Object.fromEntries(list.map((o) => [o.id, on])) });
  const count = (k: View) => k === "all" ? ops.length : k === "picked" ? n : ops.filter((o) => o.kind === k).length;

  const item = (o: LearnedOp) => (
    <label key={o.id} className={`cap op ${picked[o.id] ? "on" : ""}`}>
      <input type="checkbox" checked={!!picked[o.id]} onChange={() => toggle(o.id)} />
      <span><b dir="auto">{o.summary || o.path}</b><small dir="ltr">{o.method} {o.path}</small></span>
      {o.kind === "change" && <em className="badge warn">{t("create2.changes")}</em>}
      {o.matches_need && <em className="badge ok">{t("ops.forGoal")}</em>}
    </label>
  );

  return (
    <div className="op-picker">
      <div className="op-bar">
        <label className="op-search">
          <Search size={16} aria-hidden="true" />
          <input className="input" type="search" value={q} onChange={(e) => { setQ(e.target.value); if (e.target.value && view === "picked") setView("all"); }}
            placeholder={t("ops.search", { n: ops.length })} aria-label={t("ops.searchLabel")} />
        </label>
        <div className="seg" role="group" aria-label={t("ops.show")}>
          {(["picked", "read", "change", "all"] as View[]).map((k) => (
            <button key={k} type="button" className={view === k ? "active" : ""} aria-pressed={view === k} onClick={() => setView(k)}>
              {t(`ops.view.${k}`)} <small>{count(k)}</small>
            </button>
          ))}
        </div>
      </div>
      <p className="help" role="status">{n ? t("ops.summary", { n, total: ops.length }) : t("ops.none")}</p>

      {shown.length === 0 && <p className="op-empty">{view === "picked" && !q ? t("ops.nonePicked") : t("ops.noMatch", { q })}</p>}
      {flat ? <div className="caps compact">{shown.map(item)}</div> : (
        <div className="op-areas">
          {areas.map(([area, list]) => {
            const on = list.filter((o) => picked[o.id]).length;
            const isOpen = open[area] ?? (Boolean(q) || on > 0);
            return (
              <section key={area} className={`op-area ${isOpen ? "open" : ""}`}>
                <header>
                  <button type="button" className="op-area-head" aria-expanded={isOpen} onClick={() => setOpen({ ...open, [area]: !isOpen })}>
                    <ChevronRight size={16} aria-hidden="true" />
                    <b dir="ltr">{area}</b>
                    <small>{t("ops.areaCount", { n: list.length })}{on ? ` · ${t("ops.areaPicked", { n: on })}` : ""}</small>
                  </button>
                  {isOpen && <button type="button" className="btn ghost" onClick={() => setMany(list, on < list.length)}>
                    {on < list.length ? t("ops.pickAll") : t("ops.clearAll")}</button>}
                </header>
                {isOpen && <div className="caps compact">{list.map(item)}</div>}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
