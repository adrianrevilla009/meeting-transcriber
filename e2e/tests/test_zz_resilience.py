"""E2E de resiliencia (se ejecuta el último: para y arranca un contenedor)."""

import httpx
from helpers import compose, new_meeting, wait_event, wait_until


def test_the_web_and_the_transcriber_keep_working_when_the_assistant_is_down(anon: httpx.Client, web: httpx.Client) -> None:
    mid = new_meeting(web, "e2e reinicio")
    assert web.post(f"/assistant/v1/meetings/{mid}/ask", json={"text": "¿Qué queda pendiente?"}).status_code == 202
    answer = wait_event(web, mid, "answer_done")[-1]

    assert compose("stop", "assistant", timeout=120).returncode == 0
    try:
        assert anon.get("/healthz").status_code == 200
        assert anon.get("/").status_code == 200  # la web carga igual
        assert web.get("/api/meetings").status_code == 200  # y el transcriber sigue en pie
        down = web.get(f"/assistant/v1/meetings/{mid}/status")
        assert down.status_code in (502, 503, 504)  # la UI lo muestra como "Asistente no disponible"
    finally:
        assert compose("start", "assistant", timeout=120).returncode == 0
        wait_until(lambda: anon.get("/assistant/health").status_code == 200, timeout=90, interval=2, what="que el asistente vuelva")

    # Tras el reinicio la pregunta y su respuesta siguen ahí: se guardaron con la reunión.
    assert web.get(f"/assistant/v1/meetings/{mid}/status").json() == {"following": False, "questions": 1, "answers": 1}
    again = wait_event(web, mid, "answer_done")[-1]
    assert again["content"] == answer["content"] and again["id"] > answer["id"]
    assert answer["content"] in web.get(f"/api/meetings/{mid}/transcript").text
