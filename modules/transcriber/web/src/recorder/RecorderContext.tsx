import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { assistant } from "../assistantApi";
import { useToast } from "../components/Toasts";
import type { Meeting } from "../types";
import { CHUNK_SECONDS, LIVE_CHUNK_SECONDS, SourceCapture, workletModuleUrl } from "./engine";
import { EMPTY_STATS, Outbox, type UploadStats } from "./outbox";
import { defaultStore, type ChunkStore } from "./store";

export type RecorderPhase = "idle" | "starting" | "recording" | "stopping";

export interface StartOptions {
  title: string;
  project: string;
  mic: boolean;
  system: boolean;
  /** Asistente en vivo: trozos cortos y seguimiento de la reunión por el módulo 3. */
  assistant?: boolean;
}

interface RecorderState {
  phase: RecorderPhase;
  meeting: Meeting | null;
  startedAt: number | null;
  chunkSeconds: number;
  assistant: boolean;
  analysers: { mic?: AnalyserNode; system?: AnalyserNode };
  stats: UploadStats;
  warnings: string[];
  error: string | null;
}

/** Grabación que se está terminando de enviar en segundo plano. */
export interface PendingUpload {
  meetingId: number;
  title: string;
  /** La recuperamos de una sesión que se cerró sin terminar. */
  recovered: boolean;
}

interface RecorderApi extends RecorderState {
  pending: PendingUpload[];
  start: (o: StartOptions) => Promise<void>;
  /** `sent` es false si aún queda audio por enviar: sigue en segundo plano. */
  stop: () => Promise<{ id: number; sent: boolean } | null>;
  dismissError: () => void;
}

/** Cada cuánto se guarda una copia del trozo a medio llenar: lo máximo que se pierde si el navegador se cierra. */
const DRAFT_MS = 5000;
/** Al terminar, cuánto se espera al envío antes de seguir en segundo plano. */
const FINISH_WAIT_MS = 15_000;
const INITIAL: RecorderState = {
  phase: "idle",
  meeting: null,
  startedAt: null,
  chunkSeconds: CHUNK_SECONDS,
  assistant: false,
  analysers: {},
  stats: EMPTY_STATS,
  warnings: [],
  error: null,
};

const NO_STORE = "El navegador no deja guardar una copia del audio: no cierres esta pestaña hasta terminar la reunión.";

const Ctx = createContext<RecorderApi | null>(null);

function describeMediaError(e: unknown): string {
  const name = e instanceof DOMException ? e.name : "";
  if (name === "NotAllowedError") return "Permiso denegado. Permite el acceso al micrófono / pantalla para grabar.";
  if (name === "NotFoundError") return "No se encontró ningún micrófono.";
  if (name === "NotReadableError") return "El micrófono está en uso por otra aplicación.";
  return e instanceof Error ? e.message : "No se pudo iniciar la grabación.";
}

