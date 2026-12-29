"""Milestone 4b: lead stages and notes."""

import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import workspace_session
from app.integrations.llm.demo import DemoLLM
from app.models import Activity, Lead, Note
from app.modules.leads import importer
from app.modules.leads.importer import merge_leads
from app.modules.leads.stages import STAGES, later
from tests.conftest import ORIGIN, register
from tests.test_drafts import Writes, make, use
from tests.test_worker import drain, queued


def lead(client, **kw):
    ids = queued(client.workspace_id, **kw)
    return ids, f"/api/v1/leads/{ids.lead_id}"


def move(client, url, stage):
    return client.put(f"{url}/stage", json={"stage": stage})


def timeline(client, url):
    return client.get(f"{url}/timeline").json()


def test_there_are_ten_stages_and_new_leads_start_at_the_first(logged_in):
    _, url = lead(logged_in)
    assert len(STAGES) == 10 and logged_in.get(url).json()["status"] == STAGES[0] == "NEW"


def test_a_move_is_saved_and_recorded_once(logged_in):
    _, url = lead(logged_in)
    assert move(logged_in, url, "MEETING").status_code == 204
    assert move(logged_in, url, "MEETING").status_code == 204
    assert logged_in.get(url).json()["status"] == "MEETING"
    assert [e["text"] for e in timeline(logged_in, url)] == ["NEW → MEETING"]
    assert move(logged_in, url, "SOMEDAY").status_code == 422


def test_notes_are_listed_newest_first(logged_in):
    _, url = lead(logged_in)
    for body in ("first", "<b>second</b>"):
        assert logged_in.post(f"{url}/notes", json={"body": body}).status_code == 201
    assert [(e["kind"], e["text"]) for e in timeline(logged_in, url)] == [
        ("note", "<b>second</b>"),
        ("note", "first"),
    ]


@pytest.mark.parametrize("body", ["", "   ", "x" * 2001])
def test_a_bad_note_is_refused(logged_in, body):
    _, url = lead(logged_in)
    assert logged_in.post(f"{url}/notes", json={"body": body}).status_code == 422


def test_later_stage_wins_and_lost_only_if_both():
    assert later("NEW", "QUALIFIED") == later("QUALIFIED", "NEW") == "QUALIFIED"
    assert later("LOST", "MEETING") == later("MEETING", "LOST") == "MEETING"
    assert later("LOST", "LOST") == "LOST"


def test_a_merge_keeps_notes_history_and_the_later_stage(logged_in):
    ids, url = lead(logged_in, leads=2)
    other = f"/api/v1/leads/{ids.lead_ids[1]}"
    drain(DemoLLM())  # leads with research still queued cannot be merged
    move(logged_in, other, "REPLIED")
    logged_in.post(f"{other}/notes", json={"body": "call back"})
    with workspace_session(logged_in.workspace_id) as s:
        merge_leads(s, s.get(Lead, ids.lead_id), s.get(Lead, ids.lead_ids[1]))
    assert logged_in.get(url).json()["status"] == "REPLIED"
    assert {e["text"] for e in timeline(logged_in, url)} == {"call back", "NEW → REPLIED"}


def test_notes_never_reach_the_draft_writer(logged_in):
    ids = queued(logged_in.workspace_id, websites=["hotel-example.in"])
    drain(DemoLLM())
    url = f"/api/v1/leads/{ids.lead_id}"
    logged_in.post(f"{url}/notes", json={"body": "PRIVATE-NOTE"})
    llm = use(logged_in, Writes())
    assert make(logged_in, url).status_code == 201
    assert llm.prompts and "PRIVATE-NOTE" not in llm.prompts[0]


def test_another_workspace_gets_nothing(logged_in):
    _, url = lead(logged_in)
    with TestClient(logged_in.app, headers={"Origin": ORIGIN}) as other:
        register(other, email="other@example.com")
        assert move(other, url, "WON").status_code == 404
        assert other.get(f"{url}/timeline").status_code == 404
        assert other.post(f"{url}/notes", json={"body": "x"}).status_code == 404
    with workspace_session(logged_in.workspace_id) as s:
        assert s.scalars(select(Note)).all() == s.scalars(select(Activity)).all() == []


@pytest.mark.parametrize("action", ["note", "move"])
def test_a_write_during_a_merge_is_refused_not_lost(logged_in, monkeypatch, action):
    ids, _ = lead(logged_in, leads=2)
    drain(DemoLLM())
    other = f"/api/v1/leads/{ids.lead_ids[1]}"
    real, answers = importer._move_outreach, []

    def write():
        if action == "note":
            answers.append(logged_in.post(f"{other}/notes", json={"body": "late"}).status_code)
        else:
            answers.append(move(logged_in, other, "WON").status_code)

    writer = threading.Thread(target=write)

    def and_then_write(s, keep, drop):
        real(s, keep, drop)
        writer.start()
        time.sleep(1.5)  # long enough to finish, unless it has to wait for the merge

    monkeypatch.setattr(importer, "_move_outreach", and_then_write)
    with workspace_session(logged_in.workspace_id) as s:
        merge_leads(s, s.get(Lead, ids.lead_id), s.get(Lead, ids.lead_ids[1]))
    writer.join(timeout=20)
    assert answers == [404]


def test_a_note_with_a_nul_character_is_refused(logged_in):
    _, url = lead(logged_in)
    assert logged_in.post(f"{url}/notes", json={"body": "a\u0000b"}).status_code == 422
