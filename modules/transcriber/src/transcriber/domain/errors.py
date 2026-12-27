"""Lo que puede impedir una operación. El adaptador HTTP decide con qué código se cuenta."""


class NotFound(Exception):
    pass


class LineNotFound(NotFound):
    def __init__(self) -> None:
        super().__init__("Esa frase no está en la reunión")


class ItemNotFound(NotFound):
    def __init__(self) -> None:
        super().__init__("Ese punto no está en la reunión")


class SpeakerNotFound(NotFound):
    def __init__(self) -> None:
        super().__init__("Esa persona no está en la reunión")


class MeetingNotFound(NotFound):
    def __init__(self) -> None:
        super().__init__("Reunión no encontrada")


class NotAvailable(Exception):
    """Falta algo que esa función necesita, como un modelo sin descargar."""


class NotAllowedNow(Exception):
    """La operación existe, pero no en el estado actual de la reunión."""
