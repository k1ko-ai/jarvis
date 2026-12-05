from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.clock import to_iso
from app.services.tasks import MANUAL_TRANSITIONS, STATUSES, SYSTEM_ONLY
from tests.conftest import Device, ws_headers


def _create(client: TestClient, headers: dict[str, str], **fields: object) -> dict[str, object]:
    response = client.post("/api/v1/tasks", json={"title": "Task", **fields}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def _status(client: TestClient, headers: dict[str, str], task_id: object, status: str, **extra: object):  # type: ignore[no-untyped-def]
    return client.patch(f"/api/v1/tasks/{task_id}", json={"status": status, **extra}, headers=headers)


def test_tasks_require_workspace_header(client: TestClient, owner: Device) -> None:
    response = client.get("/api/v1/tasks", headers=owner.headers)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "workspace_required"


def test_unknown_workspace_is_404(client: TestClient, owner: Device) -> None:
    assert client.get("/api/v1/tasks", headers=ws_headers(owner, "01NOPE")).status_code == 404


def test_new_task_starts_in_inbox(client: TestClient, owner: Device, personal_ws: str) -> None:
    task = _create(client, ws_headers(owner, personal_ws), priority="high", description="d")
    assert task["status"] == "inbox"
    assert task["origin"] == "manual"


def test_happy_path_inbox_to_completed(client: TestClient, owner: Device, personal_ws: str) -> None:
    h = ws_headers(owner, personal_ws)
    task = _create(client, h)
    deadline = to_iso(datetime.now(UTC) + timedelta(days=2))
    planned = _status(client, h, task["id"], "planned", deadline=deadline)
    assert planned.status_code == 200, planned.text
    started = _status(client, h, task["id"], "in_progress").json()
    assert started["started_at"] is not None
    done = _status(client, h, task["id"], "completed").json()
    assert done["status"] == "completed" and done["completed_at"] is not None


def test_planning_requires_deadline(client: TestClient, owner: Device, personal_ws: str) -> None:
    h = ws_headers(owner, personal_ws)
    task = _create(client, h)
    response = _status(client, h, task["id"], "planned")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_transition"


@pytest.mark.parametrize("target", sorted(SYSTEM_ONLY))
def test_system_only_statuses_cannot_be_set_manually(
    client: TestClient, owner: Device, personal_ws: str, target: str
) -> None:
    h = ws_headers(owner, personal_ws)
    task = _create(client, h)
    _status(client, h, task["id"], "in_progress")
    assert _status(client, h, task["id"], target).status_code == 409


@pytest.mark.parametrize("terminal", ["completed", "cancelled"])
def test_terminal_statuses_have_no_exit(
    client: TestClient, owner: Device, personal_ws: str, terminal: str
) -> None:
    h = ws_headers(owner, personal_ws)
    task = _create(client, h)
    assert _status(client, h, task["id"], terminal).status_code == 200
    for target in ("inbox", "in_progress", "planned"):
        assert _status(client, h, task["id"], target).status_code == 409


def test_waiting_cannot_jump_to_completed(client: TestClient, owner: Device, personal_ws: str) -> None:
    h = ws_headers(owner, personal_ws)
    task = _create(client, h)
    _status(client, h, task["id"], "in_progress")
    assert (
        _status(client, h, task["id"], "waiting", status_reason="external").json()["status_reason"]
        == "external"
    )
    assert _status(client, h, task["id"], "completed").status_code == 409


def test_transition_table_covers_every_status() -> None:
    assert set(MANUAL_TRANSITIONS) == set(STATUSES)
    for targets in MANUAL_TRANSITIONS.values():
        assert not targets & SYSTEM_ONLY
        assert targets <= set(STATUSES)


def test_status_change_is_audited(client: TestClient, owner: Device, personal_ws: str) -> None:
    h = ws_headers(owner, personal_ws)
    task = _create(client, h)
    _status(client, h, task["id"], "in_progress")
    entries = client.get("/api/v1/audit?action=task.status", headers=owner.headers).json()["items"]
    assert entries[0]["target"] == task["id"]
    assert entries[0]["data"]["to"] == "in_progress"


def test_views_today_overdue_waiting_blocked(client: TestClient, owner: Device, personal_ws: str) -> None:
    h = ws_headers(owner, personal_ws)
    now = datetime.now(UTC)
    overdue = _create(client, h, title="late", deadline=to_iso(now - timedelta(days=1)))
    urgent = _create(client, h, title="urgent", priority="urgent")
    later = _create(client, h, title="later", deadline=to_iso(now + timedelta(days=5)))
    done = _create(client, h, title="done", deadline=to_iso(now - timedelta(days=2)))
    _status(client, h, done["id"], "completed")
    waiting = _create(client, h, title="waiting")
    _status(client, h, waiting["id"], "waiting")
    blocked = _create(client, h, title="blocked")
    _status(client, h, blocked["id"], "blocked")

    def ids(view: str) -> set[object]:
        return {t["id"] for t in client.get(f"/api/v1/tasks?view={view}", headers=h).json()["items"]}

    assert ids("overdue") == {overdue["id"]}
    assert {overdue["id"], urgent["id"]} <= ids("today")
    assert later["id"] not in ids("today") and done["id"] not in ids("today")
    assert ids("upcoming") == {later["id"]}
    assert ids("waiting") == {waiting["id"]}
    assert ids("blocked") == {blocked["id"]}


def test_today_is_sorted_by_priority(client: TestClient, owner: Device, personal_ws: str) -> None:
    h = ws_headers(owner, personal_ws)
    _create(client, h, title="high", priority="high")
    _create(client, h, title="urgent", priority="urgent")
    titles = [t["title"] for t in client.get("/api/v1/tasks?view=today", headers=h).json()["items"]]
    assert titles == ["urgent", "high"]


def test_deadline_must_have_timezone(client: TestClient, owner: Device, personal_ws: str) -> None:
    response = client.post(
        "/api/v1/tasks",
        json={"title": "x", "deadline": "2026-12-05T10:00:00"},
        headers=ws_headers(owner, personal_ws),
    )
    assert response.status_code == 422


def test_task_project_must_be_in_same_workspace(client: TestClient, owner: Device, personal_ws: str) -> None:
    other = client.post("/api/v1/workspaces", json={"name": "Co"}, headers=owner.headers).json()
    project = client.post(
        "/api/v1/projects", json={"name": "P"}, headers=ws_headers(owner, other["id"])
    ).json()
    response = client.post(
        "/api/v1/tasks",
        json={"title": "x", "project_id": project["id"]},
        headers=ws_headers(owner, personal_ws),
    )
    assert response.status_code == 422


def test_edit_and_delete_task(client: TestClient, owner: Device, personal_ws: str) -> None:
    h = ws_headers(owner, personal_ws)
    task = _create(client, h)
    edited = client.patch(f"/api/v1/tasks/{task['id']}", json={"title": "New", "deadline": None}, headers=h)
    assert edited.json()["title"] == "New"
    assert client.delete(f"/api/v1/tasks/{task['id']}", headers=h).status_code == 204
    assert client.get(f"/api/v1/tasks/{task['id']}", headers=h).status_code == 404
