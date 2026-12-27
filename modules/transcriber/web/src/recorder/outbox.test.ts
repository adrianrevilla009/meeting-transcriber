import { beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";
import { api, ApiError } from "../api";
import type { AudioChunk } from "./engine";
import { Outbox, type UploadStats } from "./outbox";
import { MemoryStore } from "./store";

const chunk = (seq: number, source: AudioChunk["source"] = "mic"): AudioChunk => ({
  seq,
  source,
  offset: seq * 45,
  seconds: 45,
  blob: new Blob(["x"]),
});
const REC = { meetingId: 9, title: "Kickoff" };

describe("Outbox", () => {
  let upload: MockInstance<typeof api.uploadChunk>;
  let finish: MockInstance<typeof api.finish>;
  let store: MemoryStore;
  let stats: UploadStats[];
  const make = () => new Outbox(store, { retryBaseMs: 1, onStats: (_, s) => stats.push(s) });

  beforeEach(() => {
    store = new MemoryStore();
    stats = [];
    upload = vi.spyOn(api, "uploadChunk").mockResolvedValue({});
    finish = vi.spyOn(api, "finish").mockResolvedValue({} as never);
  });

  it("uploads in order with the right form fields and then closes the meeting", async () => {
    const box = make();
    await box.open(REC);
    box.add(9, chunk(0));
    box.add(9, chunk(1));
    await box.finish(9);
    expect(upload).toHaveBeenCalledTimes(2);
    const [id, form] = upload.mock.calls[1];
    expect(id).toBe(9);
    expect(form.get("seq")).toBe("1");
    expect(form.get("offset_seconds")).toBe("45.000");
    expect(form.get("source")).toBe("mic");
    expect((form.get("file") as File).name).toBe("000001_mic.wav");
    expect(stats.at(-1)).toMatchObject({ sent: 2, queued: 0, failed: 0, secondsSent: 90 });
    expect(finish).toHaveBeenCalledExactlyOnceWith(9);
    expect(finish.mock.invocationCallOrder[0]).toBeGreaterThan(upload.mock.invocationCallOrder[1]);
    expect(await store.recordings()).toEqual([]);
    expect(await store.chunks(9)).toEqual([]);
  });

  it("keeps trying for as long as the network is down, and loses nothing", async () => {
    let down = 20;
    upload.mockImplementation(async () => {
      if (down-- > 0) throw new ApiError(0, "sin red");
      return {};
    });
    finish.mockRejectedValueOnce(new ApiError(503, "x"));
    const box = make();
    await box.open(REC);
    box.add(9, chunk(0));
    await vi.waitFor(async () => expect(await store.chunks(9)).toHaveLength(1)); // a salvo mientras tanto
    expect(stats.at(-1)).toMatchObject({ queued: 1, failed: 0 });
    await box.finish(9);
    expect(upload).toHaveBeenCalledTimes(21);
    expect(finish).toHaveBeenCalledTimes(2);
    expect(stats.some((s) => s.sent === 1 && s.failed === 0 && !s.retrying)).toBe(true);
  });

  it("does not insist when the server rejects a chunk, and goes on with the next", async () => {
    upload.mockRejectedValueOnce(new ApiError(413, "Trozo demasiado grande"));
    const box = make();
    await box.open(REC);
    box.add(9, chunk(0));
    box.add(9, chunk(1));
    await box.finish(9);
    expect(upload).toHaveBeenCalledTimes(2);
    expect(stats.at(-1)).toMatchObject({ sent: 1, failed: 1, queued: 0 });
  });

  it("retries at once when the network comes back", async () => {
    upload.mockRejectedValueOnce(new ApiError(0, "sin red"));
    const box = new Outbox(store, { retryBaseMs: 60_000 });
    await box.open(REC);
    box.add(9, chunk(0));
    const sent = box.finish(9);
    await vi.waitFor(() => expect(upload).toHaveBeenCalledTimes(1));
    await new Promise((r) => setTimeout(r, 5));
    box.retryNow();
    await sent;
    expect(upload).toHaveBeenCalledTimes(2);
  });

  it("recovers a recording whose tab was closed, with the copy of its last piece", async () => {
    upload.mockImplementation(() => new Promise(() => undefined)); // la pestaña muere con el envío a medias
    const dead = make();
    await dead.open(REC);
    dead.add(9, chunk(0));
    await dead.draft(9, chunk(1));
    await dead.draft(9, { ...chunk(1), seconds: 20 });

    upload.mockReset().mockResolvedValue({});
    const box = make();
    const [found] = await box.resume();
    expect(found.recording).toEqual(REC);
    await found.sent;
    expect(upload.mock.calls.map(([, form]) => form.get("seq"))).toEqual(["0", "1"]);
    expect(finish).toHaveBeenCalledExactlyOnceWith(9);
    expect(await store.recordings()).toEqual([]);
  });

  it("leaves alone its own recordings and those alive in another tab", async () => {
    const box = make();
    await box.open(REC);
    expect(await box.resume()).toEqual([]);

    const held = new Set<string>();
    const request = vi.fn(async (name: string, a: unknown, b?: (lock: unknown) => unknown) => {
      if (typeof a === "function") return void held.add(name);
      return b!(held.has(name) ? null : {});
    });
    vi.stubGlobal("navigator", { locks: { request } });
    const other = make();
    await other.open({ meetingId: 10, title: "Otra" });
    await store.deleteRecording(9);
    expect(await make().resume()).toEqual([]);
    held.clear(); // se cerró: el navegador suelta el cerrojo
    expect((await make().resume()).map((r) => r.recording.meetingId)).toEqual([10]);
    vi.unstubAllGlobals();
  });

  it("discarding a meeting forgets its audio and stops sending it", async () => {
    upload.mockRejectedValue(new ApiError(0, "sin red"));
    const box = make();
    await box.open(REC);
    box.add(9, chunk(0));
    await box.discard(9);
    await new Promise((r) => setTimeout(r, 40));
    const calls = upload.mock.calls.length;
    await new Promise((r) => setTimeout(r, 40));
    expect(upload.mock.calls.length).toBe(calls);
    expect(await store.recordings()).toEqual([]);
  });

  it("still uploads when the browser cannot store anything, and says so", async () => {
    const broken = new MemoryStore();
    broken.putChunk = broken.putRecording = () => Promise.reject(new Error("QuotaExceededError"));
    const onStoreError = vi.fn();
    const box = new Outbox(broken, { onStoreError });
    await box.open(REC);
    box.add(9, chunk(0));
    await box.finish(9);
    expect(upload).toHaveBeenCalledTimes(1);
    expect(onStoreError).toHaveBeenCalled();
  });
});
