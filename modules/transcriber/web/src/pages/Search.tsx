import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Sparkles, TextSearch } from "lucide-react";
import { api } from "../api";
import { Chip, Empty, highlight, SearchBox } from "../components/ui";
import { fmtDate, fmtTs, meetingTitle, plural, SPEAKER } from "../format";
import type { SearchHit } from "../types";

const LIMIT = 100;
/** Desde el principio del día elegido, en la hora de quien busca. `plus` suma días. */
const dayStart = (day: string, plus = 0) => {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d + plus).toISOString();
};

/** Búsqueda en todas las reuniones. Lo buscado vive en la dirección: se puede guardar, compartir y volver atrás. */
export function Search() {
  const [params, setParams] = useSearchParams();
  const term = params.get("q") ?? "";
  const project = params.get("project") ?? "";
  const from = params.get("from") ?? "";
  const to = params.get("to") ?? "";
  const meaning = params.get("mode") === "meaning";
  const [text, setText] = useState(term);

  const change = (key: string, value: string) =>
    setParams(
      (now) => {
        if (value) now.set(key, value);
        else now.delete(key);
        return now;
      },
      { replace: true },
    );
  useEffect(() => {
    if (text.trim() === term) return;
    const t = setTimeout(() => change("q", text.trim()), 300);
    return () => clearTimeout(t);
  }, [text]); // eslint-disable-line react-hooks/exhaustive-deps -- solo cuando se escribe
  useEffect(() => {
    setText((now) => (now.trim() === term ? now : term)); // atrás y adelante del navegador
  }, [term]);

  const where = { project, since: from && dayStart(from), until: to && dayStart(to, 1) };
  const {
    data: hits,
    isFetching,
    error,
  } = useQuery({
    queryKey: ["search", term, where, meaning],
    queryFn: () => api.search(term, where, meaning ? 15 : LIMIT, meaning),
    enabled: term.length >= 2,
    placeholderData: (prev) => prev,
    retry: false,
  });
  const { data: meetings } = useQuery({ queryKey: ["meetings"], queryFn: api.meetings });
  const projects = useMemo(
    () => [...new Set([...(meetings ?? []).map((m) => m.project), project].filter(Boolean))].sort(),
    [meetings, project],
  );
  const groups = useMemo(() => {
    const byMeeting = new Map<number, SearchHit[]>();
    for (const h of hits ?? []) byMeeting.set(h.meeting_id, [...(byMeeting.get(h.meeting_id) ?? []), h]);
    return [...byMeeting];
  }, [hits]);

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Buscar</h1>
          <p className="muted">
            Encuentra cualquier frase dicha en cualquier reunión. Por significado, aunque se dijera con otras palabras.
          </p>
        </div>
      </header>

      <SearchBox
        large
        autoFocus
        value={text}
        onChange={setText}
        label="Buscar en todas las reuniones"
        placeholder="presupuesto, fecha de entrega…"
        busy={isFetching}
      />
      <div className="chips" role="group" aria-label="Cómo buscar">
        <Chip on={!meaning} onClick={() => change("mode", "")}>
          Por palabras
        </Chip>
        <Chip on={meaning} onClick={() => change("mode", "meaning")}>
          <Sparkles size={13} aria-hidden /> Por significado
        </Chip>
      </div>
      <div className="search-filters">
        <label className="field">
          <span>Proyecto</span>
          <select className="input" value={project} onChange={(e) => change("project", e.target.value)}>
            <option value="">Todos</option>
            {projects.map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Desde</span>
          <input className="input" type="date" value={from} max={to} onChange={(e) => change("from", e.target.value)} />
        </label>
        <label className="field">
          <span>Hasta</span>
          <input className="input" type="date" value={to} min={from} onChange={(e) => change("to", e.target.value)} />
        </label>
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          {error.message}
        </div>
      )}
      {term.length < 2 ? (
        <Empty icon={<TextSearch size={24} />} title="Escribe al menos 2 letras" />
      ) : error ? null : hits && !hits.length ? (
        <Empty icon={<TextSearch size={24} />} title="Sin coincidencias">
          {meaning ? "Ninguna reunión preparada todavía habla de" : "Nadie dijo"} «{term}» en{" "}
          {project || from || to ? "las reuniones elegidas" : "ninguna reunión transcrita"}.
        </Empty>
      ) : (
        <div className="search-results">
          {hits && (
            <p className="muted small" role="status">
              {meaning
                ? "Lo más parecido"
                : hits.length === LIMIT
                  ? `Las ${LIMIT} más recientes`
                  : plural(hits.length, "coincidencia", "coincidencias")}{" "}
              en {plural(groups.length, "reunión", "reuniones")}
            </p>
          )}
          {groups.map(([id, list]) => (
            <section key={id} className="card search-group">
              <Link to={`/meetings/${id}`} className="search-group-head">
                <h2>{meetingTitle({ id, title: list[0].meeting_title })}</h2>
                <span className="muted small">
                  {fmtDate(list[0].meeting_date)}
                  {list[0].project && ` · #${list[0].project}`}
                </span>
              </Link>
              {list.map((h) => (
                <Link key={h.segment_id} to={`/meetings/${id}?seg=${h.segment_id}`} className="search-hit">
                  <span className="bubble-ts mono">{fmtTs(h.start)}</span>
                  <span>
                    {!meaning && <span className="muted small">{SPEAKER[h.source]}: </span>}
                    {highlight(h.text, term)}
                  </span>
                </Link>
              ))}
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
