import { Check } from "lucide-react";
import type { Phase } from "../../format";
import type { Progress } from "../../types";
import { ProgressBar, Spinner } from "../ui";

/** Por dónde va una reunión que todavía se está procesando. */
export function Stepper({ phase, progress }: { phase: Phase; progress?: Progress }) {
  const order: Phase[] = ["recording", "transcribing", "analyzing", "ready"];
  const at = phase === "failed" ? 3 : order.indexOf(phase);
  const ratio = progress && progress.chunks_total ? progress.chunks_done / progress.chunks_total : 0;
  const steps = [
    { label: "Grabación", detail: progress ? `${progress.chunks_total} fragmentos` : "" },
    {
      label: "Transcripción",
      detail: progress ? `${progress.chunks_done}/${progress.chunks_total} · ${progress.segments} frases` : "",
    },
    { label: "Resumen IA", detail: phase === "failed" ? "falló" : "" },
    { label: "Lista", detail: "" },
  ];
  return (
    <ol className="stepper card" aria-label="Progreso">
      {steps.map((s, i) => {
        const state =
          i < at || (i === 3 && phase === "ready")
            ? "done"
            : i === at
              ? phase === "failed"
                ? "error"
                : "active"
              : "todo";
        return (
          <li key={s.label} className={`step step-${state}`} aria-current={state === "active" ? "step" : undefined}>
            <div className="step-dot">
              {state === "done" ? <Check size={14} /> : state === "active" ? <Spinner size={14} /> : i + 1}
            </div>
            <div className="step-text">
              <strong>{s.label}</strong>
              {s.detail && <span className="muted small">{s.detail}</span>}
              {i === 1 && state === "active" && <ProgressBar value={ratio} />}
              {i === 2 && state === "active" && <ProgressBar value={1} indeterminate />}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
