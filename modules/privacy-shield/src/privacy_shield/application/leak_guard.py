"""Segunda barrera: comprueba lo que va a SALIR, de forma independiente del detector principal."""

from collections.abc import Sequence

from privacy_shield.application.matching import TextIndex
from privacy_shield.application.ports import DetectorPort, VaultPort
from privacy_shield.application.pseudonymizer import TOKEN_RE
from privacy_shield.application.textnorm import fold
from privacy_shield.domain.entities import EntityType
from privacy_shield.domain.errors import LeakDetected
from privacy_shield.domain.session import SessionId

_MIN_VALUE_LEN = 3
_GAP = "\n\n\n"  # sustituye a un token: lo que queda a cada lado no puede juntarse y parecer un valor


class LeakGuard:
    def __init__(self, vault: VaultPort, regex_detector: DetectorPort):
        self._vault = vault
        self._regex = regex_detector

    def check(self, session: SessionId, payload_texts: Sequence[str]) -> None:
        """Lanza LeakDetected si algún valor real de la sesión (o un dato con formato sensible) sigue en el payload."""
        cleaned = [TOKEN_RE.sub(_GAP, t) for t in payload_texts if t]
        counts: dict[EntityType, int] = {}

        indexes = [TextIndex(fold(t)) for t in cleaned]
        for entity_type, value in self._vault.known_values(session):
            needle = " ".join(fold(value).split())
            if len(needle) < _MIN_VALUE_LEN:
                continue
            if any(index.find(needle) for index in indexes):
                counts[entity_type] = counts.get(entity_type, 0) + 1

        for text in cleaned:
            for e in self._regex.detect(text):
                counts[e.type] = counts.get(e.type, 0) + 1

        if counts:
            raise LeakDetected(counts)
