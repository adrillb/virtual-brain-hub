import pytest
from fastapi.testclient import TestClient

from svc_common import ServiceError, ToolRegistry, create_service

TOKEN = "test-token"
H = {"X-Internal-Token": TOKEN, "X-User-Id": "42"}


@pytest.fixture(autouse=True)
def _token(monkeypatch):
    monkeypatch.setenv("INTERNAL_TOKEN", TOKEN)


def make_client(authorize=None):
    reg = ToolRegistry()

    @reg.tool(
        "add",
        "Suma",
        {"type": "object", "properties": {"a": {}, "b": {}}, "required": ["a", "b"]},
        access="write",
    )
    def add(user_id, a, b):
        return a + b

    @reg.tool("boom", "Falla")
    def boom(user_id):
        raise RuntimeError("x")

    kwargs = {"authorize": authorize} if authorize else {}
    return TestClient(create_service("t", "1", registry=reg, **kwargs), raise_server_exceptions=False)


def test_rejects_missing_and_wrong_token():
    c = make_client()
    assert c.get("/health").status_code == 401
    r = c.get("/health", headers={"X-Internal-Token": "nope"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


def test_fails_closed_without_configured_token(monkeypatch):
    monkeypatch.delenv("INTERNAL_TOKEN")
    assert make_client().get("/health", headers=H).status_code == 500


def test_health_and_tools_listing():
    c = make_client()
    assert c.get("/health", headers=H).json()["status"] == "ok"
    tools = {t["name"]: t for t in c.get("/tools", headers=H).json()["tools"]}
    assert tools["add"]["access"] == "write"


def test_call_tool():
    r = make_client().post("/tools/add", json={"a": 1, "b": 2}, headers=H)
    assert r.json() == {"result": 3}


def test_call_tool_errors():
    c = make_client()
    assert c.post("/tools/nope", json={}, headers=H).status_code == 404
    assert c.post("/tools/add", json={"a": 1}, headers=H).status_code == 422
    assert c.post("/tools/add", json={"a": 1, "b": 2, "c": 3}, headers=H).status_code == 422
    no_user = {"X-Internal-Token": TOKEN}
    assert c.post("/tools/add", json={"a": 1, "b": 2}, headers=no_user).status_code == 400
    r = c.post("/tools/boom", json={}, headers=H)
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error"


def test_tools_visibility_per_user():
    reg = ToolRegistry()
    reg.tool("r", "lee")(lambda user_id: 1)
    reg.tool("w", "escribe", access="write")(lambda user_id: 2)
    app = create_service("t", "1", registry=reg, visible=lambda uid, t: uid == "1" or t.access == "read")
    c = TestClient(app)
    names = lambda h: {t["name"] for t in c.get("/tools", headers=h).json()["tools"]}  # noqa: E731
    assert names({"X-Internal-Token": TOKEN}) == {"r", "w"}
    assert names({"X-Internal-Token": TOKEN, "X-User-Id": "1"}) == {"r", "w"}
    assert names({"X-Internal-Token": TOKEN, "X-User-Id": "2"}) == {"r"}


def test_prompt_context():
    c = TestClient(create_service("t", "1", prompt_context=lambda uid: f"hola {uid}"))
    assert c.get("/prompt-context", headers=H).json() == {"text": "hola 42"}
    assert TestClient(create_service("t", "1")).get("/prompt-context", headers=H).json() == {"text": ""}


def test_authorizer_can_forbid():
    def deny_writes(user_id, tool, args):
        if tool.access == "write":
            raise ServiceError("forbidden", "sin permiso", 403)

    r = make_client(deny_writes).post("/tools/add", json={"a": 1, "b": 2}, headers=H)
    assert r.status_code == 403
