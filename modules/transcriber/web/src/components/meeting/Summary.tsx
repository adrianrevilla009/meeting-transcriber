import { Brain } from "lucide-react";
import type { Phase } from "../../format";
import type { Meeting } from "../../types";
import { Empty } from "../ui";

type Block = { type: "p" | "h"; text: string } | { type: "ul"; items: string[] };

/** Párrafos, títulos ("# …") y listas ("- …" o "* …"): lo justo para mostrar el resumen sin dependencias. */
function parseSummary(text: string): Block[] {
  const blocks: Block[] = [];
  let para: string[] = [];
  const flush = () => {
    if (para.length) blocks.push({ type: "p", text: para.join(" ") });
    para = [];
  };
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    const bullet = /^[-*•]\s+(.*)$/.exec(line);
    const heading = /^#{1,6}\s+(.*)$/.exec(line);
    if (!line) {
      flush();
    } else if (bullet) {
      flush();
      const last = blocks[blocks.length - 1];
      if (last?.type === "ul") last.items.push(bullet[1]);
      else blocks.push({ type: "ul", items: [bullet[1]] });
    } else if (heading) {
      flush();
      blocks.push({ type: "h", text: heading[1] });
    } else {
      para.push(line);
    }
  }
  flush();
  return blocks;
}

export function Summary({ meeting, phase }: { meeting: Meeting; phase: Phase }) {
  if (phase === "recording" || phase === "transcribing" || phase === "analyzing") {
    return (
      <Empty
        icon={<Brain size={24} />}
        title={phase === "analyzing" ? "Escribiendo el resumen" : "Todavía no hay resumen"}
      >
        {phase === "analyzing"
          ? "La IA está leyendo la transcripción. Puede tardar unos minutos."
          : "El resumen se genera al terminar la transcripción."}
      </Empty>
    );
  }
  if (meeting.analysis_status === "skipped") {
    return (
      <Empty icon={<Brain size={24} />} title="Resumen desactivado">
        Está puesto MT_ANALYZER=none en la configuración.
      </Empty>
    );
  }
  if (meeting.analysis_status === "failed") {
    return (
      <Empty icon={<Brain size={24} />} title="Resumen no disponible">
        El análisis falló; puedes reintentarlo con «Reanalizar».
      </Empty>
    );
  }
  if (!meeting.summary?.trim()) {
    return (
      <Empty icon={<Brain size={24} />} title="Sin resumen">
        No hay contenido suficiente en la transcripción para resumir.
      </Empty>
    );
  }
  return (
    <div className="summary">
      {parseSummary(meeting.summary).map((b, i) =>
        b.type === "ul" ? (
          <ul key={i}>
            {b.items.map((it, j) => (
              <li key={j}>{it}</li>
            ))}
          </ul>
        ) : b.type === "h" ? (
          <h3 key={i}>{b.text}</h3>
        ) : (
          <p key={i}>{b.text}</p>
        ),
      )}
    </div>
  );
}
