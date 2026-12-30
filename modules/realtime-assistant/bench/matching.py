"""Encontrar la respuesta preparada que mejor responde a lo que se acaba de oír, sin LLM y sin red.

`Words` compara trozos de palabras («orgulloso» y «orgullosa» casi coinciden) y da más peso a los menos frecuentes.
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence

_WORDS = (
    "a al algo algun alguna alguno ante antes como con cual cuales cuando cuanto de del dime donde el ella en entonces "
    "era eres es esta estas este esto ha haces has hay he la las le lo los me mi mucho muy nos o para pero poco por "
    "pues que quien se si sobre son soy su sus te ti tiene tienes tu tus un una uno vale y ya yo bueno cuentame "
    "cuentanos hablame puedes podrias dirias"
)
_COMMON = frozenset(_WORDS.split())
_GRAM = 4

type Vector = dict[str, float]


def grams(text: str) -> Counter[str]:
    plain = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    words = [f" {w} " for w in re.findall(r"\w+", plain) if w not in _COMMON]
    return Counter(w[i : i + _GRAM] for w in words for i in range(max(1, len(w) - _GRAM + 1)))


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    size = math.hypot(*a) * math.hypot(*b)
    return sum(x * y for x, y in zip(a, b, strict=True)) / size if size else 0.0


class Words:
    def __init__(self, questions: Sequence[str]):
        counts = [grams(q) for q in questions]
        seen = Counter(g for c in counts for g in c)
        self._rarity = {g: math.log(1 + len(counts) / n) for g, n in seen.items()}
        self._unseen = math.log(1 + len(counts))
        self._known = [self._vector(c) for c in counts]

    def scores(self, said: str) -> list[float]:
        """Parecido (0 a 1) de lo que se ha dicho con cada pregunta preparada."""
        vector = self._vector(grams(said))
        return [sum(weight * known.get(g, 0.0) for g, weight in vector.items()) for known in self._known]

    def _vector(self, counts: Counter[str]) -> Vector:
        weights = {g: n * self._rarity.get(g, self._unseen) for g, n in counts.items()}
        size = math.hypot(*weights.values()) or 1.0
        return {g: w / size for g, w in weights.items()}
