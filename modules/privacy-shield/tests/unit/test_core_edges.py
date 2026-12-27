"""Bordes del filtro de privacidad que las pruebas de mutación dejaron al descubierto (`make mutation`).

Cada test falla si se cambia un límite, un orden o un `continue` por un `break` en el núcleo: justo el tipo de despiste
que dejaría salir un dato sin que ningún otro test lo notara.
"""

import itertools

import pytest

from privacy_shield.adapters.outbound.detectors.regex_es import RegexDetector
from privacy_shield.application.deanonymizer import MAX_TOKEN_LEN, Deanonymizer, StreamingDeanonymizer
from privacy_shield.application.leak_guard import LeakGuard
from privacy_shield.application.matching import TextIndex, contains_value, within_one_edit
from privacy_shield.application.ports import VaultPort
from privacy_shield.application.pseudonymizer import Pseudonymizer
from privacy_shield.domain.entities import DetectedEntity, EntityType
from privacy_shield.domain.errors import LeakDetected
from privacy_shield.domain.policy import Policy, Strategy
from privacy_shield.domain.session import SessionId

PERSONA = EntityType.PERSONA


def leaks(vault: VaultPort, session: SessionId, *texts: str) -> dict[EntityType, int]:
    try:
        LeakGuard(vault, RegexDetector()).check(session, texts)
    except LeakDetected as exc:
        return dict(exc.counts)
    return {}


# ------------------------------------------------------------------ búsqueda aproximada
@pytest.mark.parametrize(
    "seen",
    ["zoltrabek", "xoltrabek", "zltrabek", "oltrabek", "zoltrabec", "zoltrabekk", "zzoltrabek", "zolttrabek"],
)
def test_one_wrong_letter_is_found_wherever_it_is(seen: str) -> None:
    text = f"hoy {seen} no vino"
    assert TextIndex(text).find("zoltrabek") == [(4, 4 + len(seen))]


def test_two_wrong_letters_are_another_word() -> None:
    assert not contains_value("hoy soltrabec no vino", "zoltrabek")
    assert not within_one_edit("marta", "martita")
    assert not within_one_edit("ab", "abcd")


def test_the_tolerance_starts_at_six_letters() -> None:
    assert contains_value("vino matilda", "matild") and contains_value("vino matilde", "matilda")
    assert not contains_value("vino carta", "marta")


def test_underscore_is_part_of_the_word() -> None:
    assert not contains_value("rosa_maria", "rosa")


def test_the_value_can_be_the_whole_text_or_a_single_letter() -> None:
    assert TextIndex("rosa").find("rosa") == [(0, 4)]
    assert TextIndex("a b").find("a") == [(0, 1)]
    assert TextIndex("a b").find("") == []


# ------------------------------------------------------------------ leak guard
def test_guard_checks_every_value_and_counts_each_once(vault: VaultPort, session: SessionId) -> None:
    for name in ("Al", "Ana", "Rosa"):  # "Al" es demasiado corto: se salta, pero los demás se comprueban
        vault.get_or_create_token(session, PERSONA, name)
    assert leaks(vault, session, "vino Ana", "y luego Rosa con Ana") == {PERSONA: 2}
    assert leaks(vault, session, "Al final no vino nadie") == {}


def test_guard_counts_the_formats_it_recognises(vault: VaultPort, session: SessionId) -> None:
    assert leaks(vault, session, "ana@example.org", "eva@example.org y 612 345 678") == {
        EntityType.EMAIL: 2,
        EntityType.TELEFONO: 1,
    }


# ------------------------------------------------------------------ barrido
def test_sweep_goes_on_after_a_value_it_must_skip(vault: VaultPort, session: SessionId) -> None:
    vault.get_or_create_token(session, PERSONA, "Al")
    vault.get_or_create_token(session, EntityType.ORGANIZACION, "Acme")
    vault.get_or_create_token(session, PERSONA, "Ana")
    policy = Policy(strategies={**Policy().strategies, EntityType.ORGANIZACION: Strategy.ALLOW})
    swept = Pseudonymizer(vault, policy).sweep(session, "Al final Ana llamó a Acme")
    assert swept == "Al final [PERSONA_2] llamó a Acme"


