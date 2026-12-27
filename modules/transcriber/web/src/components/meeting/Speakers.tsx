import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Pencil, UsersRound } from "lucide-react";
import { api } from "../../api";
import { personName } from "../../format";
import type { Speaker } from "../../types";
import { useToast } from "../Toasts";

/** Las voces que se han distinguido. Al pulsar una se le pone nombre. */
export function Speakers({ meetingId, speakers }: { meetingId: number; speakers: Speaker[] }) {
  const [editing, setEditing] = useState<Speaker | null>(null);
  const qc = useQueryClient();
  const toast = useToast();
  if (!speakers.length) return null;

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    const named = { ...editing, name: editing.name.trim() };
    try {
      await api.nameSpeaker(meetingId, named.number, named.name);
      qc.setQueriesData<Speaker[]>({ queryKey: ["speakers", meetingId] }, (all) =>
        all?.map((s) => (s.number === named.number ? named : s)),
      );
      setEditing(null);
    } catch (err) {
      toast((err as Error).message, "error");
    }
  };

  return (
    <div className="speakers" role="group" aria-label="Personas">
      <UsersRound size={15} aria-hidden />
      {speakers.map((s) =>
        editing?.number === s.number ? (
          <form key={s.number} onSubmit={save} onKeyDown={(e) => e.key === "Escape" && setEditing(null)}>
            <input
              className="input"
              autoFocus
              maxLength={100}
              aria-label={`Nombre de ${personName(s)}`}
              placeholder={`Persona ${s.number}`}
              value={editing.name}
              onChange={(e) => setEditing({ ...editing, name: e.target.value })}
            />
            <button className="btn btn-sm btn-primary">Guardar</button>
          </form>
        ) : (
          <button
            key={s.number}
            className="chip"
            aria-label={`Poner nombre a ${personName(s)}`}
            onClick={() => setEditing(s)}
          >
            {personName(s)} <Pencil size={11} aria-hidden />
          </button>
        ),
      )}
    </div>
  );
}
