import os
from datetime import timedelta
from functools import wraps
from urllib.parse import urlsplit

from flask import Flask, g, jsonify, request, session
from flask_migrate import Migrate
from sqlalchemy.exc import IntegrityError

from models import Note, User, bcrypt, db


def error(message, status):
    return jsonify(errors=[message]), status


def require_user(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user_id = session.get("user_id")
        user = db.session.get(User, user_id) if isinstance(user_id, int) else None
        if user is None:
            session.clear()
            return error("Authentication required.", 401)
        g.user = user
        return view(*args, **kwargs)

    return wrapped


def json_object():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def valid_text(value):
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        value.encode("utf-8")
        return True
    except UnicodeEncodeError:
        return False


def valid_password(password):
    if not isinstance(password, str) or len(password) < 8:
        return False
    try:
        return len(password.encode("utf-8")) <= 72
    except UnicodeEncodeError:
        return False


def validate_note(data, partial=False):
    if data is None or not data:
        return "A JSON object with note fields is required."
    if set(data) - {"title", "content"}:
        return "Only title and content may be supplied."
    if not partial and set(data) != {"title", "content"}:
        return "Title and content are required."
    for field in ("title", "content"):
        if field in data and not valid_text(data[field]):
            return "{} must be a non-empty UTF-8 string.".format(field.capitalize())
    if "title" in data and len(data["title"]) > 200:
        return "Title must be at most 200 characters."
    return None


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", "sqlite:///productivity.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
        MAX_CONTENT_LENGTH=1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Set the SECRET_KEY environment variable before starting the app.")

    db.init_app(app)
    bcrypt.init_app(app)
    Migrate(app, db)

    @app.before_request
    def reject_cross_origin_mutations():
        if request.method not in ("POST", "PATCH", "DELETE", "PUT"):
            return None
        origin = request.headers.get("Origin")
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return error("Cross-site requests are not allowed.", 403)
        if origin:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in ("http", "https")
                or parsed.netloc != request.host
                or parsed.scheme != request.scheme
                or parsed.path
                or parsed.query
                or parsed.fragment
            ):
                return error("Cross-origin requests are not allowed.", 403)
        return None

    @app.errorhandler(413)
    def request_too_large(_error):
        return error("Request body is too large.", 413)

    @app.post("/signup")
    def signup():
        data = json_object()
        if data is None:
            return error("A JSON object is required.", 400)
        username = data.get("username")
        password = data.get("password")
        if not valid_text(username) or len(username.strip()) > 80:
            return error("Username must be between 1 and 80 characters.", 400)
        username = username.strip()
        if not valid_password(password):
            return error("Password must be at least 8 characters and at most 72 UTF-8 bytes.", 400)
        if password != data.get("password_confirmation"):
            return error("Password confirmation does not match.", 400)
        user = User(username=username)
        user.set_password(password)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return error("Username is already taken.", 409)
        session.clear()
        session.permanent = True
        session["user_id"] = user.id
        return jsonify(user.to_dict()), 201

    @app.post("/login")
    def login():
        data = json_object()
        if data is None:
            return error("A JSON object is required.", 400)
        username, password = data.get("username"), data.get("password")
        if not valid_text(username) or not valid_password(password):
            return error("Invalid username or password.", 401)
        user = User.query.filter_by(username=username.strip()).first()
        if user is None or not user.verify_password(password):
            return error("Invalid username or password.", 401)
        session.clear()
        session.permanent = True
        session["user_id"] = user.id
        return jsonify(user.to_dict())

    @app.get("/check_session")
    @require_user
    def check_session():
        return jsonify(g.user.to_dict())

    @app.delete("/logout")
    @require_user
    def logout():
        session.clear()
        return "", 204

    @app.get("/notes")
    @require_user
    def list_notes():
        try:
            page = int(request.args.get("page", "1"))
            per_page = int(request.args.get("per_page", "10"))
        except ValueError:
            return error("Page and per_page must be integers.", 400)
        if not 1 <= page <= 2147483647 or not 1 <= per_page <= 100:
            return error("Page must be between 1 and 2147483647 and per_page between 1 and 100.", 400)
        pagination = Note.query.filter_by(user_id=g.user.id).order_by(Note.id).paginate(
            page=page, per_page=per_page, error_out=False
        )
        return jsonify(
            notes=[note.to_dict() for note in pagination.items],
            page=page,
            per_page=per_page,
            total=pagination.total,
            pages=pagination.pages,
        )

    @app.post("/notes")
    @require_user
    def create_note():
        data = json_object()
        validation_error = validate_note(data)
        if validation_error:
            return error(validation_error, 400)
        note = Note(title=data["title"], content=data["content"], user_id=g.user.id)
        db.session.add(note)
        db.session.commit()
        return jsonify(note.to_dict()), 201

    def owned_note(note_id):
        if note_id > 9223372036854775807:
            return None
        return Note.query.filter_by(id=note_id, user_id=g.user.id).first()

    @app.get("/notes/<int:note_id>")
    @require_user
    def get_note(note_id):
        note = owned_note(note_id)
        if note is None:
            return error("Note not found.", 404)
        return jsonify(note.to_dict())

    @app.patch("/notes/<int:note_id>")
    @require_user
    def update_note(note_id):
        note = owned_note(note_id)
        if note is None:
            return error("Note not found.", 404)
        data = json_object()
        validation_error = validate_note(data, partial=True)
        if validation_error:
            return error(validation_error, 400)
        for field in ("title", "content"):
            if field in data:
                setattr(note, field, data[field])
        db.session.commit()
        return jsonify(note.to_dict())

    @app.delete("/notes/<int:note_id>")
    @require_user
    def delete_note(note_id):
        note = owned_note(note_id)
        if note is None:
            return error("Note not found.", 404)
        db.session.delete(note)
        db.session.commit()
        return "", 204

    return app


if __name__ == "__main__":
    create_app().run(port=5555)
