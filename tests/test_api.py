import pytest

from app import create_app
from models import User, db


@pytest.fixture
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-key",
        "SQLALCHEMY_DATABASE_URI": "sqlite:///{}".format(tmp_path / "test.db"),
        "BCRYPT_LOG_ROUNDS": 4,
    })
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def signup(client, username="alice", password="password1"):
    return client.post("/signup", json={
        "username": username,
        "password": password,
        "password_confirmation": password,
    })


def test_signup_login_and_logout(client, app):
    response = signup(client)
    assert response.status_code == 201
    assert response.json == {"id": 1, "username": "alice"}
    assert client.get("/check_session").json == response.json
    with app.app_context():
        user = User.query.filter_by(username="alice").one()
        assert user.password_hash != "password1"
        assert user.verify_password("password1")
    assert client.delete("/logout").status_code == 204
    assert client.get("/check_session").status_code == 401
    assert client.post("/login", json={"username": "alice", "password": "wrongpass"}).status_code == 401
    assert client.post("/login", json={"username": "alice", "password": "password1"}).status_code == 200
    assert client.get("/check_session").status_code == 200


def test_registration_validation(client):
    assert signup(client).status_code == 201
    assert signup(client).status_code == 409
    assert signup(client, "other", "short").status_code == 400
    assert signup(client, "other", "x" * 73).status_code == 400
    assert client.post("/signup", json={
        "username": "other", "password": "password1", "password_confirmation": "no"
    }).status_code == 400
    assert signup(client, "\ud800").status_code == 400
    assert client.post("/signup", json=[]).status_code == 400


def test_all_note_endpoints_require_authentication(client):
    for method, path in [
        ("get", "/notes"), ("post", "/notes"), ("get", "/notes/1"),
        ("patch", "/notes/1"), ("delete", "/notes/1")
    ]:
        assert getattr(client, method)(path).status_code == 401


def test_notes_crud_pagination_and_ownership(client, app):
    signup(client)
    one = client.post("/notes", json={"title": "First", "content": "One"})
    assert one.status_code == 201
    note_id = one.json["id"]
    assert client.post("/notes", json={"title": "Second", "content": "Two"}).status_code == 201
    assert client.get("/notes/{}".format(note_id)).json == one.json
    page = client.get("/notes?page=2&per_page=1").json
    assert (page["total"], page["pages"], page["notes"][0]["title"]) == (2, 2, "Second")
    assert client.get("/notes?page=3&per_page=1").json["notes"] == []
    assert client.patch("/notes/{}".format(note_id), json={"title": "Edited"}).json["content"] == "One"

    other = app.test_client()
    signup(other, "bob")
    assert other.get("/notes").json["total"] == 0
    for method in ("get", "patch", "delete"):
        assert getattr(other, method)("/notes/{}".format(note_id)).status_code == 404
    assert other.post("/notes", json={"title": "X", "content": "Y", "user_id": 1}).status_code == 400
    assert client.delete("/notes/{}".format(note_id)).status_code == 204
    assert client.get("/notes/{}".format(note_id)).status_code == 404


def test_invalid_note_input_and_pagination(client):
    signup(client)
    for data in ({}, {"title": ""}, {"title": "a", "content": 2},
                 {"title": "\ud800", "content": "b"},
                 {"title": "a" * 201, "content": "b"}):
        assert client.post("/notes", json=data).status_code == 400
    note_id = client.post("/notes", json={"title": "a", "content": "b"}).json["id"]
    assert client.patch("/notes/{}".format(note_id), json={"user_id": 2}).status_code == 400
    for query in ("page=0", "per_page=101", "page=abc", "page=999999999999999999999"):
        assert client.get("/notes?" + query).status_code == 400
    assert client.get("/notes/999999999999999999999").status_code == 404


def test_cross_origin_mutations_are_rejected(client):
    assert client.post("/signup", headers={"Origin": "https://evil.example"}, json={}).status_code == 403
    assert client.post("/signup", headers={"Sec-Fetch-Site": "cross-site"}, json={}).status_code == 403
    assert client.post("/signup", headers={"Origin": "http://localhost"}, json={
        "username": "alice", "password": "password1", "password_confirmation": "password1"
    }).status_code == 201
