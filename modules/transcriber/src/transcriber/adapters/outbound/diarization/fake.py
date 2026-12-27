from pathlib import Path

from transcriber.domain.speakers import Voice


class FakeDiarizer:
    """Para tests: en el «audio» de texto, la voz de cada línea (5 s) es el número tras `@`: «@2 Hola a todos»."""

    def voices(self, path: Path) -> list[Voice]:
        try:
            lines = [ln.lstrip("?").strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        except (UnicodeDecodeError, OSError):
            return []
        turns: dict[int, list[tuple[float, float]]] = {}
        for i, line in enumerate(lines):
            if line.startswith("@"):
                turns.setdefault(int(line[1]), []).append((i * 5.0, i * 5.0 + 5.0))
        return [Voice(tuple(t), tuple(1.0 if k == n else 0.0 for k in range(10))) for n, t in turns.items()]
