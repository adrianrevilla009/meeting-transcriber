from collections.abc import Sequence
from pathlib import Path

from transcriber.application.runtime import Runtime
from transcriber.config import get_settings
from transcriber.domain.models import Item, ItemKind, Meeting, Question, Segment
from transcriber.domain.speakers import Speaker, label

SECTIONS = {ItemKind.task: "Tareas", ItemKind.decision: "Decisiones", ItemKind.date: "Fechas"}


def fmt_ts(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _item(item: Item) -> str:
    box = f"[{'x' if item.done else ' '}] " if item.kind == ItemKind.task else ""
    extra = ", ".join(x for x in (item.owner, item.due) if x)
    return f"- {box}{item.text}{f' ({extra})' if extra else ''} — «{item.quote}» `[{fmt_ts(item.start)}]`"


def render_markdown(
    meeting: Meeting,
    segments: Sequence[Segment],
    questions: Sequence[Question] = (),
    items: Sequence[Item] = (),
    speakers: Sequence[Speaker] = (),
) -> str:
    lines = [
        f"# {meeting.title or 'Reunión ' + str(meeting.id)}",
        "",
        f"- Proyecto: {meeting.project or '-'}",
        f"- Fecha: {meeting.created_at:%Y-%m-%d %H:%M}",
        f"- Segmentos marcados `[?]` (baja confianza): {sum(1 for s in segments if s.low_confidence)}",
        "",
    ]
    if meeting.summary:
        lines += ["## Resumen", "", meeting.summary, ""]
    for kind, title in SECTIONS.items():
        if found := [_item(i) for i in items if i.kind == kind]:
            lines += [f"## {title}", "", *found, ""]
    if questions:
        lines += ["## Preguntas al asistente", ""]
        for q in questions:
            lines += [f"- `[{fmt_ts(q.ts)}]` **{q.text}**", f"  {q.answer or '(sin respuesta)'}", ""]
    lines += ["## Transcripción", ""]
    for seg in segments:
        who = label(seg, speakers)
        who = f"**{who}:** " if who else ""
        flag = " `[?]`" if seg.low_confidence else ""
        lines.append(f"`[{fmt_ts(seg.start)}]` {who}{seg.text}{flag}")
        lines.append("")
    return "\n".join(lines)


def markdown(rt: Runtime, meeting: Meeting) -> str:
    m = rt.meetings
    return render_markdown(
        meeting, m.transcript(meeting.id), m.questions(meeting.id), m.items(meeting.id), m.speakers(meeting.id)
    )


def export(rt: Runtime, meeting: Meeting) -> Path:
    folder = get_settings().export_dir
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"meeting_{meeting.id}.md"
    path.write_text(markdown(rt, meeting), encoding="utf-8")
    return path
