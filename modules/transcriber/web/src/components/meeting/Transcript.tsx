import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, FileText } from "lucide-react";
import { api } from "../../api";
import { speakerOf, type Phase } from "../../format";
import { fold } from "../../text";
import type { Segment } from "../../types";
import { Chip, Empty, SearchBox, Spinner } from "../ui";
import { Line } from "./Line";
import { Speakers } from "./Speakers";

/** Una frase corregida a mano ya no es dudosa. */
const isDoubtful = (s: Segment) => s.low_confidence && s.original_text == null;

/** Las frases de la reunión. Con `follow`, baja sola hasta la última mientras no subas a leer algo anterior. */
export function Transcript({
  meetingId,
  segments,
  phase,
  focus = null,
  follow = false,
}: {
  meetingId: number;
  segments: Segment[];
  phase: Phase;
  focus?: number | null;
  follow?: boolean;
}) {
  const [q, setQ] = useState("");
  const [onlyDoubtful, setOnlyDoubtful] = useState(false);
  // Se vuelven a pedir cuando en la transcripción aparece una voz nueva.
  const voices = segments.reduce((most, s) => Math.max(most, s.speaker ?? 0), 0);
  const { data: heard = [] } = useQuery({
    queryKey: ["speakers", meetingId, voices],
    queryFn: () => api.speakers(meetingId),
    enabled: voices > 0,
    placeholderData: (before) => before,
  });
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (focus == null) return;
    const el = container.current?.querySelector(`[data-seg="${focus}"]`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      el.classList.remove("flash");
      void (el as HTMLElement).offsetWidth;
      el.classList.add("flash");
    }
  }, [focus, segments.length]);

  const reading = useRef(false);
  useEffect(() => {
    const box = container.current?.closest(".panel");
    if (!follow || !box) return;
    const onScroll = () => (reading.current = box.scrollHeight - box.scrollTop - box.clientHeight > 80);
    box.addEventListener("scroll", onScroll, { passive: true });
    return () => box.removeEventListener("scroll", onScroll);
  }, [follow, segments.length > 0]); // eslint-disable-line react-hooks/exhaustive-deps -- la lista aparece con la primera frase
  useEffect(() => {
    const box = container.current?.closest(".panel");
    if (follow && box && !reading.current) box.scrollTop = box.scrollHeight;
  }, [follow, segments]);

  const needle = fold(q.trim());
  const visible = segments.filter(
    (s) => (!onlyDoubtful || isDoubtful(s)) && (!needle || fold(s.text).includes(needle)),
  );
  const doubtful = segments.filter(isDoubtful).length;

  if (!segments.length) {
    return phase === "recording" || phase === "transcribing" ? (
      <Empty icon={<Spinner size={24} />} title="Transcribiendo…">
        Las frases aparecerán aquí en cuanto Whisper procese el primer fragmento.
      </Empty>
    ) : (
      <Empty icon={<FileText size={24} />} title="Transcripción vacía">
        No se detectó voz en el audio.
      </Empty>
    );
  }

  return (
    <div>
      <div className="toolbar">
        <SearchBox value={q} onChange={setQ} label="Buscar en esta reunión" />
        {doubtful > 0 && (
          <Chip on={onlyDoubtful} onClick={() => setOnlyDoubtful((v) => !v)}>
            <AlertTriangle size={13} /> {doubtful} dudosas
          </Chip>
        )}
        <span className="muted small">{segments.length} frases</span>
      </div>
      <Speakers meetingId={meetingId} speakers={heard} />
      <div className="chat" ref={container}>
        {visible.map((s, i) => {
          const prev = visible[i - 1];
          const first = !prev || prev.source !== s.source || speakerOf(prev, heard) !== speakerOf(s, heard);
          return (
            <div key={s.id} data-seg={s.id} className={`bubble-row from-${s.source} ${first ? "first" : ""}`}>
              {first && <div className="bubble-who">{speakerOf(s, heard)}</div>}
              <Line meetingId={meetingId} segment={s} query={needle} />
            </div>
          );
        })}
        {!visible.length && <div className="muted center-pad">Nada coincide con el filtro.</div>}
      </div>
    </div>
  );
}
