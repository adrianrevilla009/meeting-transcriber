import { useState, type KeyboardEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Pencil } from "lucide-react";
import { api } from "../../api";
import { fmtTs } from "../../format";
import type { Segment } from "../../types";
import { useToast } from "../Toasts";
import { highlight } from "../ui";

/** Una frase de la transcripción. Se puede corregir; lo que escribió Whisper se conserva y se puede recuperar. */
export function Line({ meetingId, segment: s, query }: { meetingId: number; segment: Segment; query: string }) {
  const [draft, setDraft] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();

  const save = async (text: string | null) => {
    setSaving(true);
    try {
      const fixed = await api.correct(meetingId, s.id, text);
      qc.setQueryData<Segment[]>(["segments", meetingId], (all) => all?.map((x) => (x.id === fixed.id ? fixed : x)));
      setDraft(null);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setSaving(false);
    }
  };
  const submit = () => {
    const text = draft?.trim();
    if (!text || text === s.text) setDraft(null);
    else void save(text);
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "Escape") setDraft(null);
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  if (draft != null)
    return (
      <div className="bubble-edit">
        <textarea
          className="input"
          aria-label="Corregir la frase"
          autoFocus
          rows={Math.min(8, Math.ceil(draft.length / 60) + 1)}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
        />
        {s.original_text != null && <p className="muted small">Whisper escribió: «{s.original_text}»</p>}
        <div className="actions">
          <button className="btn btn-sm btn-primary" onClick={submit} disabled={saving || !draft.trim()}>
            Guardar
          </button>
          <button className="btn btn-sm" onClick={() => setDraft(null)} disabled={saving}>
            Cancelar
          </button>
          {s.original_text != null && (
            <button className="btn btn-sm" onClick={() => void save(null)} disabled={saving}>
              Volver al original
            </button>
          )}
        </div>
      </div>
    );

  const doubtful = s.low_confidence && s.original_text == null; // corregida ya no es dudosa
  return (
    <div
      className={`bubble ${doubtful ? "doubtful" : ""}`}
      title={doubtful ? "Baja confianza: revisa esta frase" : undefined}
    >
      <span className="bubble-ts mono">{fmtTs(s.start)}</span>
      <span>
        {highlight(s.text, query)}
        {s.original_text != null && (
          <span className="muted small" title={`Whisper escribió: «${s.original_text}»`}>
            {" "}
            (corregida)
          </span>
        )}
      </span>
      {doubtful && <AlertTriangle size={13} className="bubble-flag" aria-label="Frase dudosa" />}
      <button className="icon-btn bubble-fix" aria-label={`Corregir: ${s.text}`} onClick={() => setDraft(s.text)}>
        <Pencil size={13} />
      </button>
    </div>
  );
}
