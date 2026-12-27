import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Loader2, Search } from "lucide-react";
import { PHASE_LABEL, type Phase } from "../format";
import { matches } from "../text";

export function StatusPill({ phase }: { phase: Phase }) {
  return (
    <span className={`pill pill-${phase}`}>
      <span className="pill-dot" />
      {PHASE_LABEL[phase]}
    </span>
  );
}

export function ProjectTag({ name }: { name: string }) {
  if (!name) return null;
  return <span className="tag">#{name}</span>;
}

export function Spinner({ size = 16 }: { size?: number }) {
  return <Loader2 size={size} className="spin" />;
}

export function Empty({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <div className="empty-icon">{icon}</div>
      <h3>{title}</h3>
      {children && <div className="muted">{children}</div>}
    </div>
  );
}

/** Botón destructivo de dos pasos: el primer clic pide confirmación durante unos segundos. */
export function ConfirmButton({
  onConfirm,
  children,
  confirmText = "¿Seguro? Pulsa de nuevo",
  disabled,
}: {
  onConfirm: () => void;
  children: ReactNode;
  confirmText?: string;
  disabled?: boolean;
}) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const t = setTimeout(() => setArmed(false), 4000);
    return () => clearTimeout(t);
  }, [armed]);
  return (
    <button
      className={`btn ${armed ? "btn-danger" : ""}`}
      disabled={disabled}
      onClick={() => (armed ? (setArmed(false), onConfirm()) : setArmed(true))}
    >
      {armed ? confirmText : children}
    </button>
  );
}

export function ProgressBar({ value, indeterminate }: { value: number; indeterminate?: boolean }) {
  return (
    <div className={`progress ${indeterminate ? "progress-indeterminate" : ""}`}>
      <div className="progress-fill" style={{ width: `${Math.max(0, Math.min(100, value * 100))}%` }} />
    </div>
  );
}

export function highlight(text: string, query: string) {
  if (!query) return text;
  const parts: ReactNode[] = [];
  const shown = text.normalize("NFC");
  let at = 0;
  for (const [start, end] of matches(shown, query)) {
    parts.push(shown.slice(at, start), <mark key={start}>{shown.slice(start, end)}</mark>);
    at = end;
  }
  return [...parts, shown.slice(at)];
}

/** Campo de filtro o de búsqueda. La etiqueta solo la oyen los lectores de pantalla; la vista la da el ejemplo. */
export function SearchBox({
  value,
  onChange,
  label,
  placeholder = label,
  large,
  busy,
  autoFocus,
}: {
  value: string;
  onChange: (value: string) => void;
  label: string;
  placeholder?: string;
  large?: boolean;
  busy?: boolean;
  autoFocus?: boolean;
}) {
  return (
    <label className={`input ${large ? "input-lg" : ""}`}>
      <Search size={large ? 20 : 16} aria-hidden />
      <input
        type="search"
        autoFocus={autoFocus}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label={label}
        placeholder={placeholder}
      />
      {busy && <Spinner size={18} />}
    </label>
  );
}

export function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" className="chip" aria-pressed={on} onClick={onClick}>
      {children}
    </button>
  );
}

/** Pestañas accesibles: se recorren con las flechas, como en cualquier aplicación. */
export function Tabs<T extends string>({
  label,
  tabs,
  value,
  onChange,
  children,
}: {
  label: string;
  tabs: { id: T; label: string; icon?: ReactNode; count?: number }[];
  value: T;
  onChange: (id: T) => void;
  children: ReactNode;
}) {
  const id = useId();
  const list = useRef<HTMLDivElement>(null);
  const move = (e: KeyboardEvent) => {
    const at = tabs.findIndex((t) => t.id === value);
    const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: tabs.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    const next = (to + tabs.length) % tabs.length;
    onChange(tabs[next].id);
    list.current?.querySelectorAll<HTMLElement>("[role=tab]")[next].focus();
  };
  return (
    <>
      <div className="tabs" role="tablist" aria-label={label} ref={list} onKeyDown={move}>
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`${id}-${t.id}`}
            className="tab"
            aria-selected={t.id === value}
            aria-controls={t.id === value ? `${id}-panel` : undefined}
            tabIndex={t.id === value ? 0 : -1}
            onClick={() => onChange(t.id)}
          >
            {t.icon} {t.label}
            {!!t.count && <span className="tab-count">{t.count}</span>}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-${value}`}>
        {children}
      </div>
    </>
  );
}
