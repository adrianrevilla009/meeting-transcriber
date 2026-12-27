"""Búsqueda de valores conocidos en un texto ya plegado (`fold`): exacta o con 1 edición de diferencia si son largos.

La comparten el barrido (que sustituye) y el leak guard (que bloquea): así todo lo que el segundo consideraría una
fuga lo tapa antes el primero, y una palabra parecida ("responder" si se vio "Responde") no bloquea la petición.
"""

from collections import defaultdict

FUZZY_MIN_LEN = 6  # tolerancia de 1 edición solo para valores de al menos esta longitud


def _is_word(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


class TextIndex:
    """Índice de un texto plegado: solo se comparan ventanas que empiezan y acaban en límite de palabra."""

    def __init__(self, text: str):
        self._text = text
        n = len(text)
        self._starts = [i for i in range(n) if i == 0 or not _is_word(text[i - 1])]
        self._ends = {i for i in range(1, n + 1) if i == n or not _is_word(text[i])}
        self._windows: dict[int, dict[str, list[int]]] = {}

    def _of_length(self, length: int) -> dict[str, list[int]]:
        """Ventanas distintas de esa longitud y dónde empiezan (se calculan una vez por longitud)."""
        cached = self._windows.get(length)
        if cached is None:
            found: defaultdict[str, list[int]] = defaultdict(list)
            for start in self._starts:
                if start + length in self._ends:
                    found[self._text[start : start + length]].append(start)
            cached = self._windows[length] = dict(found)
        return cached

    def find(self, needle: str) -> list[tuple[int, int]]:
        """Posiciones (inicio, fin) donde aparece `needle`: primero las exactas y después las aproximadas."""
        n = len(needle)
        if not n:
            return []
        spans = [(start, start + n) for start in self._of_length(n).get(needle, ())]
        if n < FUZZY_MIN_LEN:
            return spans
        for length in (n, n + 1, n - 1):
            for window, starts in self._of_length(length).items():
                if window != needle and _similar_start(window, needle) and within_one_edit(window, needle):
                    spans.extend((start, start + length) for start in starts)
        return spans


def contains_value(haystack: str, needle: str) -> bool:
    """¿Aparece `needle` en `haystack` como palabra(s) completa(s)? Con tolerancia de 1 edición si es largo."""
    return bool(TextIndex(haystack).find(needle))


def _similar_start(window: str, needle: str) -> bool:
    """Filtro barato: las primeras letras de la ventana deben parecerse al inicio del valor."""
    head = window[:3]
    return needle[0] in head or needle[1] in head


def within_one_edit(a: str, b: str) -> bool:
    """Distancia de edición (inserción, borrado o sustitución) <= 1."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    i = 0
    while i < min(la, lb) and a[i] == b[i]:
        i += 1
    if la == lb:
        return a[i + 1 :] == b[i + 1 :]
    if la < lb:
        a, b = b, a
    return a[i + 1 :] == b[i:]
