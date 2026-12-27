import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import type { Segment } from "../types";

const PAGE = 1000; // lo máximo que da la API de una vez
/** Frases que se vuelven a pedir por si dos trozos se guardaron a la vez y uno terminó después. */
const OVERLAP = 50;

/** Une las líneas nuevas a las que ya había, sin repetir ninguna y por orden de tiempo. */
export function mergeSegments(known: Segment[], fresh: Segment[]): Segment[] {
  const byId = new Map(known.map((s) => [s.id, s]));
  const news = fresh.filter((s) => byId.get(s.id)?.text !== s.text);
  if (!news.length) return known; // el mismo array: la página no se vuelve a pintar
  for (const s of news) byId.set(s.id, s);
  return [...byId.values()].sort((a, b) => a.start - b.start || a.id - b.id);
}

/** La transcripción de una reunión. Mientras está en directo solo descarga lo nuevo; al terminar, la lee entera. */
export function useTranscript(id: number, { enabled, live }: { enabled: boolean; live: boolean }) {
  const qc = useQueryClient();
  const queryKey = ["segments", id];
  return useQuery({
    queryKey,
    enabled,
    refetchInterval: live ? 4000 : false,
    queryFn: async () => {
      let all = qc.getQueryData<Segment[]>(queryKey);
      if (!live || !all?.length) return api.segments(id);
      const ids = all.map((s) => s.id).sort((a, b) => a - b);
      let after = ids[ids.length - 1 - OVERLAP] ?? 0;
      for (;;) {
        const fresh = await api.segmentsAfter(id, after);
        all = mergeSegments(all, fresh);
        if (fresh.length < PAGE) return all;
        after = fresh[fresh.length - 1].id;
      }
    },
  });
}