def test_sweep_replaces_the_longest_value_first(vault: VaultPort, session: SessionId) -> None:
    vault.get_or_create_token(session, EntityType.ORGANIZACION, "García")
    vault.get_or_create_token(session, PERSONA, "Marta García")
    swept = Pseudonymizer(vault, Policy()).sweep(session, "Marta García habló de García y de Marta García")
    assert swept == "[PERSONA_1] habló de [ORGANIZACION_1] y de [PERSONA_1]"


def test_sweep_keeps_the_order_and_what_is_already_a_token(vault: VaultPort, session: SessionId) -> None:
    vault.get_or_create_token(session, PERSONA, "Ana")
    vault.get_or_create_token(session, PERSONA, "Rosa")
    swept = Pseudonymizer(vault, Policy()).sweep(session, "Rosa, Ana [EMAIL_1] y Rosa")
    assert swept == "[PERSONA_2], [PERSONA_1] [EMAIL_1] y [PERSONA_2]"


def test_a_score_equal_to_the_minimum_counts(vault: VaultPort, session: SessionId) -> None:
    found = DetectedEntity(PERSONA, 0, 5, "Marta", 0.5, "test")
    policy = Policy(min_scores={PERSONA: 0.5})
    assert Pseudonymizer(vault, policy).apply(session, "Marta dijo", [found]).text == "[PERSONA_1] dijo"


def test_a_first_name_skips_values_of_other_people(vault: VaultPort, session: SessionId) -> None:
    pseudo = Pseudonymizer(vault, Policy())
    text = "Luis Pérez, Marta García, Marta"
    spans = [(0, 10), (12, 24), (26, 31)]
    found = [DetectedEntity(PERSONA, a, b, text[a:b], 0.9, "test") for a, b in spans]
    assert pseudo.apply(session, text, found).text == "[PERSONA_1], [PERSONA_2], [PERSONA_2]"


def test_the_full_name_stays_linked_to_the_first_name(vault: VaultPort, session: SessionId) -> None:
    pseudo = Pseudonymizer(vault, Policy())
    for text in ("Marta", "Luis", "Marta García"):
        pseudo.apply(session, text, [DetectedEntity(PERSONA, 0, len(text), text, 0.9, "test")])
    assert vault.find_token(session, PERSONA, "Marta García") == "[PERSONA_1]"


# ------------------------------------------------------------------ respuesta en streaming
@pytest.mark.parametrize(
    "text",
    [
        "[" + "x" * (MAX_TOKEN_LEN - 1) + "] y [PERSONA_1]",
        "[" + "x" * (MAX_TOKEN_LEN * 2) + " sin cerrar, y [PERSONA_1]",
        "a[[PERSONA_1]] b",
        "xPERSONA_1 _PERSONA_1 PERSONA_1",
        "[PERSONA_1][PERSONA_1]",
        "PERSONA_1 abre la frase",
    ],
)
def test_streaming_long_brackets_and_neighbours(vault: VaultPort, session: SessionId, text: str) -> None:
    vault.get_or_create_token(session, PERSONA, "Marta")
    expected = Deanonymizer(vault).deanonymize(session, text).text
    for size in (1, 2, 3, 7, len(text)):
        s = StreamingDeanonymizer(Deanonymizer(vault), session)
        chunks = ["".join(c) for c in itertools.batched(text, size)]
        assert "".join(map(s.feed, chunks)) + s.flush() == expected
        assert s.flush() == ""  # no queda nada pendiente


def test_streaming_does_not_hold_back_text_that_cannot_be_a_token(vault: VaultPort, session: SessionId) -> None:
    s = StreamingDeanonymizer(Deanonymizer(vault), session)
    assert s.feed("Hola, buenos días.") == "Hola, buenos días."
    assert s.feed(" [" + "x" * MAX_TOKEN_LEN) == " [" + "x" * MAX_TOKEN_LEN
