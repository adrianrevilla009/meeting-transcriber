import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CloudUpload, Headphones, Info, Mic, MonitorSpeaker, Sparkles, Square, X } from "lucide-react";
import { api } from "../api";
import { livePref } from "../assistantPrefs";
import { fmtTs } from "../format";
import { LIVE_CHUNK_SECONDS } from "../recorder/engine";
import { useTranscript } from "../hooks/useTranscript";
import { useElapsed, useRecorder } from "../recorder/RecorderContext";
import { Spinner } from "../components/ui";
import { LiveView } from "../components/meeting/LiveView";
import { Waveform } from "../components/Waveform";
import { useToast } from "../components/Toasts";

const LIVE_NOTE = `Trozos de ${LIVE_CHUNK_SECONDS} s: respuesta más rápida, transcripción algo menos precisa.`;

function SourceToggle({
  on,
  onChange,
  icon,
  title,
  text,
}: {
  on: boolean;
  onChange: (v: boolean) => void;
  icon: React.ReactNode;
  title: string;
  text: string;
}) {
  return (
    <button type="button" className="source-toggle" onClick={() => onChange(!on)} aria-pressed={on}>
      <div className="source-icon">{icon}</div>
      <div className="source-text">
        <strong>{title}</strong>
        <span className="muted small">{text}</span>
      </div>
      <span className="switch">
        <span className="switch-knob" />
      </span>
    </button>
  );
}

function Setup() {
  const rec = useRecorder();
  const [title, setTitle] = useState("");
  const [project, setProject] = useState("");
  const [mic, setMic] = useState(true);
  const [system, setSystem] = useState(true);
  const [live, setLive] = useState(livePref.get);
  const { data: meetings } = useQuery({ queryKey: ["meetings"], queryFn: api.meetings });
  const projects = useMemo(() => [...new Set((meetings ?? []).map((m) => m.project).filter(Boolean))], [meetings]);
  const starting = rec.phase === "starting";

  return (
    <form
      className="card record-form"
      onSubmit={(e) => {
        e.preventDefault();
        void rec.start({ title, project, mic, system, assistant: live });
      }}
    >
      <div>
        <h1>Nueva grabación</h1>
        <p className="muted">Puedes seguir usando la aplicación mientras grabas.</p>
      </div>

      <div className="form-grid">
        <label className="field">
          <span>Título</span>
          <input
            className="input"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Kickoff con cliente"
            autoFocus
          />
        </label>
        <label className="field">
          <span>Proyecto</span>
          <input
            className="input"
            value={project}
            onChange={(e) => setProject(e.target.value)}
            placeholder="pagos"
            list="projects"
          />
          <datalist id="projects">
            {projects.map((p) => (
              <option key={p} value={p} />
            ))}
          </datalist>
        </label>
      </div>

      <div className="sources">
        <SourceToggle
          on={mic}
          onChange={setMic}
          icon={<Mic size={20} />}
          title="Tu micrófono"
          text='Aparece como "Yo"'
        />
        <SourceToggle
          on={system}
          onChange={setSystem}
          icon={<MonitorSpeaker size={20} />}
          title="Audio del ordenador"
          text='Teams, Meet, Zoom… Aparece como "Otros"'
        />
      </div>

      {system && (
        <div className="hint">
          <Info size={16} />
          <div>
            El navegador te pedirá compartir pantalla: elige <strong>Toda la pantalla</strong> y activa{" "}
            <strong>Compartir audio del sistema</strong>. No se graba la imagen, solo el sonido.
          </div>
        </div>
      )}
      {mic && system && (
        <div className="hint">
          <Headphones size={16} />
          <div>Usa auriculares para que tu micro no capte a los demás por duplicado.</div>
        </div>
      )}

      <SourceToggle
        on={live}
        onChange={(on) => {
          setLive(on);
          livePref.set(on);
        }}
        icon={<Sparkles size={20} />}
        title="Asistente en vivo"
        text={`Detecta lo que te preguntan y sugiere respuestas. ${LIVE_NOTE}`}
      />

      {rec.error && (
        <div className="alert alert-error">
          <AlertTriangle size={16} /> {rec.error}
          <button type="button" className="icon-btn" onClick={rec.dismissError} aria-label="Cerrar">
            <X size={14} />
          </button>
        </div>
      )}
      <button className="btn btn-record btn-lg" disabled={starting || (!mic && !system)}>
        {starting ? <Spinner size={20} /> : <Mic size={20} />} {starting ? "Preparando…" : "Empezar a grabar"}
      </button>
    </form>
  );
}

function Live() {
  const rec = useRecorder();
  const elapsed = useElapsed(rec.startedAt);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const stopping = rec.phase === "stopping";
  const { stats } = rec;

  const stop = async () => {
    const ended = await rec.stop();
    void qc.invalidateQueries({ queryKey: ["meetings"] });
    if (ended) {
      if (ended.sent) toast("Grabación terminada. Transcribiendo…", "ok");
      else toast("El audio está guardado y se sigue enviando en segundo plano", "info");
      navigate(`/meetings/${ended.id}`);
    }
  };

  const id = rec.meeting?.id ?? 0;
  const transcript = useTranscript(id, { enabled: id > 0, live: true });

  return (
    <>
      <section className="card live" aria-label="Grabación">
        <div className="live-head">
          <span className="pill pill-recording">
            <span className="pill-dot" /> {stopping ? "Finalizando" : "En directo"}
          </span>
          <h1>{rec.meeting?.title || `Reunión #${id}`}</h1>
          <span className="live-timer mono" role="timer">
            {fmtTs(elapsed)}
          </span>
          <button className="btn btn-record" onClick={stop} disabled={stopping}>
            {stopping ? <Spinner size={17} /> : <Square size={15} fill="currentColor" />}
            {stopping ? "Enviando lo último…" : "Terminar reunión"}
          </button>
        </div>

        <div className="lanes">
          {(["mic", "system"] as const).map((s) =>
            rec.analysers[s] ? (
              <div key={s} className={`lane lane-${s}`}>
                <div className="lane-label">
                  {s === "mic" ? <Mic size={15} /> : <MonitorSpeaker size={15} />}
                  {s === "mic" ? "Yo" : "Otros"}
                </div>
                <Waveform analyser={rec.analysers[s]} />
              </div>
            ) : null,
          )}
        </div>

        <div className="live-stats">
          <div>
            <CloudUpload size={15} />
            <strong>{stats.sent}</strong> fragmentos enviados
          </div>
          <div>Envía un fragmento cada {rec.chunkSeconds} s como mucho</div>
          {stats.queued > 0 && (
            <div>
              <Spinner size={14} />{" "}
              <span className="muted">
                {stats.queued} en cola{stats.retrying ? " (reintentando)" : ""}
              </span>
            </div>
          )}
          {stats.failed > 0 && (
            <div className="text-err">
              <AlertTriangle size={14} /> {stats.failed} rechazados
            </div>
          )}
        </div>

        {rec.warnings.map((w, i) => (
          <div key={i} className="alert alert-warn">
            <AlertTriangle size={16} /> {w}
          </div>
        ))}
      </section>
      {id > 0 && <LiveView meetingId={id} phase="recording" segments={transcript.data ?? []} />}
    </>
  );
}

export function Record() {
  const rec = useRecorder();
  return <div className="page">{rec.phase === "recording" || rec.phase === "stopping" ? <Live /> : <Setup />}</div>;
}
