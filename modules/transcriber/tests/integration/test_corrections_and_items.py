"""Renombrar, corregir frases sin perder la original, y tareas con su cita."""

from tests.helpers import drain, new_meeting, upload
from transcriber.adapters.outbound.analysis.fake import FakeAnalyzer
from transcriber.domain.items import RawItem


def finished(client, text="hay que llamar a Marta mañana\nadiós a todos", **meeting):
    mid = new_meeting(client, **meeting)
    upload(client, mid, 0, text)
    client.post(f"/meetings/{mid}/finish")
    drain()
    return mid


def exported(env, mid):
    return (env / "exports" / f"meeting_{mid}.md").read_text(encoding="utf-8")


def test_rename_changes_only_what_is_sent(client, env):
    mid = finished(client, title="Sin nombre", project="web")
    changed = client.patch(f"/meetings/{mid}", json={"title": "  Kickoff "}).json()
    assert (changed["title"], changed["project"]) == ("Kickoff", "web")
    assert client.patch(f"/meetings/{mid}", json={"project": ""}).json()["project"] == ""
    assert exported(env, mid).startswith("# Kickoff")
    assert client.patch("/meetings/999", json={"title": "x"}).status_code == 404
    assert client.patch(f"/meetings/{mid}", json={"title": "x" * 201}).status_code == 422


def test_correcting_a_line_keeps_the_original(client, env):
    mid = finished(client)
    line = client.get(f"/meetings/{mid}/segments").json()[0]
    assert line["original_text"] is None
    url = f"/meetings/{mid}/segments/{line['id']}"

    fixed = client.patch(url, json={"text": " Hay que llamar a Berta mañana "}).json()
    assert fixed["text"] == "Hay que llamar a Berta mañana"
    assert fixed["original_text"] == "hay que llamar a Marta mañana"
    client.patch(url, json={"text": "Hay que llamar a Berta"})  # corregir dos veces no pierde la primera
    [now, _] = client.get(f"/meetings/{mid}/segments").json()
    assert (now["text"], now["original_text"]) == ("Hay que llamar a Berta", "hay que llamar a Marta mañana")
    assert "Berta" in exported(env, mid)
    assert client.get("/search", params={"q": "berta"}).json()  # se busca lo corregido
    assert not client.get("/search", params={"q": "marta"}).json()

    back = client.patch(url, json={"text": None}).json()
    assert (back["text"], back["original_text"]) == ("hay que llamar a Marta mañana", None)


def test_only_lines_of_that_meeting_can_be_corrected(client):
    mid, other = finished(client), finished(client)
    line = client.get(f"/meetings/{other}/segments").json()[0]["id"]
    assert client.patch(f"/meetings/{mid}/segments/{line}", json={"text": "x"}).status_code == 404
    assert client.patch(f"/meetings/{other}/segments/{line}", json={"text": "   "}).status_code == 422
    assert client.patch(f"/meetings/{other}/segments/{line}", json={}).status_code == 422


TASK = RawItem("task", "Llamar a Marta", "hay que llamar a Marta mañana", owner="Yo", due="mañana")


def test_items_come_with_the_line_that_proves_them(client, env):
    FakeAnalyzer.items = [TASK, RawItem("decision", "Inventada", "decidimos algo que nadie dijo")]
    mid = finished(client)
    [item] = client.get(f"/meetings/{mid}/items").json()
    line = client.get(f"/meetings/{mid}/segments").json()[0]
    assert item["segment_id"] == line["id"] and item["quote"] == line["text"]
    assert (item["kind"], item["owner"], item["due"], item["done"]) == ("task", "Yo", "mañana", False)
    assert "- [ ] Llamar a Marta (Yo, mañana)" in exported(env, mid) and "Inventada" not in exported(env, mid)


def test_a_finished_task_stays_finished_after_a_new_summary(client, env):
    FakeAnalyzer.items = [TASK]
    mid = finished(client)
    [item] = client.get(f"/meetings/{mid}/items").json()
    assert client.patch(f"/meetings/{mid}/items/{item['id']}", json={"done": True}).status_code == 204
    assert "- [x] Llamar a Marta" in exported(env, mid)
    client.post(f"/meetings/{mid}/analyze")
    drain()
    [again] = client.get(f"/meetings/{mid}/items").json()
    assert again["done"]
    assert client.patch(f"/meetings/{mid}/items/999", json={"done": True}).status_code == 404
    assert client.delete(f"/meetings/{mid}").status_code == 204
    assert client.get(f"/meetings/{mid}/items").status_code == 404
