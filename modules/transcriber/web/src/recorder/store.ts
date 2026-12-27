/**
 * Audio pendiente de enviar, en IndexedDB: sobrevive a un corte de red, a recargar la página y a un cierre inesperado.
 * Cada trozo se borra en cuanto el servidor confirma que lo tiene.
 */
import type { AudioChunk } from "./engine";

export interface StoredChunk extends AudioChunk {
  meetingId: number;
}

export interface StoredRecording {
  meetingId: number;
  title: string;
}

export interface ChunkStore {
  putChunk(c: StoredChunk): Promise<void>;
  deleteChunk(c: Pick<StoredChunk, "meetingId" | "source" | "seq">): Promise<void>;
  chunks(meetingId: number): Promise<StoredChunk[]>;
  putRecording(r: StoredRecording): Promise<void>;
  /** Olvida la grabación y todo su audio. */
  deleteRecording(meetingId: number): Promise<void>;
  recordings(): Promise<StoredRecording[]>;
}

const byPosition = (a: StoredChunk, b: StoredChunk) => a.offset - b.offset || a.source.localeCompare(b.source);

const done = <T>(r: IDBRequest<T>) =>
  new Promise<T>((resolve, reject) => {
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error ?? new Error("IndexedDB"));
  });

export class IdbStore implements ChunkStore {
  private db: Promise<IDBDatabase> | null = null;

  constructor(private name = "mt-recorder") {}

  private open(): Promise<IDBDatabase> {
    this.db ??= new Promise((resolve, reject) => {
      const r = indexedDB.open(this.name, 1);
      r.onupgradeneeded = () => {
        r.result.createObjectStore("recordings", { keyPath: "meetingId" });
        r.result.createObjectStore("chunks", { keyPath: ["meetingId", "source", "seq"] });
      };
      r.onsuccess = () => resolve(r.result);
      r.onerror = () => reject(r.error ?? new Error("IndexedDB"));
    });
    return this.db;
  }

  private async store(name: "chunks" | "recordings", mode: IDBTransactionMode) {
    return (await this.open()).transaction(name, mode).objectStore(name);
  }

  // Todas las claves de una reunión: [id] ≤ clave < [id, []] (un array ordena detrás de cualquier texto).
  private range(meetingId: number) {
    return IDBKeyRange.bound([meetingId], [meetingId, []]);
  }

  async putChunk(c: StoredChunk) {
    await done((await this.store("chunks", "readwrite")).put(c));
  }
  async deleteChunk(c: Pick<StoredChunk, "meetingId" | "source" | "seq">) {
    await done((await this.store("chunks", "readwrite")).delete([c.meetingId, c.source, c.seq]));
  }
  async chunks(meetingId: number) {
    const all = await done((await this.store("chunks", "readonly")).getAll(this.range(meetingId)));
    return (all as StoredChunk[]).sort(byPosition);
  }
  async putRecording(r: StoredRecording) {
    await done((await this.store("recordings", "readwrite")).put(r));
  }
  async deleteRecording(meetingId: number) {
    await done((await this.store("chunks", "readwrite")).delete(this.range(meetingId)));
    await done((await this.store("recordings", "readwrite")).delete(meetingId));
  }
  async recordings() {
    return (await done((await this.store("recordings", "readonly")).getAll())) as StoredRecording[];
  }
}

/** Sin IndexedDB (navegación privada, tests): el audio pendiente vive solo en la pestaña. */
export class MemoryStore implements ChunkStore {
  private c = new Map<string, StoredChunk>();
  private r = new Map<number, StoredRecording>();
  private key = (c: Pick<StoredChunk, "meetingId" | "source" | "seq">) => `${c.meetingId}/${c.source}/${c.seq}`;

  async putChunk(c: StoredChunk) {
    this.c.set(this.key(c), c);
  }
  async deleteChunk(c: Pick<StoredChunk, "meetingId" | "source" | "seq">) {
    this.c.delete(this.key(c));
  }
  async chunks(meetingId: number) {
    return [...this.c.values()].filter((c) => c.meetingId === meetingId).sort(byPosition);
  }
  async putRecording(r: StoredRecording) {
    this.r.set(r.meetingId, r);
  }
  async deleteRecording(meetingId: number) {
    for (const [k, c] of this.c) if (c.meetingId === meetingId) this.c.delete(k);
    this.r.delete(meetingId);
  }
  async recordings() {
    return [...this.r.values()];
  }
}

export const defaultStore = (): ChunkStore => (typeof indexedDB === "undefined" ? new MemoryStore() : new IdbStore());
