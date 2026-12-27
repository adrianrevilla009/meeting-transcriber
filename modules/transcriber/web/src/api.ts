import type { Item, Meeting, MeetingItem, Progress, SearchHit, Segment, Speaker, SystemInfo } from "./types";

const BASE = "/api";
const TOKEN_KEY = "mt_token";

export const auth = {
  get(): string {
    try {
      return localStorage.getItem(TOKEN_KEY) ?? "";
    } catch {
      return "";
    }
  },
  set(token: string) {
    try {
      localStorage.setItem(TOKEN_KEY, token);
    } catch {
      /* almacenamiento no disponible: el token vive solo en esta sesión */
    }
  },
  clear() {
    try {
      localStorage.removeItem(TOKEN_KEY);
    } catch {
      /* nada que limpiar */
    }
  },
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}, token = auth.get()): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");

  let res: Response;
  try {
    res = await fetch(BASE + path, { ...init, headers });
  } catch {
    throw new ApiError(0, "No se puede conectar con la API. ¿Está arrancada (make start)?");
  }
  if (res.status === 401) {
    window.dispatchEvent(new Event("mt:unauthorized"));
    throw new ApiError(401, "Token inválido");
  }
  if (!res.ok) {
    let msg = res.statusText || `Error ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") msg = body.detail;
    } catch {
      /* cuerpo no JSON */
    }
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

const patch = <T>(path: string, body: unknown) => request<T>(path, { method: "PATCH", body: JSON.stringify(body) });

export const api = {
  check: (token: string) => request<MeetingItem[]>("/meetings", {}, token),
  system: () => request<SystemInfo>("/system"),

  meetings: () => request<MeetingItem[]>("/meetings"),
  meeting: (id: number) => request<Meeting>(`/meetings/${id}`),
  progress: (id: number) => request<Progress>(`/meetings/${id}/progress`),
  createMeeting: (title: string, project: string) => post<Meeting>("/meetings", { title, project }),
  uploadChunk: (id: number, form: FormData) =>
    request<unknown>(`/meetings/${id}/chunks`, { method: "POST", body: form, signal: AbortSignal.timeout(60_000) }),
  changeMeeting: (id: number, change: { title?: string; project?: string }) =>
    patch<Meeting>(`/meetings/${id}`, change),
  items: (id: number) => request<Item[]>(`/meetings/${id}/items`),
  markItem: (id: number, item: number, done: boolean) => patch<void>(`/meetings/${id}/items/${item}`, { done }),
  speakers: (id: number) => request<Speaker[]>(`/meetings/${id}/speakers`),
  nameSpeaker: (id: number, number: number, name: string) =>
    request<void>(`/meetings/${id}/speakers/${number}`, { method: "PUT", body: JSON.stringify({ name }) }),
  /** `null` recupera lo que escribió Whisper. */
  correct: (id: number, segment: number, text: string | null) =>
    patch<Segment>(`/meetings/${id}/segments/${segment}`, { text }),
  finish: (id: number) => post<Meeting>(`/meetings/${id}/finish`),
  reanalyze: (id: number) => post<Meeting>(`/meetings/${id}/analyze`),
  retry: (id: number) => post<Meeting>(`/meetings/${id}/retry`),
  deleteMeeting: (id: number) => request<void>(`/meetings/${id}`, { method: "DELETE" }),

  segments: (id: number) => request<Segment[]>(`/meetings/${id}/transcript?format=json`),
  segmentsAfter: (id: number, after: number) =>
    request<Segment[]>(`/meetings/${id}/segments?after_id=${after}&limit=1000`),
  markdown: (id: number) => request<string>(`/meetings/${id}/transcript?format=md`),
  search: (
    q: string,
    where: { project?: string; since?: string; until?: string } = {},
    limit = 100,
    meaning = false,
  ) => {
    const query = new URLSearchParams({ q, limit: String(limit) });
    for (const [key, value] of Object.entries(where)) if (value) query.set(key, value);
    return request<SearchHit[]>(`/search${meaning ? "/meaning" : ""}?${query}`);
  },
};
