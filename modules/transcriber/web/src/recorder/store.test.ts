// @vitest-environment node
import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { IdbStore, MemoryStore, type StoredChunk } from "./store";

const chunk = (p: Partial<StoredChunk>): StoredChunk => ({
  meetingId: 1,
  seq: 0,
  source: "mic",
  offset: 0,
  seconds: 45,
  blob: new Blob(["audio"]),
  ...p,
});

describe.each([
  ["IndexedDB", () => new IdbStore(`t-${Math.random()}`)],
  ["memoria", () => new MemoryStore()],
])("almacén de trozos en %s", (_, make) => {
  it("keeps the audio of each meeting, in the order it was recorded", async () => {
    const s = make();
    await s.putRecording({ meetingId: 1, title: "A" });
    await s.putChunk(chunk({ seq: 1, offset: 45 }));
    await s.putChunk(chunk({ source: "system", offset: 0 }));
    await s.putChunk(chunk({}));
    await s.putChunk(chunk({ meetingId: 11 }));
    expect((await s.chunks(1)).map((c) => [c.source, c.seq])).toEqual([
      ["mic", 0],
      ["system", 0],
      ["mic", 1],
    ]);
    expect(await (await s.chunks(1))[0].blob.text()).toBe("audio");
    expect(await s.recordings()).toEqual([{ meetingId: 1, title: "A" }]);
  });

  it("replaces a piece with its final version", async () => {
    const s = make();
    await s.putChunk(chunk({ seconds: 5 }));
    await s.putChunk(chunk({ seconds: 45 }));
    expect((await s.chunks(1)).map((c) => c.seconds)).toEqual([45]);
  });

  it("deletes one piece, or a whole recording without touching the others", async () => {
    const s = make();
    await s.putRecording({ meetingId: 1, title: "A" });
    await s.putRecording({ meetingId: 2, title: "B" });
    for (const meetingId of [1, 2]) for (const seq of [0, 1]) await s.putChunk(chunk({ meetingId, seq, offset: seq }));
    await s.deleteChunk({ meetingId: 1, source: "mic", seq: 0 });
    expect((await s.chunks(1)).map((c) => c.seq)).toEqual([1]);
    await s.deleteRecording(1);
    expect(await s.chunks(1)).toEqual([]);
    expect(await s.chunks(2)).toHaveLength(2);
    expect((await s.recordings()).map((r) => r.meetingId)).toEqual([2]);
  });
});
