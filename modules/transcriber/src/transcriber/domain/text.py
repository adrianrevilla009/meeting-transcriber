import unicodedata


def fold(text: str) -> str:
    """Minúsculas y sin tildes, para comparar como lo haría una persona: «Reunión» y «reunion» son lo mismo."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