export function RecorderProvider({ children, store }: { children: ReactNode; store?: ChunkStore }) {
  const [state, setState] = useState<RecorderState>(INITIAL);
  const [pending, setPending] = useState<PendingUpload[]>([]);
  const toast = useToast();
  const rt = useRef<{ ctx?: AudioContext; streams: MediaStream[]; captures: SourceCapture[]; drafts?: number }>({
    streams: [],
    captures: [],
  });

  const patch = (p: Partial<RecorderState>) => setState((s) => ({ ...s, ...p }));
  const warn = (w: string) => setState((s) => ({ ...s, warnings: [...s.warnings, w] }));

  // Una sola bandeja por sesión: sigue enviando aunque se navegue o empiece otra grabación.
  const [outbox] = useState(
    () =>
      new Outbox(store ?? defaultStore(), {
        onStats: (id, stats) => setState((s) => (s.meeting?.id === id ? { ...s, stats } : s)),
        onStoreError: () =>
          setState((s) => (s.warnings.includes(NO_STORE) ? s : { ...s, warnings: [...s.warnings, NO_STORE] })),
      }),
  );

  const track = useCallback((p: PendingUpload, sent: Promise<void>) => {
    setPending((all) => [...all, p]);
    void sent.then(() => setPending((all) => all.filter((x) => x.meetingId !== p.meetingId)));
  }, []);

  // Al abrir la web, envía y cierra lo que otra sesión dejó a medias.
  useEffect(() => {
    void outbox.resume().then((found) => {
      for (const { recording, sent } of found) {
        track({ ...recording, recovered: true }, sent);
        void sent.then(() =>
          toast(`Grabación recuperada: ${recording.title || `reunión #${recording.meetingId}`}`, "ok"),
        );
      }
    });
    const online = () => outbox.retryNow();
    window.addEventListener("online", online);
    return () => window.removeEventListener("online", online);
  }, [outbox, toast, track]);

  const teardown = () => {
    clearInterval(rt.current.drafts);
    rt.current.streams.forEach((s) => s.getTracks().forEach((t) => t.stop()));
    void rt.current.ctx?.close().catch(() => undefined);
    rt.current = { streams: [], captures: [] };
  };

  const start = useCallback(
    async (o: StartOptions) => {
      setState({ ...INITIAL, phase: "starting" });
      let meeting: Meeting | null = null;
      try {
        const streams: { mic?: MediaStream; system?: MediaStream } = {};
        if (o.mic) {
          streams.mic = await navigator.mediaDevices.getUserMedia({
            audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
          });
          rt.current.streams.push(streams.mic);
        }
        if (o.system) {
          try {
            const display = await navigator.mediaDevices.getDisplayMedia({
              video: true,
              audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
              systemAudio: "include",
              selfBrowserSurface: "exclude",
            } as unknown as DisplayMediaStreamOptions);
            rt.current.streams.push(display);
            const tracks = display.getAudioTracks();
            if (tracks.length) {
              streams.system = new MediaStream(tracks);
              tracks[0].addEventListener("ended", () =>
                warn("Se dejó de compartir la pantalla: el audio de los demás ya no se está grabando."),
              );
            } else {
              warn('No se compartió el audio del sistema. Marca "Compartir audio del sistema" al elegir la pantalla.');
            }
          } catch (e) {
            if (!streams.mic) throw e;
            warn("No se compartió la pantalla: solo se graba tu micrófono.");
          }
        }
        if (!streams.mic && !streams.system) throw new Error("No hay ninguna fuente de audio activa.");

        meeting = await api.createMeeting(o.title.trim(), o.project.trim());
        const ctx = new AudioContext();
        rt.current.ctx = ctx;
        await ctx.audioWorklet.addModule(workletModuleUrl());
        await ctx.resume();

        const chunkSeconds = o.assistant ? LIVE_CHUNK_SECONDS : CHUNK_SECONDS;
        const id = meeting.id;
        await outbox.open({ meetingId: id, title: meeting.title });
        const analysers: RecorderState["analysers"] = {};
        for (const source of ["mic", "system"] as const) {
          const stream = streams[source];
          if (!stream) continue;
          const cap = new SourceCapture(ctx, stream, source, (c) => outbox.add(id, c), chunkSeconds);
          rt.current.captures.push(cap);
          analysers[source] = cap.analyser;
        }
        rt.current.drafts = window.setInterval(() => {
          for (const cap of rt.current.captures) {
            const c = cap.snapshot();
            if (c) void outbox.draft(id, c);
          }
        }, DRAFT_MS);
        let following = false;
        if (o.assistant) {
          try {
            await assistant.follow(meeting.id);
            following = true;
          } catch {
            warn("No se pudo activar el asistente en vivo. Puedes activarlo desde la reunión.");
          }
        }
        patch({ phase: "recording", meeting, startedAt: Date.now(), analysers, chunkSeconds, assistant: following });
      } catch (e) {
        teardown();
        if (meeting) {
          void outbox.discard(meeting.id);
          void api.deleteMeeting(meeting.id).catch(() => undefined);
        }
        setState((s) => ({ ...INITIAL, warnings: s.warnings, error: describeMediaError(e) }));
      }
    },
    [outbox],
  );

  const stop = useCallback(async () => {
    const { captures } = rt.current;
    const meeting = state.meeting;
    if (!meeting) return null;
    patch({ phase: "stopping" });
    await Promise.all(captures.map((c) => c.stop()));
    teardown();
    const finishing = outbox.finish(meeting.id);
    const sent = await Promise.race([
      finishing.then(() => true),
      new Promise<false>((r) => setTimeout(() => r(false), FINISH_WAIT_MS)),
    ]);
    if (!sent) track({ meetingId: meeting.id, title: meeting.title, recovered: false }, finishing);
    setState(INITIAL);
    return { id: meeting.id, sent };
  }, [state.meeting, outbox, track]);

  // Evita cerrar la pestaña a mitad de una grabación.
  useEffect(() => {
    if (state.phase !== "recording" && state.phase !== "stopping") return;
    const h = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [state.phase]);

  const dismissError = useCallback(() => patch({ error: null, warnings: [] }), []);

  return <Ctx.Provider value={{ ...state, pending, start, stop, dismissError }}>{children}</Ctx.Provider>;
}

export function useRecorder(): RecorderApi {
  const v = useContext(Ctx);
  if (!v) throw new Error("useRecorder fuera de RecorderProvider");
  return v;
}

export function useElapsed(startedAt: number | null): number {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!startedAt) return;
    const t = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(t);
  }, [startedAt]);
  return startedAt ? Math.max(0, (now - startedAt) / 1000) : 0;
}
