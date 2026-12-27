import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Pencil } from "lucide-react";
import { api } from "../../api";
import { meetingTitle } from "../../format";
import type { Meeting } from "../../types";
import { useToast } from "../Toasts";

/** El título de la reunión, que se puede cambiar junto con su proyecto. */
export function MeetingTitle({ meeting: m }: { meeting: Meeting }) {
  const [draft, setDraft] = useState<{ title: string; project: string } | null>(null);
  const qc = useQueryClient();
  const toast = useToast();

  if (!draft)
    return (
      <h1>
        {meetingTitle(m)}{" "}
        <button
          className="icon-btn"
          aria-label="Cambiar título y proyecto"
          onClick={() => setDraft({ title: m.title, project: m.project })}
        >
          <Pencil size={16} />
        </button>
      </h1>
    );

  const save = async (e: FormEvent) => {
    e.preventDefault();
    try {
      qc.setQueryData(["meeting", m.id], await api.changeMeeting(m.id, draft));
      void qc.invalidateQueries({ queryKey: ["meetings"] });
      setDraft(null);
    } catch (err) {
      toast((err as Error).message, "error");
    }
  };
  return (
    <form className="title-form" onSubmit={save} onKeyDown={(e) => e.key === "Escape" && setDraft(null)}>
      <label className="field">
        <span>Título</span>
        <input
          className="input"
          autoFocus
          maxLength={200}
          value={draft.title}
          onChange={(e) => setDraft({ ...draft, title: e.target.value })}
        />
      </label>
      <label className="field">
        <span>Proyecto</span>
        <input
          className="input"
          maxLength={100}
          value={draft.project}
          onChange={(e) => setDraft({ ...draft, project: e.target.value })}
        />
      </label>
      <div className="actions">
        <button className="btn btn-primary">Guardar</button>
        <button type="button" className="btn" onClick={() => setDraft(null)}>
          Cancelar
        </button>
      </div>
    </form>
  );
}
