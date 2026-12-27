"""Lo que puede impedir una operación. El adaptador HTTP decide con qué código se cuenta."""


class MeetingNotFound(Exception):
    def __init__(self) -> None:
        super().__init__("Reunión no encontrada")


class NotAllowedNow(Exception):
    """La operación existe, pero no en el estado actual de la reunión."""
