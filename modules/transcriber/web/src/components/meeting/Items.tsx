import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Gavel, ListChecks, Quote } from "lucide-react";
import { api } from "../../api";
import { fmtTs } from "../../format";
import type { Item } from "../../types";
import { useToast } from "../Toasts";

const GROUPS = [
  { kind: "task", title: "Tareas", icon: ListChecks },
  { kind: "decision", title: "Decisiones", icon: Gavel },
  { kind: "date", title: "Fechas", icon: CalendarDays },
] as const;

function Point({ item, onToggle, onQuote }: { item: Item; onToggle: () => void; onQuote: () => void }) {
  const id = `item-${item.id}`;
  const details = [item.owner, item.due].filter(Boolean).join(" · ");
  return (
    <li className={item.done ? "item item-done" : "item"}>
      {item.kind === "task" && <input type="checkbox" id={id} checked={item.done} onChange={onToggle} />}
      <div className="grow">
        <label htmlFor={item.kind === "task" ? id : undefined}>{item.text}</label>
        {details && <span className="muted small"> {details}</span>}
        <button className="item-quote" onClick={onQuote} title="Ver en la transcripción">
          <Quote size={12} aria-hidden /> <span className="mono">{fmtTs(item.start)}</span> {item.quote}
        </button>
      </div>
    </li>
  );
}

/** Tareas, decisiones y fechas. Cada una enseña la frase que la demuestra y lleva hasta ella. */
export function Items({ meetingId, onQuote }: { meetingId: number; onQuote: (segmentId: number) => void }) {
  const queryKey = ["items", meetingId];
  const qc = useQueryClient();
  const toast = useToast();
  const { data: items = [] } = useQuery({ queryKey, queryFn: () => api.items(meetingId) });
  if (!items.length) return null;

  const mark = (id: number, done: boolean) =>
    qc.setQueryData<Item[]>(queryKey, (all) => all?.map((i) => (i.id === id ? { ...i, done } : i)));
  const toggle = async (item: Item) => {
    mark(item.id, !item.done); // se ve al momento; si falla, se deshace
    try {
      await api.markItem(meetingId, item.id, !item.done);
    } catch (e) {
      mark(item.id, item.done);
      toast((e as Error).message, "error");
    }
  };

  return (
    <div className="items">
      {GROUPS.map(({ kind, title, icon: Icon }) => {
        const list = items.filter((i) => i.kind === kind);
        return list.length ? (
          <section key={kind}>
            <h2>
              <Icon size={17} aria-hidden /> {title}
            </h2>
            <ul>
              {list.map((i) => (
                <Point key={i.id} item={i} onToggle={() => void toggle(i)} onQuote={() => onQuote(i.segment_id)} />
              ))}
            </ul>
          </section>
        ) : null;
      })}
    </div>
  );
}
