import { describe, expect, it } from "vitest";
import { fold, matches } from "./text";

const found = (text: string, q: string) => matches(text, q).map(([a, b]) => text.slice(a, b));

describe("fold", () => {
  it("removes accents and case without changing the length", () => {
    expect(fold("Reunión ÑANDÚ")).toBe("reunion nandu");
    expect(fold("İstanbul 👍")).toHaveLength("İstanbul 👍".length);
  });
});

describe("matches", () => {
  it("finds the phrase whatever its accents", () => {
    expect(found("La Reunión y otra reunión", "reunion")).toEqual(["Reunión", "reunión"]);
    expect(found("Pago (100%)", "(100%)")).toEqual(["(100%)"]);
  });

  it("falls back to the words that start alike, as the server also finds other forms", () => {
    expect(found("Entregaremos los informes", "informe entregar")).toEqual(["Entregaremos", "informes"]);
    expect(found("nada que ver", "informe")).toEqual([]);
    expect(found("nada", "a b")).toEqual([]);
    expect(found("nada", " ")).toEqual([]);
  });
});
