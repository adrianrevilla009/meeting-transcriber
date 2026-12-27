import AxeBuilder from "@axe-core/playwright";
import { expect, test, type APIRequestContext } from "@playwright/test";

/** Todas las páginas, en claro y oscuro, en escritorio y móvil: sin fallos de accesibilidad y sin desplazamiento lateral. */
test.skip(!process.env.MT_E2E_STUB, "Solo contra el stack E2E (transcriptor falso y LLM stub)");

const TOKEN = process.env.MT_API_TOKEN ?? "e2e-mt-token-0123456789abcdef";
const auth = { Authorization: `Bearer ${TOKEN}` };
const PROJECT = "__e2e_a11y__";
const LINES =
  "Hola a todos, hay que llamar a Marta mañana.\n¿Qué día es la entrega del presupuesto?\n[?] Creo que el jueves, en www.una-direccion-larguisima-que-no-cabe-en-un-telefono.example.com/ruta";

let done = 0;
let live = 0;

async function create(request: APIRequestContext, title: string): Promise<number> {
  const res = await request.post("/api/meetings", { headers: auth, data: { title, project: PROJECT } });
  const { id } = (await res.json()) as { id: number };
  for (const [seq, source] of ["system", "mic"].entries())
    await request.post(`/api/meetings/${id}/chunks`, {
      headers: auth,
      multipart: {
        file: {
          name: "chunk.txt",
          mimeType: "text/plain",
          buffer: Buffer.from(source === "mic" ? LINES : LINES.replace(/^/gm, "@1 ").replace("@1 ¿", "@2 ¿"), "utf8"),
        },
        seq: String(seq),
        offset_seconds: String(seq * 20),
        source,
      },
    });
  return id;
}

test.beforeAll(async ({ request }) => {
  live = await create(request, "Reunión en marcha con un título bastante largo para ver cómo se parte en el móvil");
  done = await create(request, "Reunión terminada");
  await request.post(`/api/meetings/${done}/finish`, { headers: auth });
  await expect
    .poll(async () => (await (await request.get(`/api/meetings/${done}`, { headers: auth })).json()).analysis_status, {
      timeout: 60_000,
    })
    .toBe("done");
});
test.afterAll(async ({ request }) => {
  for (const id of [done, live]) await request.delete(`/api/meetings/${id}`, { headers: auth });
});

const pages: [name: string, path: () => string, ready: string][] = [
  ["login", () => "/", ".login-card"],
  ["meetings", () => "/", ".meeting-card"],
  ["record", () => "/record", ".record-form"],
  ["summary", () => `/meetings/${done}`, ".items"],
  ["transcript", () => `/meetings/${done}?seg=1`, ".bubble-row"],
  ["live", () => `/meetings/${live}`, ".split .bubble-row"],
  ["search", () => `/search?q=presupuesto`, ".search-hit"],
  ["meaning", () => `/search?q=dinero&mode=meaning`, ".search-hit"],
];
const devices = { desktop: { width: 1280, height: 800 }, phone: { width: 390, height: 844 } };

for (const [device, viewport] of Object.entries(devices))
  for (const colorScheme of ["light", "dark"] as const)
    test.describe(`${device}, ${colorScheme}`, () => {
      test.use({ viewport, colorScheme, reducedMotion: "reduce" } as object);

      for (const [name, path, ready] of pages)
        test(`${name} is accessible and fits`, async ({ page }) => {
          await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
          if (name !== "login") await page.addInitScript((t) => localStorage.setItem("mt_token", t), TOKEN);
          await page.goto(path());
          await expect(page.locator(ready).first()).toBeVisible();
          if (process.env.MT_E2E_SHOTS)
            await page.screenshot({ path: `${process.env.MT_E2E_SHOTS}/${name}-${device}-${colorScheme}.png` });

          const { violations } = await new AxeBuilder({ page }).analyze();
          expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`)).toEqual([]);
          const overflow = await page.evaluate(
            () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
          );
          expect(overflow).toBe(0);
        });
    });
