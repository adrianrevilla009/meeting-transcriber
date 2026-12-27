import { describe, expect, it, vi } from "vitest";
import {
  CHUNK_SECONDS,
  ChunkAccumulator,
  encodeWav,
  LIVE_CHUNK_SECONDS,
  resample,
  SourceCapture,
  type AudioChunk,
} from "./engine";

// jsdom no implementa Blob.arrayBuffer(); FileReader sí.
const readBlob = (blob: Blob) =>
  new Promise<ArrayBuffer>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result as ArrayBuffer);
    r.onerror = () => reject(r.error);
    r.readAsArrayBuffer(blob);
  });

async function wavInfo(blob: Blob) {
  const v = new DataView(await readBlob(blob));
  const str = (o: number, n: number) => String.fromCharCode(...Array.from({ length: n }, (_, i) => v.getUint8(o + i)));
  return {
    riff: str(0, 4),
    wave: str(8, 4),
    format: v.getUint16(20, true),
    channels: v.getUint16(22, true),
    rate: v.getUint32(24, true),
    bits: v.getUint16(34, true),
    dataBytes: v.getUint32(40, true),
    sample: (i: number) => v.getInt16(44 + i * 2, true),
  };
}

describe("resample", () => {
  it("returns the same buffer when rates match", () => {
    const x = new Float32Array([1, 2, 3]);
    expect(resample(x, 16000, 16000)).toBe(x);
  });

  it("downsamples 48k → 16k averaging each window (low-pass)", () => {
    const x = new Float32Array([0, 0.3, 0.6, 1, 1, 1, -1, -1, -1]);
    const out = resample(x, 48000, 16000);
    expect(out).toHaveLength(3);
    expect(Array.from(out)).toEqual([expect.closeTo(0.3), expect.closeTo(1), expect.closeTo(-1)]);
  });

  it("handles non-integer ratios (44.1k) with the right length", () => {
    const out = resample(new Float32Array(44100), 44100, 16000);
    expect(out.length).toBe(16000);
  });

  it("upsamples by interpolation", () => {
    const out = resample(new Float32Array([0, 1]), 8000, 16000);
    expect(out).toHaveLength(4);
    expect(out[1]).toBeCloseTo(0.5);
  });
});

describe("encodeWav", () => {
  it("writes a valid 16-bit PCM mono header", async () => {
    const info = await wavInfo(encodeWav(new Float32Array(160), 16000));
    expect(info).toMatchObject({
      riff: "RIFF",
      wave: "WAVE",
      format: 1,
      channels: 1,
      rate: 16000,
      bits: 16,
      dataBytes: 320,
    });
  });

  it("scales and clips samples", async () => {
    const info = await wavInfo(encodeWav(new Float32Array([0, 1, -1, 2, -2, 0.5]), 16000));
    expect([0, 1, 2, 3, 4].map(info.sample)).toEqual([0, 32767, -32768, 32767, -32768]);
    expect(info.sample(5)).toBe(Math.floor(0.5 * 0x7fff));
  });
});

describe("ChunkAccumulator", () => {
  const block = (n: number) => new Float32Array(n).fill(0.1);

  it("emits a chunk each time chunkSeconds of audio accumulates, with increasing seq and offsets", () => {
    const chunks: AudioChunk[] = [];
    const acc = new ChunkAccumulator("mic", 1000, (c) => chunks.push(c), 2); // 2 s a 1 kHz
    for (let i = 0; i < 9; i++) acc.push(block(500)); // 4,5 s
    expect(chunks.map((c) => [c.seq, c.offset, c.seconds])).toEqual([
      [0, 0, 2],
      [1, 2, 2],
    ]);
    expect(chunks.every((c) => c.source === "mic" && c.blob.type === "audio/wav")).toBe(true);
  });

  it("cuts at a pause near the end of the chunk, so no word is split in two", () => {
    const chunks: AudioChunk[] = [];
    const acc = new ChunkAccumulator("mic", 1000, (c) => chunks.push(c), 10);
    const pause = new Float32Array(500).fill(0.005); // ruido de fondo, no silencio digital
    const talk = (n: number) => Array.from({ length: n }, () => acc.push(block(500)));
    talk(6);
    acc.push(pause); // a los 3 s: demasiado pronto
    talk(9);
    expect(chunks).toHaveLength(0);
    acc.push(pause); // a los 8,5 s
    talk(20); // y después nadie calla: se corta a los 10 s
    expect(chunks.map((c) => [c.seq, c.offset, c.seconds])).toEqual([
      [0, 0, 8.5],
      [1, 8.5, 10],
    ]);
  });

  it("flush emits the tail only if it is long enough", () => {
    const chunks: AudioChunk[] = [];
    const acc = new ChunkAccumulator("system", 1000, (c) => chunks.push(c), 10);
    acc.push(block(300));
    acc.flush(0.5);
    expect(chunks).toHaveLength(0); // 0,3 s: se descarta
    acc.push(block(400));
    acc.flush(0.5);
    expect(chunks.map((c) => [c.seq, c.offset, c.seconds])).toEqual([[0, 0, 0.7]]);
  });

  it("encodes chunks at 16 kHz regardless of the capture rate", async () => {
    const chunks: AudioChunk[] = [];
    const acc = new ChunkAccumulator("mic", 48000, (c) => chunks.push(c), 1);
    acc.push(block(48000));
    const info = await wavInfo(chunks[0].blob);
    expect(info.rate).toBe(16000);
    expect(info.dataBytes).toBe(16000 * 2);
  });
});

