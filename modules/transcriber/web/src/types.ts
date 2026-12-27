/** Los tipos de las respuestas salen del contrato OpenAPI (`make contracts`): si la API cambia, no compila. */
import type { components as Assistant } from "./contracts/assistant";
import type { components as Transcriber } from "./contracts/transcriber";

type Schemas = Transcriber["schemas"];

export type Meeting = Schemas["MeetingOut"];
/** Lo que trae la lista de reuniones: sin el resumen. */
export type MeetingItem = Schemas["MeetingItem"];
export type MeetingStatus = Schemas["MeetingStatus"];
export type AnalysisStatus = Schemas["AnalysisStatus"];
export type Progress = Schemas["MeetingProgress"];
export type Segment = Schemas["SegmentOut"];
export type Speaker = Schemas["SpeakerOut"];
export type Item = Schemas["ItemOut"];
export type SearchHit = Schemas["SearchHitOut"];
export type SystemInfo = Schemas["SystemInfo"];

// ---------- Asistente en vivo (módulo 3) ----------
export type AssistantStatus = Assistant["schemas"]["StatusOut"];

/** Eventos del flujo SSE: OpenAPI no los describe, así que este tipo se mantiene a mano. */
export type AssistantEvent =
  | {
      id: number;
      type: "question";
      question_id: string;
      text: string;
      ts: number;
      origin: "detected" | "manual";
      score: number;
    }
  | { id: number; type: "answer_start"; question_id: string }
  | { id: number; type: "answer_chunk"; question_id: string; content: string }
  | { id: number; type: "answer_done"; question_id: string; content: string }
  | { id: number; type: "error"; question_id?: string; error: string }
  | { id: number; type: "status"; state: "following" | "stopped" };
