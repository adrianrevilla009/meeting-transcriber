import { describe, expect, it } from "vitest";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Meeting } from "../../pages/Meeting";
import { meeting, mockApi, progress, renderApp, segment } from "../../test/utils";
import type { Item } from "../../types";

const item = (p: Partial<Item>): Item => ({
  id: 1,
  kind: "task",
  text: "Llamar a Marta",
  owner: "Yo",
  due: "mañana",
  done: false,
  quote: "llamo a Marta mañana",
  segment_id: 2,
  start: 65,
  ...p,
});

function setup(extra: Record<string, unknown> = {}) {
  const calls = mockApi({
    "GET /meetings/1": meeting({ summary: "Resumen." }),
    "GET /meetings/1/progress": progress(),
    "GET /meetings/1/transcript": [segment({ id: 1, text: "Hola" }), segment({ id: 2, text: "llamo a Marta mañana" })],
    "GET /meetings/1/items": [
      item({}),
      item({ id: 2, kind: "decision", text: "Usar Postgres", owner: null, due: null }),
    ],
    ...extra,
  });
  renderApp(<Meeting />, { route: "/meetings/1", path: "/meetings/:id" });
  return calls;
}
const sent = (calls: { method: string; path: string; init: RequestInit }[]) =>
  calls.filter((c) => c.method === "PATCH").map((c) => [c.path, JSON.parse(c.init.body as string)]);

describe("tasks and decisions", () => {
  it("shows each one with its quote, which leads to the transcript", async () => {
    setup();
    expect(await screen.findByRole("heading", { name: "Tareas" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Decisiones" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Fechas" })).not.toBeInTheDocument();
    expect(screen.getByText("Yo · mañana")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: /01:05/ })[0]);
    expect(screen.getByRole("tab", { name: /Transcripción/ })).toHaveAttribute("aria-selected", "true");
    expect(document.querySelector('[data-seg="2"]')).toHaveClass("flash");
  });

  it("marks a task as done", async () => {
    const calls = setup({ "PATCH /meetings/1/items/1": undefined });
    await userEvent.click(await screen.findByRole("checkbox", { name: "Llamar a Marta" }));
    expect(screen.getByRole("checkbox")).toBeChecked();
    expect(sent(calls)).toEqual([["/meetings/1/items/1", { done: true }]]);
  });

  it("unmarks it again if it could not be saved", async () => {
    setup({ "PATCH /meetings/1/items/1": new Response(JSON.stringify({ detail: "BD caída" }), { status: 500 }) });
    await userEvent.click(await screen.findByRole("checkbox"));
    expect(await screen.findByText("BD caída")).toBeInTheDocument();
    expect(screen.getByRole("checkbox")).not.toBeChecked();
  });
});

describe("correcting a line", () => {
  const open = async () => {
    await userEvent.click(await screen.findByRole("tab", { name: /Transcripción/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Corregir: Hola" }));
    return screen.getByRole("textbox", { name: "Corregir la frase" });
  };

  it("saves the correction and lets you go back to the original", async () => {
    const fixed = segment({ id: 1, text: "Hola a todos", original_text: "Hola" });
    const calls = setup({
      "PATCH /meetings/1/segments/1": ({ init }: { init: RequestInit }) =>
        JSON.parse(init.body as string).text ? fixed : segment({ id: 1, text: "Hola" }),
    });
    await userEvent.type(await open(), " a todos{Enter}");
    expect(await screen.findByText("(corregida)")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Corregir: Hola a todos" }));
    expect(screen.getByText("Whisper escribió: «Hola»")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Volver al original" }));
    expect(await screen.findByText("Hola")).toBeInTheDocument();
    expect(sent(calls)).toEqual([
      ["/meetings/1/segments/1", { text: "Hola a todos" }],
      ["/meetings/1/segments/1", { text: null }],
    ]);
  });

  it("changes nothing when cancelled or left as it was", async () => {
    const calls = setup();
    await userEvent.type(await open(), " y adiós{Escape}");
    expect(screen.getByText("Hola")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Corregir: Hola" }));
    await userEvent.click(screen.getByRole("button", { name: "Guardar" }));
    expect(sent(calls)).toEqual([]);
  });

  it("keeps the text you wrote if it could not be saved", async () => {
    setup({ "PATCH /meetings/1/segments/1": new Response(JSON.stringify({ detail: "BD caída" }), { status: 500 }) });
    await userEvent.type(await open(), "!{Enter}");
    expect(await screen.findByText("BD caída")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Corregir la frase" })).toHaveValue("Hola!");
  });
});

it("renames the meeting and moves it to another project", async () => {
  const calls = setup({
    "PATCH /meetings/1": ({ init }: { init: RequestInit }) => meeting(JSON.parse(init.body as string)),
  });
  await userEvent.click(await screen.findByRole("button", { name: /Cambiar título/ }));
  const form = screen.getByLabelText("Título").closest("form")!;
  await userEvent.clear(screen.getByLabelText("Título"));
  await userEvent.type(screen.getByLabelText("Título"), "Revisión");
  await userEvent.click(within(form).getByRole("button", { name: "Guardar" }));
  expect(await screen.findByRole("heading", { name: /Revisión/ })).toBeInTheDocument();
  expect(sent(calls)).toEqual([["/meetings/1", { title: "Revisión", project: "pagos" }]]);
});

describe("who speaks", () => {
  const voices = {
    "GET /meetings/1/transcript": [
      segment({ id: 1, text: "Hola", speaker: 1 }),
      segment({ id: 2, text: "Buenas", speaker: 2 }),
      segment({ id: 3, text: "Soy yo", source: "mic" }),
    ],
    "GET /meetings/1/speakers": [
      { number: 1, name: "Ana" },
      { number: 2, name: "" },
    ],
  };
  const names = () => Array.from(document.querySelectorAll(".bubble-who")).map((n) => n.textContent);

  it("tells the voices apart and lets you name them", async () => {
    const calls = setup({ ...voices, "PUT /meetings/1/speakers/2": undefined });
    await userEvent.click(await screen.findByRole("tab", { name: /Transcripción/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Poner nombre a Persona 2" }));
    expect(names()).toEqual(["Ana", "Persona 2", "Yo"]);
    await userEvent.type(screen.getByRole("textbox", { name: "Nombre de Persona 2" }), " Marta {Enter}");
    expect(await screen.findByRole("button", { name: "Poner nombre a Marta" })).toBeInTheDocument();
    expect(names()).toEqual(["Ana", "Marta", "Yo"]);
    const put = calls.find((c) => c.method === "PUT")!;
    expect(JSON.parse(put.init.body as string)).toEqual({ name: "Marta" });
  });

  it("says so when the name could not be saved", async () => {
    setup({
      ...voices,
      "PUT /meetings/1/speakers/2": new Response(JSON.stringify({ detail: "BD caída" }), { status: 500 }),
    });
    await userEvent.click(await screen.findByRole("tab", { name: /Transcripción/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Poner nombre a Persona 2" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Nombre de Persona 2" }), "Marta{Enter}");
    expect(await screen.findByText("BD caída")).toBeInTheDocument();
    expect(names()).toContain("Persona 2");
  });
});
