import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { api } from "../api";
import type { Segment } from "../types";
import { mergeSegments, useTranscript } from "./useTranscript";

const seg = (id: number, start = id, text = `frase ${id}`): Segment => ({
  id,
  source: "mic",
  start,
  end: start + 1,
  text,
  avg_logprob: -0.2,
  low_confidence: false,
  original_text: null,
  speaker: null,
});

describe("mergeSegments", () => {
  it("adds the new lines in order of time and replaces the changed ones", () => {
    const known = [seg(1, 0), seg(2, 10)];
    expect(mergeSegments(known, [seg(3, 5), seg(2, 10, "corregida")]).map((s) => [s.id, s.text])).toEqual([
      [1, "frase 1"],
      [3, "frase 3"],
      [2, "corregida"],
    ]);
  });

  it("gives back the same list when nothing changed, so the page is not painted again", () => {
    const known = [seg(1), seg(2)];
    expect(mergeSegments(known, [seg(2)])).toBe(known);
    expect(mergeSegments(known, [])).toBe(known);
  });
});

describe("useTranscript", () => {
  function setup(first: Segment[]) {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const whole = vi.spyOn(api, "segments").mockResolvedValue(first);
    const after = vi.spyOn(api, "segmentsAfter").mockResolvedValue([]);
    const hook = renderHook(({ live }) => useTranscript(7, { enabled: true, live }), {
      wrapper,
      initialProps: { live: true },
    });
    return { ...hook, whole, after };
  }

  it("downloads everything once and then only what is new", async () => {
    const { result, whole, after } = setup(Array.from({ length: 80 }, (_, i) => seg(i + 1)));
    await waitFor(() => expect(result.current.data).toHaveLength(80));
    after.mockResolvedValueOnce([seg(80), seg(81)]);
    await act(async () => void (await result.current.refetch()));
    expect(after).toHaveBeenCalledWith(7, 30); // con solape: dos trozos pueden guardarse a la vez
    await waitFor(() => expect(result.current.data).toHaveLength(81));
    expect(whole).toHaveBeenCalledTimes(1);
  });

  it("keeps asking while pages come full", async () => {
    const { result, after } = setup([seg(1)]);
    await waitFor(() => expect(result.current.data).toHaveLength(1));
    after.mockResolvedValueOnce(Array.from({ length: 1000 }, (_, i) => seg(i + 2))).mockResolvedValueOnce([seg(1002)]);
    await act(async () => void (await result.current.refetch()));
    expect(after.mock.calls).toEqual([
      [7, 0],
      [7, 1001],
    ]);
    await waitFor(() => expect(result.current.data).toHaveLength(1002));
  });

  it("reads it whole again once the meeting is over", async () => {
    const { result, rerender, whole, after } = setup([seg(1)]);
    await waitFor(() => expect(result.current.data).toHaveLength(1));
    rerender({ live: false });
    await act(async () => void (await result.current.refetch()));
    expect(whole).toHaveBeenCalledTimes(2);
    expect(after).not.toHaveBeenCalled();
  });
});
