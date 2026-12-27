/** Una letra sin tilde ni mayúscula. Siempre devuelve un solo carácter, para que las posiciones no se muevan. */
const plain = (c: string) => c.normalize("NFD")[0].toLowerCase()[0];

/** «Reunión» y «reunion» son lo mismo. El resultado mide igual que el texto original. */
export function fold(text: string): string {
  return Array.from({ length: text.length }, (_, i) => plain(text[i])).join("");
}

/** Trozos del texto que coinciden con lo buscado: la frase tal cual o, si no está, el principio de cada palabra. */
export function matches(text: string, query: string): [number, number][] {
  const folded = fold(text.normalize("NFC"));
  const needle = fold(query.trim().normalize("NFC"));
  if (!needle) return [];
  const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const all = (pattern: string) =>
    [...folded.matchAll(new RegExp(pattern, "gu"))].map((m): [number, number] => [m.index, m.index + m[0].length]);
  const exact = all(escape(needle));
  if (exact.length) return exact;
  // El servidor encuentra otras formas («informes» por «informe»): se marca la palabra que empieza igual.
  const stems = needle.split(/\s+/).filter((w) => w.length > 2);
  if (!stems.length) return [];
  return all(`(?<!\\p{L})(?:${stems.map((w) => escape(w.slice(0, Math.max(3, w.length - 2)))).join("|")})\\p{L}*`);
}
