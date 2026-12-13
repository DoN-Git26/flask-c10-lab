import os

from app import create_app, valid_password
from models import Note, User, db


def seed():
    password = os.environ.get("SEED_PASSWORD")
    if not valid_password(password):
        raise RuntimeError("Set SEED_PASSWORD to at least 8 characters and at most 72 UTF-8 bytes.")
    app = create_app()
    with app.app_context():
        user = User.query.filter_by(username="demo").first()
        if user is not None:
            print("Demo user already exists; no changes made.")
            return
        user = User(username="demo")
        user.set_password(password)
        user.notes = [
            Note(title="Welcome", content="Your first productivity note."),
            Note(title="Plan", content="Write down your next goal."),
        ]
        db.session.add(user)
        db.session.commit()
        print("Created the demo user and two notes.")


if __name__ == "__main__":
    seed()
