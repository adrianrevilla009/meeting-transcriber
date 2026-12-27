import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  Bot,
  Brain,
  Check,
  Copy,
  Download,
  FileText,
  Mic,
  Radio,
  RefreshCw,
  Square,
  Trash2,
} from "lucide-react";
import { api } from "../api";
import { assistant } from "../assistantApi";
import { AssistantPanel } from "../components/AssistantPanel";
import { Items } from "../components/meeting/Items";
import { LiveView } from "../components/meeting/LiveView";
import { MeetingTitle } from "../components/meeting/MeetingTitle";
import { Stepper } from "../components/meeting/Stepper";
import { Summary } from "../components/meeting/Summary";
import { Transcript } from "../components/meeting/Transcript";
import { useToast } from "../components/Toasts";
import { ConfirmButton, Empty, ProjectTag, Spinner, StatusPill, Tabs } from "../components/ui";
import { downloadText, fmtDate, fmtDuration, meetingTitle, phaseOf, slug, type Phase } from "../format";
import { useTranscript } from "../hooks/useTranscript";
import { useRecorder } from "../recorder/RecorderContext";

type Tab = "live" | "summary" | "transcript" | "assistant";

export function Meeting() {
  const id = Number(useParams().id);
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const rec = useRecorder();
  const focus = params.get("seg") ? Number(params.get("seg")) : null;
  const [chosen, setTab] = useState<Tab | null>(focus != null ? "transcript" : null);
  const [copied, setCopied] = useState(false);

  const meetingQ = useQuery({
    queryKey: ["meeting", id],
    queryFn: () => api.meeting(id),
    refetchInterval: (q) => {
      const m = q.state.data;
      return m && (phaseOf(m) === "ready" || phaseOf(m) === "failed") ? false : 2500;
    },
  });
  const m = meetingQ.data;
  const phase: Phase | null = m ? phaseOf(m) : null;
  const live = phase === "recording" || phase === "transcribing" || phase === "analyzing";

  const progressQ = useQuery({
    queryKey: ["progress", id],
    queryFn: () => api.progress(id),
    enabled: !!m,
    refetchInterval: live ? 2500 : false,
  });
  const segmentsQ = useTranscript(id, { enabled: !!m, live: phase === "recording" || phase === "transcribing" });

  // Al cambiar de fase, refresca lo que depende de ella.
  useEffect(() => {
    if (!phase) return;
    void qc.invalidateQueries({ queryKey: ["segments", id] });
    void qc.invalidateQueries({ queryKey: ["items", id] });
    void qc.invalidateQueries({ queryKey: ["meetings"] });
  }, [phase, id, qc]);

  if (meetingQ.isLoading)
    return (
      <div className="page center-pad">
        <Spinner size={24} />
      </div>
    );
  if (meetingQ.error || !m || !phase) {
    return (
      <div className="page">
        <Empty icon={<FileText size={24} />} title="Reunión no encontrada">
          <Link to="/" className="btn">
            <ArrowLeft size={16} /> Volver
          </Link>
        </Empty>
      </div>
    );
  }

  // Durante la reunión se abre la vista en directo; después, el resumen.
  const inProgress = phase === "recording" || phase === "transcribing";
  const tab = chosen === "live" && !inProgress ? "transcript" : (chosen ?? (inProgress ? "live" : "summary"));
  const segments = segmentsQ.data ?? [];
  const tabs = [
    ...(inProgress ? [{ id: "live" as const, label: "En directo", icon: <Radio size={16} /> }] : []),
    { id: "summary" as const, label: "Resumen", icon: <Brain size={16} /> },
    { id: "transcript" as const, label: "Transcripción", icon: <FileText size={16} />, count: segments.length },
    { id: "assistant" as const, label: "Asistente", icon: <Bot size={16} /> },
  ];

  const showLine = (segmentId: number) => {
    setParams({ seg: String(segmentId) }, { replace: true });
    setTab("transcript");
  };

  const title = meetingTitle(m);
  const duration = fmtDuration(m.created_at, m.finished_at);
  const recordingHere = rec.meeting?.id === m.id;

  const download = async () => downloadText(`${slug(title)}.md`, await api.markdown(m.id));
  const copy = async () => {
    await navigator.clipboard.writeText(await api.markdown(m.id));
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  const reanalyze = async () => {
    await api.reanalyze(m.id);
    toast("Reanálisis en cola", "info");
    void qc.invalidateQueries({ queryKey: ["meeting", id] });
  };
  const retry = async () => {
    try {
      await api.retry(m.id);
      toast("Reintentando la transcripción", "info");
    } catch (e) {
      toast((e as Error).message, "error");
    }
    void qc.invalidateQueries({ queryKey: ["meeting", id] });
    void qc.invalidateQueries({ queryKey: ["progress", id] });
  };
  const remove = async () => {
    await api.deleteMeeting(m.id);
    assistant.forget(m.id).catch(() => undefined); // si no está arrancado, no guarda nada
    toast("Reunión eliminada", "ok");
    void qc.invalidateQueries({ queryKey: ["meetings"] });
    navigate("/");
  };
  const finish = async () => {
    await api.finish(m.id);
    toast("Reunión cerrada. Transcribiendo…", "ok");
    void qc.invalidateQueries({ queryKey: ["meeting", id] });
  };

  return (
    <div className="page">
      <Link to="/" className="back muted">
        <ArrowLeft size={16} /> Reuniones
      </Link>

      <header className="page-head">
        <div>
          <MeetingTitle meeting={m} />
          <div className="meta">
            <StatusPill phase={phase} />
            <ProjectTag name={m.project} />
            <span>{fmtDate(m.created_at)}</span>
            {duration && <span>{duration}</span>}
          </div>
        </div>
        <div className="actions">
          <button className="btn" onClick={copy} disabled={phase === "recording"}>
            {copied ? <Check size={16} /> : <Copy size={16} />} {copied ? "Copiado" : "Copiar"}
          </button>
          <button className="btn" onClick={download} disabled={phase === "recording"}>
            <Download size={16} /> Markdown
          </button>
          <button className="btn" onClick={reanalyze} disabled={phase !== "ready" && phase !== "failed"}>
            <RefreshCw size={16} /> Reanalizar
          </button>
          <ConfirmButton onConfirm={remove} disabled={recordingHere}>
            <Trash2 size={16} /> Eliminar
          </ConfirmButton>
        </div>
      </header>

      {phase === "recording" && (
        <div className="alert alert-info">
          <Mic size={16} />
          {recordingHere ? (
            <>
              Grabando ahora mismo.{" "}
              <Link to="/record" className="link">
                Ir a la grabación
              </Link>
            </>
          ) : (
            <>
              Esta reunión sigue abierta (¿se cerró el navegador mientras grababas?).
              <button className="btn btn-sm btn-primary" onClick={finish}>
                <Square size={14} /> Cerrar y transcribir
              </button>
            </>
          )}
        </div>
      )}
      {phase === "failed" && (
        <div className="alert alert-error">
          <AlertTriangle size={16} />
          <div>
            El análisis con IA falló; la transcripción sí está disponible.
            {m.analysis_error && <div className="small mono err-detail">{m.analysis_error}</div>}
          </div>
          <button className="btn btn-sm" onClick={reanalyze}>
            <RefreshCw size={14} /> Reintentar
          </button>
        </div>
      )}
      {progressQ.data && progressQ.data.chunks_failed > 0 && (
        <div className="alert alert-warn">
          <AlertTriangle size={16} /> {progressQ.data.chunks_failed} fragmentos no se pudieron transcribir.
          <button className="btn btn-sm" onClick={retry}>
            <RefreshCw size={14} /> Reintentar
          </button>
        </div>
      )}

      {live && <Stepper phase={phase} progress={progressQ.data} />}

      <Tabs label="Partes de la reunión" tabs={tabs} value={tab} onChange={setTab}>
        {tab === "live" ? (
          <LiveView meetingId={m.id} phase={phase} segments={segments} />
        ) : (
          <div className="card panel">
            {tab === "summary" && (
              <>
                {!live && <Items meetingId={m.id} onQuote={showLine} />}
                <Summary meeting={m} phase={phase} />
              </>
            )}
            {tab === "transcript" && <Transcript meetingId={m.id} segments={segments} phase={phase} focus={focus} />}
            {tab === "assistant" && <AssistantPanel meetingId={m.id} />}
          </div>
        )}
      </Tabs>
    </div>
  );
}