vi.mock("../api", async (orig) => {
  const mod = await orig<typeof import("../api")>();
  return { ...mod, api: { ...mod.api, uploadChunk: vi.fn() } };
});

describe("snapshot", () => {
  it("copies what is being filled without cutting it", () => {
    const chunks: AudioChunk[] = [];
    const acc = new ChunkAccumulator("mic", 1000, (c) => chunks.push(c), 10);
    expect(acc.snapshot()).toBeNull();
    acc.push(new Float32Array(12_000));
    acc.push(new Float32Array(3000));
    expect(acc.snapshot()).toMatchObject({ seq: 1, source: "mic", offset: 12, seconds: 3 });
    expect(chunks).toHaveLength(1);
    acc.flush();
    expect(chunks[1]).toMatchObject({ seq: 1, offset: 12, seconds: 3 }); // el definitivo sustituye a la copia
  });
});

describe("chunk length", () => {
  const block = (seconds: number) => new Float32Array(seconds * 1000).fill(0.1); // 1 kHz

  it("uses 45 s by default and a shorter 12 s for the live assistant", () => {
    expect(CHUNK_SECONDS).toBe(45);
    expect(LIVE_CHUNK_SECONDS).toBe(12);
    expect(LIVE_CHUNK_SECONDS).toBeLessThan(CHUNK_SECONDS);
  });

  it("ChunkAccumulator cuts at the default length when none is given", () => {
    const chunks: AudioChunk[] = [];
    const acc = new ChunkAccumulator("mic", 1000, (c) => chunks.push(c));
    acc.push(block(44));
    expect(chunks).toHaveLength(0);
    acc.push(block(1));
    expect(chunks.map((c) => c.seconds)).toEqual([45]);
  });

  describe("SourceCapture", () => {
    class FakeNode {
      static last: FakeNode;
      port: {
        onmessage: ((e: { data: { data: Float32Array; final: boolean } }) => void) | null;
        postMessage: () => void;
      } = { onmessage: null, postMessage: () => undefined };
      constructor() {
        FakeNode.last = this;
      }
      connect = () => ({ connect: () => undefined });
      disconnect = () => undefined;
    }

    const ctx = {
      sampleRate: 1000,
      destination: {},
      createMediaStreamSource: () => ({ connect: () => undefined, disconnect: () => undefined }),
      createAnalyser: () => ({ fftSize: 0, smoothingTimeConstant: 0 }),
      createGain: () => ({ gain: { value: 1 }, connect: () => undefined, disconnect: () => undefined }),
    } as unknown as AudioContext;

    const feed = (seconds: number) => FakeNode.last.port.onmessage?.({ data: { data: block(seconds), final: false } });

    it("cuts chunks at the configured chunkSeconds", () => {
      vi.stubGlobal("AudioWorkletNode", FakeNode);
      const chunks: AudioChunk[] = [];
      new SourceCapture(ctx, {} as MediaStream, "mic", (c) => chunks.push(c), LIVE_CHUNK_SECONDS);
      feed(11);
      expect(chunks).toHaveLength(0);
      feed(1);
      expect(chunks.map((c) => [c.seq, c.seconds])).toEqual([[0, 12]]);
    });

    it("keeps 45 s when no length is given", () => {
      vi.stubGlobal("AudioWorkletNode", FakeNode);
      const chunks: AudioChunk[] = [];
      new SourceCapture(ctx, {} as MediaStream, "system", (c) => chunks.push(c));
      feed(12);
      expect(chunks).toHaveLength(0);
    });
  });
});
