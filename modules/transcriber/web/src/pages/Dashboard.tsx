import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Mic, Search } from "lucide-react";
import { api } from "../api";
import { fmtDuration, fmtMonth, fmtRelative, isBusy, meetingTitle, phaseOf, plural } from "../format";
import { fold } from "../text";
import type { MeetingItem } from "../types";
import { Chip, Empty, ProgressBar, ProjectTag, SearchBox, Spinner, StatusPill } from "../components/ui";

function MeetingCard({ m }: { m: MeetingItem }) {
  const phase = phaseOf(m);
  const busy = isBusy(phase);
  const { data: p } = useQuery({
    queryKey: ["progress", m.id],
    queryFn: () => api.progress(m.id),
    enabled: phase !== "ready",
    refetchInterval: busy ? 3000 : false,
  });
  const ratio = p && p.chunks_total ? p.chunks_done / p.chunks_total : 0;
  const duration = fmtDuration(m.created_at, m.finished_at);

  return (
    <Link to={`/meetings/${m.id}`} className="meeting-card">
      <h3>{meetingTitle(m)}</h3>
      <div className="meta">
        <span>{fmtRelative(m.created_at)}</span>
        {duration && <span>{duration}</span>}
        <ProjectTag name={m.project} />
      </div>
      <StatusPill phase={phase} />
      {phase === "transcribing" && (
        <div className="meeting-card-progress">
          <ProgressBar value={ratio} />
          <span className="muted small">{p ? `${p.chunks_done}/${p.chunks_total} fragmentos` : "…"}</span>
        </div>
      )}
      {phase === "analyzing" && (
        <div className="meeting-card-progress">
          <ProgressBar value={1} indeterminate />
          <span className="muted small">La IA está leyendo la transcripción…</span>
        </div>
      )}
    </Link>
  );
}

export function Dashboard() {
  const navigate = useNavigate();
  const [project, setProject] = useState<string | null>(null);
  const [filter, setFilter] = useState("");

  const {
    data: meetings,
    isLoading,
    error,
  } = useQuery({
    queryKey: ["meetings"],
    queryFn: api.meetings,
    refetchInterval: (q) =>
      q.state.data?.some((m) => phaseOf(m) !== "ready" && phaseOf(m) !== "failed") ? 4000 : 20_000,
  });

  const projects = useMemo(
    () => [...new Set((meetings ?? []).map((m) => m.project).filter(Boolean))].sort(),
    [meetings],
  );
  const visible = useMemo(() => {
    const f = fold(filter.trim());
    return (meetings ?? []).filter(
      (m) => (!project || m.project === project) && (!f || fold(meetingTitle(m)).includes(f)),
    );
  }, [meetings, project, filter]);
  const processing = (meetings ?? []).filter((m) => isBusy(phaseOf(m))).length;
  const groups = useMemo(() => {
    const byMonth = new Map<string, MeetingItem[]>();
    for (const m of visible) byMonth.set(fmtMonth(m.created_at), [...(byMonth.get(fmtMonth(m.created_at)) ?? []), m]);
    return [...byMonth];
  }, [visible]);

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Reuniones</h1>
          <p className="muted">
            {meetings?.length
              ? [
                  plural(meetings.length, "reunión", "reuniones"),
                  projects.length > 0 && plural(projects.length, "proyecto", "proyectos"),
                  processing > 0 && `${processing} en proceso`,
                ]
                  .filter(Boolean)
                  .join(" · ")
              : "Graba, transcribe y resume tus reuniones sin que nada salga de tu ordenador."}
          </p>
        </div>
        <button className="btn btn-record" onClick={() => navigate("/record")}>
          <Mic size={17} /> Nueva grabación
        </button>
      </header>

      {meetings && meetings.length > 0 && (
        <div className="filters">
          <SearchBox value={filter} onChange={setFilter} label="Filtrar por título" />
          {projects.length > 0 && (
            <div className="chips" role="group" aria-label="Proyecto">
              <Chip on={!project} onClick={() => setProject(null)}>
                Todos
              </Chip>
              {projects.map((p) => (
                <Chip key={p} on={project === p} onClick={() => setProject(p)}>
                  #{p}
                </Chip>
              ))}
            </div>
          )}
        </div>
      )}

      {isLoading && (
        <div className="center-pad">
          <Spinner size={22} />
        </div>
      )}
      {error && <div className="alert alert-error">{(error as Error).message}</div>}
      {meetings && meetings.length === 0 && (
        <Empty icon={<Mic size={26} />} title="Aún no hay reuniones">
          Graba la primera y aparecerá aquí con su transcripción y análisis.
          <p style={{ marginTop: 16 }}>
            <button className="btn btn-primary" onClick={() => navigate("/record")}>
              <Mic size={16} /> Grabar ahora
            </button>
          </p>
        </Empty>
      )}
      {meetings && meetings.length > 0 && visible.length === 0 && (
        <Empty icon={<Search size={24} />} title="Sin resultados">
          Prueba con otro filtro.
        </Empty>
      )}
      {groups.map(([month, list]) => (
        <section key={month} className="meeting-group">
          <h2>{month}</h2>
          <div className="card meeting-list">
            {list.map((m) => (
              <MeetingCard key={m.id} m={m} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
