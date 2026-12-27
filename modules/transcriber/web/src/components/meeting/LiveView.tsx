import type { Phase } from "../../format";
import type { Segment } from "../../types";
import { AssistantPanel } from "../AssistantPanel";
import { Transcript } from "./Transcript";

/** Durante la reunión: lo que se va diciendo y, al lado, el asistente. */
export function LiveView({ meetingId, phase, segments }: { meetingId: number; phase: Phase; segments: Segment[] }) {
  return (
    <div className="split">
      <section className="card panel" aria-label="Transcripción en directo" tabIndex={0}>
        <Transcript meetingId={meetingId} segments={segments} phase={phase} follow />
      </section>
      <section className="card panel" aria-label="Asistente" tabIndex={0}>
        <AssistantPanel meetingId={meetingId} />
      </section>
    </div>
  );
}
