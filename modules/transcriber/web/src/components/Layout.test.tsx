import { describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Layout } from "./Layout";
import { mockApi, renderApp } from "../test/utils";

const SYSTEM = {
  analyzer: "ollama",
  ollama_model: "qwen2.5:7b",
  ollama_reachable: true,
  ollama_model_installed: true,
  transcriber: "faster-whisper",
  whisper_model: "small",
  queue: 0,
};

describe("Layout", () => {
  it("shows that everything is ready", async () => {
    mockApi({ "GET /system": SYSTEM });
    renderApp(<Layout onLogout={vi.fn()} />);
    expect(await screen.findByText("en línea")).toBeInTheDocument();
    expect(screen.getByText("small")).toBeInTheDocument();
    expect(document.querySelectorAll(".dot-ok")).toHaveLength(2);
  });

  it("warns when the LLM is missing and shows the queue", async () => {
    mockApi({ "GET /system": { ...SYSTEM, ollama_model_installed: false, queue: 7 } });
    renderApp(<Layout onLogout={vi.fn()} />);
    expect(await screen.findByText("7 fragmentos")).toBeInTheDocument();
    expect(document.querySelector(".dot-warn")).toBeInTheDocument();
  });

  it("says when the API is down", async () => {
    mockApi({ "GET /system": new Response("{}", { status: 503 }) });
    renderApp(<Layout onLogout={vi.fn()} />);
    expect(await screen.findByText("sin conexión")).toBeInTheDocument();
  });

  it("changes the theme and remembers it", async () => {
    mockApi({ "GET /system": SYSTEM });
    renderApp(<Layout onLogout={vi.fn()} />);
    const root = document.documentElement;
    expect(root.dataset.theme).toBeUndefined(); // al principio, el del sistema
    await userEvent.click(screen.getByRole("button", { name: "Tema automático" }));
    expect(root.dataset.theme).toBe("light");
    await userEvent.click(screen.getByRole("button", { name: "Tema claro" }));
    expect(root.dataset.theme).toBe("dark");
    expect(localStorage.getItem("mt_theme")).toBe("dark");
    await userEvent.click(screen.getByRole("button", { name: "Tema oscuro" }));
    expect(root.dataset.theme).toBeUndefined();
    expect(localStorage.getItem("mt_theme")).toBeNull();
  });

  it("logs out", async () => {
    mockApi({ "GET /system": SYSTEM });
    const onLogout = vi.fn();
    renderApp(<Layout onLogout={onLogout} />);
    await userEvent.click(screen.getByRole("button", { name: "Salir" }));
    expect(onLogout).toHaveBeenCalled();
  });
});
