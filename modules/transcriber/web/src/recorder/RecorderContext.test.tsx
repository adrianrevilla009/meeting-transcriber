import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/Toasts";
import { meeting, mockApi } from "../test/utils";
import { RecorderProvider, useRecorder } from "./RecorderContext";
import { MemoryStore } from "./store";

const RATE = 1000;

class FakeWorklet {
  static nodes: FakeWorklet[] = [];
  port = {
    onmessage: null as ((e: { data: { data: Float32Array; final: boolean } }) => void) | null,
    postMessage: () => this.port.onmessage?.({ data: { data: new Float32Array(0), final: true } }),
  };
  constructor() {
    FakeWorklet.nodes.push(this);
  }
  connect = () => ({ connect: () => undefined });
  disconnect = () => undefined;
  hear = (seconds: number) =>
    this.port.onmessage?.({ data: { data: new Float32Array(seconds * RATE).fill(0.1), final: false } });
}

class FakeAudioContext {
  sampleRate = RATE;
  destination = {};
  audioWorklet = { addModule: async () => undefined };
  resume = async () => undefined;
  close = async () => undefined;
  private node = { connect: () => undefined, disconnect: () => undefined };
  createMediaStreamSource = () => this.node;
  createAnalyser = () => ({ ...this.node, fftSize: 0, smoothingTimeConstant: 0 });
  createGain = () => ({ ...this.node, gain: { value: 1 } });
}

function Probe() {
  const rec = useRecorder();
  return (
    <div>
      <output>{rec.phase}</output>
      <span>{`enviados ${rec.stats.sent}`}</span>
      <span>{`pendientes ${rec.pending.length}`}</span>
      <button onClick={() => void rec.start({ title: "Demo", project: "", mic: true, system: false })}>grabar</button>
      <button onClick={() => void rec.stop()}>terminar</button>
    </div>
  );
}

const mount = (store: MemoryStore) =>
  render(
    <ToastProvider>
      <RecorderProvider store={store}>
        <Probe />
      </RecorderProvider>
    </ToastProvider>,
  );

const uploads = (calls: { method: string; path: string }[]) => calls.filter((c) => c.path.endsWith("/chunks")).length;

describe("recording", () => {
  let store: MemoryStore;

  beforeEach(() => {
    store = new MemoryStore();
    FakeWorklet.nodes = [];
    vi.stubGlobal("AudioContext", FakeAudioContext);
    vi.stubGlobal("AudioWorkletNode", FakeWorklet);
    URL.createObjectURL = () => "blob:x";
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: async () => ({ getTracks: () => [] }) },
    });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  const routes = {
    "POST /meetings": meeting({ id: 3, title: "Demo", status: "recording" }),
    "POST /meetings/3/chunks": {},
    "POST /meetings/3/finish": meeting({ id: 3, status: "finished" }),
  };

  it("sends every piece, also the last short one, and closes the meeting", async () => {
    const calls = mockApi(routes);
    mount(store);
    await userEvent.click(screen.getByText("grabar"));
    await screen.findByText("recording");
    act(() => FakeWorklet.nodes[0].hear(45));
    await screen.findByText("enviados 1");
    act(() => FakeWorklet.nodes[0].hear(10));
    await userEvent.click(screen.getByText("terminar"));
    await screen.findByText("idle");
    expect(uploads(calls)).toBe(2);
    expect(calls.at(-1)).toMatchObject({ method: "POST", path: "/meetings/3/finish" });
    expect(await store.recordings()).toEqual([]);
  });

  it("goes on in the background when the server is down at the end", async () => {
    let up = false;
    const down = () => (up ? {} : new Response(null, { status: 503 }));
    const calls = mockApi({ ...routes, "POST /meetings/3/chunks": down });
    mount(store);
    await userEvent.click(screen.getByText("grabar"));
    await screen.findByText("recording");
    vi.useFakeTimers({ shouldAdvanceTime: true });
    act(() => FakeWorklet.nodes[0].hear(10));
    act(() => screen.getByText("terminar").click());
    await act(() => vi.advanceTimersByTimeAsync(16_000));
    expect(screen.getByText("idle")).toBeInTheDocument(); // no se queda esperando
    expect(screen.getByText("pendientes 1")).toBeInTheDocument();
    expect(await store.chunks(3)).toHaveLength(1); // y el audio está a salvo

    up = true;
    act(() => void window.dispatchEvent(new Event("online")));
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(screen.getByText("pendientes 0")).toBeInTheDocument();
    expect(calls.at(-1)?.path).toBe("/meetings/3/finish");
  });

  it("keeps a copy of the unfinished piece every few seconds", async () => {
    mockApi(routes);
    mount(store);
    await userEvent.click(screen.getByText("grabar"));
    await screen.findByText("recording");
    act(() => FakeWorklet.nodes[0].hear(10));
    await waitFor(async () => expect((await store.chunks(3)).map((c) => c.seconds)).toEqual([10]), { timeout: 7000 });
  }, 10_000);

  it("recovers on opening what a closed tab left behind", async () => {
    await store.putRecording({ meetingId: 3, title: "Demo" });
    await store.putChunk({ meetingId: 3, seq: 0, source: "mic", offset: 0, seconds: 5, blob: new Blob(["x"]) });
    const calls = mockApi(routes);
    mount(store);
    expect(await screen.findByText("Grabación recuperada: Demo")).toBeInTheDocument();
    expect(calls.map((c) => c.path)).toEqual(["/meetings/3/chunks", "/meetings/3/finish"]);
    await screen.findByText("pendientes 0");
  });
});
