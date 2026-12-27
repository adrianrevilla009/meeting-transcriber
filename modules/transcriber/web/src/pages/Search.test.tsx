import { describe, expect, it } from "vitest";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Search } from "./Search";
import { meeting, mockApi, renderApp } from "../test/utils";
import type { SearchHit } from "../types";

const hit = (p: Partial<SearchHit>): SearchHit => ({
  meeting_id: 1,
  meeting_title: "Kickoff",
  meeting_date: "2026-11-13T10:00:00Z",
  project: "pagos",
  segment_id: 10,
  source: "mic",
  start: 3,
  text: "Pagar con Bizum",
  ...p,
});

describe("Search page", () => {
  const routes = {
    "GET /meetings": [meeting({ id: 1, project: "pagos" }), meeting({ id: 2, project: "web" })],
    "GET /search": ({ url }: { url: URL }) =>
      url.searchParams.get("q") === "bizum"
        ? [
            hit({ meeting_id: 2, meeting_title: "Revisión", segment_id: 20, start: 65, text: "Ahora también Bizum" }),
            hit({}),
            hit({ meeting_id: 2, meeting_title: "Revisión", segment_id: 21, start: 90, text: "Bizum otra vez" }),
          ]
        : [],
  };
  const box = () => screen.getByRole("searchbox", { name: /todas las reuniones/ });

  it("asks for at least two letters without calling the API", async () => {
    const calls = mockApi(routes);
    renderApp(<Search />);
    await userEvent.type(box(), "b");
    expect(await screen.findByText("Escribe al menos 2 letras")).toBeInTheDocument();
    expect(calls.filter((c) => c.path.startsWith("/search"))).toHaveLength(0);
  });

  it("groups results by meeting, highlights and links to the sentence", async () => {
    mockApi(routes);
    renderApp(<Search />);
    await userEvent.type(box(), "bizum");
    expect(await screen.findByText("3 coincidencias en 2 reuniones")).toBeInTheDocument();
    const groups = document.querySelectorAll(".search-group");
    expect(within(groups[0] as HTMLElement).getByText("Revisión")).toBeInTheDocument();
    expect(groups[0].querySelectorAll(".search-hit")).toHaveLength(2);
    expect(document.querySelectorAll("mark")).toHaveLength(3);
    expect(within(groups[0] as HTMLElement).getByText("01:05")).toBeInTheDocument();
    await userEvent.click(screen.getByText("Pagar con", { exact: false }));
    expect(screen.getByTestId("location")).toHaveTextContent("/meetings/1?seg=10");
  });

  it("explains when nothing matches", async () => {
    mockApi(routes);
    renderApp(<Search />);
    await userEvent.type(box(), "kubernetes");
    expect(await screen.findByText("Sin coincidencias")).toBeInTheDocument();
    expect(screen.getByText(/ninguna reunión transcrita/)).toBeInTheDocument();
  });

  it("keeps the search in the address, so it can be shared", async () => {
    mockApi(routes);
    renderApp(<Search />);
    await userEvent.type(box(), "bizum");
    await screen.findByText("3 coincidencias en 2 reuniones");
    await userEvent.selectOptions(await screen.findByLabelText("Proyecto"), "web");
    expect(screen.getByTestId("location")).toHaveTextContent("/?q=bizum&project=web");
    await userEvent.selectOptions(screen.getByLabelText("Proyecto"), "Todos");
    expect(screen.getByTestId("location")).toHaveTextContent("/?q=bizum");
  });

  it("opens a shared search with its filters, counting whole days", async () => {
    const calls = mockApi(routes);
    renderApp(<Search />, { route: "/?q=bizum&project=pagos&from=2026-11-01&to=2026-11-30" });
    expect(await screen.findByText("3 coincidencias en 2 reuniones")).toBeInTheDocument();
    expect(box()).toHaveValue("bizum");
    const asked = new URL(calls.find((c) => c.path.startsWith("/search"))!.path, "http://x").searchParams;
    expect(asked.get("project")).toBe("pagos");
    expect(asked.get("since")).toBe(new Date(2026, 10, 1).toISOString());
    expect(asked.get("until")).toBe(new Date(2026, 11, 1).toISOString()); // el día final entero
  });

  it("shows API errors", async () => {
    mockApi({ ...routes, "GET /search": new Response(JSON.stringify({ detail: "BD caída" }), { status: 500 }) });
    renderApp(<Search />, { route: "/?q=bizum" });
    expect(await screen.findByRole("alert")).toHaveTextContent("BD caída");
  });
});
