/**
 * Bandeja de salida de las grabaciones: guarda cada trozo antes de enviarlo, lo reintenta hasta que el servidor lo
 * confirma y, cuando no queda ninguno, cierra la reunión. Al abrir la web recupera lo que otra sesión dejó a medias.
 */
import { api, ApiError } from "../api";
import type { AudioChunk } from "./engine";
import type { ChunkStore, StoredChunk, StoredRecording } from "./store";

export interface UploadStats {
  sent: number;
  queued: number;
  failed: number;
  retrying: boolean;
  secondsSent: number;
}

export const EMPTY_STATS: UploadStats = { sent: 0, queued: 0, failed: 0, retrying: false, secondsSent: 0 };

type Task =
  | { kind: "chunk"; meetingId: number; chunk: StoredChunk; saved: Promise<void> }
  | { kind: "finish"; meetingId: number };

interface Options {
  /** Cambios en los envíos de una reunión. */
  onStats?: (meetingId: number, stats: UploadStats) => void;
  /** El audio no se pudo guardar en el navegador: solo está en memoria. */
  onStoreError?: () => void;
  retryBaseMs?: number;
}

/** Un 4xx no se arregla reintentando; un token caducado, un límite o un corte, sí. */
const isPermanent = (e: unknown) =>
  e instanceof ApiError && e.status >= 400 && e.status < 500 && ![401, 408, 429].includes(e.status);

const lockName = (meetingId: number) => `mt-recording-${meetingId}`;

export class Outbox {
  private queue: Task[] = [];
  private busy = false;
  private stats = new Map<number, UploadStats>();
  private finished = new Map<number, () => void>();
  private releases = new Map<number, () => void>();
  private wake: (() => void) | null = null;

  constructor(
    private store: ChunkStore,
    private o: Options = {},
  ) {}

  /** Empieza una grabación. Mientras dure, las demás pestañas saben que está viva y no la recuperan. */
  async open(r: StoredRecording) {
    this.stats.set(r.meetingId, EMPTY_STATS);
    if (navigator.locks) {
      void navigator.locks.request(
        lockName(r.meetingId),
        () => new Promise<void>((release) => this.releases.set(r.meetingId, release)),
      );
    }
    await this.save(() => this.store.putRecording(r));
  }

  add(meetingId: number, chunk: AudioChunk) {
    const stored = { ...chunk, meetingId };
    this.enqueue(
      stored,
      this.save(() => this.store.putChunk(stored)),
    );
    void this.pump();
  }

  /** Copia de seguridad del trozo que se está llenando. No se envía: el definitivo la sustituye. */
  draft(meetingId: number, chunk: AudioChunk) {
    return this.save(() => this.store.putChunk({ ...chunk, meetingId }));
  }

  /** Cierra la reunión cuando se haya enviado todo. La promesa se cumple entonces, tarde lo que tarde. */
  finish(meetingId: number): Promise<void> {
    const sent = new Promise<void>((resolve) => this.finished.set(meetingId, resolve));
    this.queue.push({ kind: "finish", meetingId });
    void this.pump();
    return sent;
  }

  async discard(meetingId: number) {
    this.queue = this.queue.filter((t) => t.meetingId !== meetingId);
    await this.forget(meetingId);
  }

  /** Envía y cierra lo que quedó de sesiones anteriores. Devuelve cada una con la promesa de su envío. */
  async resume(): Promise<{ recording: StoredRecording; sent: Promise<void> }[]> {
    const recovered: { recording: StoredRecording; sent: Promise<void> }[] = [];
    for (const r of await this.store.recordings().catch(() => [])) {
      if (this.stats.has(r.meetingId) || (await this.isAlive(r.meetingId))) continue;
      this.stats.set(r.meetingId, EMPTY_STATS);
      for (const c of await this.store.chunks(r.meetingId)) this.enqueue(c);
      recovered.push({ recording: r, sent: this.finish(r.meetingId) });
    }
    return recovered;
  }

  /** Reintenta ya, sin esperar a que venza la pausa (p. ej. al volver la red). */
  retryNow() {
    this.wake?.();
  }

  private async isAlive(meetingId: number): Promise<boolean> {
    if (!navigator.locks) return false;
    return navigator.locks.request(lockName(meetingId), { ifAvailable: true }, async (lock) => lock === null);
  }

  private enqueue(chunk: StoredChunk, saved = Promise.resolve()) {
    this.queue.push({ kind: "chunk", meetingId: chunk.meetingId, chunk, saved });
    this.update(chunk.meetingId, (s) => ({ queued: s.queued + 1 }));
  }

  private async save(write: () => Promise<void>) {
    try {
      await write();
    } catch {
      this.o.onStoreError?.();
    }
  }

  private update(meetingId: number, change: (s: UploadStats) => Partial<UploadStats>) {
    const before = this.stats.get(meetingId) ?? EMPTY_STATS;
    const after = { ...before, ...change(before) };
    this.stats.set(meetingId, after);
    this.o.onStats?.(meetingId, after);
  }

  private async forget(meetingId: number) {
    this.releases.get(meetingId)?.();
    this.releases.delete(meetingId);
    await this.store.deleteRecording(meetingId).catch(() => undefined);
    this.stats.delete(meetingId);
    this.finished.get(meetingId)?.();
    this.finished.delete(meetingId);
  }

  private async pump() {
    if (this.busy) return;
    this.busy = true;
    while (this.queue.length) {
      const task = this.queue[0];
      if (task.kind === "chunk") await task.saved; // así el borrado posterior no se cruza con el guardado
      const ok = await this.send(task);
      if (this.queue[0] === task)
        this.queue.shift(); // si no lo es, se descartó la reunión mientras tanto
      else continue;
      if (task.kind === "finish") {
        await this.forget(task.meetingId);
        continue;
      }
      await this.store.deleteChunk(task.chunk).catch(() => undefined);
      this.update(task.meetingId, (s) => ({
        queued: s.queued - 1,
        sent: s.sent + (ok ? 1 : 0),
        failed: s.failed + (ok ? 0 : 1),
        secondsSent: s.secondsSent + (ok ? task.chunk.seconds : 0),
        retrying: false,
      }));
    }
    this.busy = false;
  }

  /** true si el servidor lo aceptó, false si lo rechazó. Mientras no conteste, insiste. */
  private async send(task: Task): Promise<boolean> {
    const base = this.o.retryBaseMs ?? 1000;
    for (let attempt = 1; ; attempt++) {
      if (this.queue[0] !== task) return false;
      try {
        if (task.kind === "finish") await api.finish(task.meetingId);
        else await api.uploadChunk(task.meetingId, toForm(task.chunk));
        return true;
      } catch (e) {
        if (isPermanent(e)) return false;
        this.update(task.meetingId, () => ({ retrying: true }));
        await this.pause(Math.min(base * 2 ** attempt, 15 * base));
      }
    }
  }

  private pause(ms: number) {
    return new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, ms);
      this.wake = () => {
        clearTimeout(timer);
        resolve();
      };
    });
  }
}

function toForm(c: StoredChunk): FormData {
  const form = new FormData();
  const name = `${String(c.seq).padStart(6, "0")}_${c.source}.wav`;
  form.append("file", new File([c.blob], name, { type: "audio/wav" }));
  form.append("seq", String(c.seq));
  form.append("offset_seconds", c.offset.toFixed(3));
  form.append("source", c.source);
  return form;
}
