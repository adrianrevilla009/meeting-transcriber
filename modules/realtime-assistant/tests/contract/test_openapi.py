"""El contrato publicado en contracts/ es exactamente el que sirve la API. Se actualiza con `make contracts`."""

import json
from pathlib import Path
from typing import Any, cast

from realtime_assistant.adapters.inbound.api.app import create_app

CONTRACT = Path(__file__).parents[4] / "contracts" / "realtime-assistant.openapi.json"


def render() -> str:
    schema = create_app(cast(Any, None), api_token="").openapi()
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def test_the_published_contract_is_up_to_date() -> None:
    assert CONTRACT.read_text(encoding="utf-8") == render(), "La API ha cambiado: ejecuta `make contracts`"


if __name__ == "__main__":
    CONTRACT.write_text(render(), encoding="utf-8")
