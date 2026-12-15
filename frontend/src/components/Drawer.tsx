// A right-side drawer in two stages (as "Add database" in the SQL monitor): first choose, then the form for that choice,
// with a back arrow. Esc or a click outside closes it; focus moves into it; it opens from the start side in Arabic.
import { ChevronLeft, X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

type Props = { title: string; subtitle?: string; onClose: () => void; onBack?: () => void; children: ReactNode; footer?: ReactNode };

export function Drawer({ title, subtitle, onClose, onBack, children, footer }: Props) {
  const { t } = useTranslation();
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    panel.current?.focus();
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);
  return (
    <div className="drawer-scrim" onClick={onClose}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title" tabIndex={-1} ref={panel}
        onClick={(e) => e.stopPropagation()}>
        <header className="drawer-head">
          {onBack && <button type="button" className="icon-btn" onClick={onBack} aria-label={t("drawer.back")}><ChevronLeft size={18} className="flip-rtl" /></button>}
          <div className="drawer-titles">
            <h2 id="drawer-title">{title}</h2>
            {subtitle && <p className="help" dir="auto">{subtitle}</p>}
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label={t("drawer.close")}><X size={18} /></button>
        </header>
        <div className="drawer-body">{children}</div>
        {footer && <footer className="drawer-foot">{footer}</footer>}
      </aside>
    </div>
  );
}

/** Stage one: the ways to choose from, as cards (icon, name, one line on what it does). */
export function DrawerChoices<K extends string>({ items, onPick }: {
  items: { key: K; icon: ReactNode; title: string; text: string; badge?: string; disabled?: boolean }[]; onPick: (k: K) => void;
}) {
  return (
    <div className="drawer-choices">
      {items.map((x) => (
        <button key={x.key} type="button" className="drawer-choice" disabled={x.disabled} onClick={() => onPick(x.key)}>
          <span className="dc-icon" aria-hidden="true">{x.icon}</span>
          <span className="dc-text"><b>{x.title}{x.badge && <em className="badge ok">{x.badge}</em>}</b><small>{x.text}</small></span>
        </button>
      ))}
    </div>
  );
}
