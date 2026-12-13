# Productivity Notes API

A Flask API for personal notes, using bcrypt password hashes and signed Flask
session cookies. Each note belongs to one user. The included
`client-with-sessions` frontend supports the authentication flow; it does not
yet have screens for notes. The JWT client is not used.

## Setup

Requires Python 3.8.13 or newer and Pipenv. From the repository root:

```bash
pipenv install --dev
export SECRET_KEY="$(pipenv run python -c 'import secrets; print(secrets.token_hex(32))')"
pipenv run flask --app app:create_app db upgrade
export SEED_PASSWORD='replace-with-your-own-demo-password'
pipenv run python seed.py
pipenv run flask --app app:create_app run --port 5555
```

Keep the generated `SECRET_KEY` private and persist it in your environment
across restarts; generating a new one invalidates existing sessions. Never
commit real credentials. The default SQLite database is
`instance/productivity.db`; set `DATABASE_URL` to use another SQLAlchemy
database URI. The seed command creates user `demo` with two notes and the
password provided in `SEED_PASSWORD`. It does nothing if `demo` already exists,
so it will not overwrite existing data. The seed password must meet the signup
password rules.

The Pipfile pins the lab's main dependencies. `Pipfile.lock` is intentionally
not committed so Pipenv can resolve transitive dependencies for the Python
version in use.

To try the supplied frontend, run `npm install` and `npm start` in
`client-with-sessions/` in a separate terminal. It runs on port 4000 and proxies
API requests to port 5555. For tests, run:

```bash
pipenv run python -m pytest -q
```

## API

Requests with bodies use `Content-Type: application/json`. Errors use
`{"errors": ["message"]}`. Authentication responses expose only `id` and
`username`, never password hashes.

| Method and path | Description |
| --- | --- |
| `POST /signup` | Register and log in. JSON: `username`, `password`, `password_confirmation`. Returns 201; duplicate username returns 409. |
| `POST /login` | Log in with `username` and `password`. Returns 200 or 401 for invalid credentials. |
| `GET /check_session` | Return the current user, or 401 when logged out. |
| `DELETE /logout` | Clear the current session; returns 204, or 401 when logged out. |
| `GET /notes?page=1&per_page=10` | List the current user's notes ordered by ID. Returns `notes`, `page`, `per_page`, `total`, and `pages`. An out-of-range page returns an empty list. |
| `POST /notes` | Create a note from `title` and `content`; returns 201. Ownership is assigned from the session. |
| `GET /notes/<id>` | Get an owned note; returns 200. |
| `PATCH /notes/<id>` | Update `title` and/or `content` of an owned note; returns 200. |
| `DELETE /notes/<id>` | Delete an owned note; returns 204. |

All note endpoints require authentication (401 otherwise). A missing or
another user's note returns 404. Invalid inputs return 400. A title must be a
nonblank string of at most 200 characters; content must be a nonblank string.
Only these two fields may be supplied. `page` is an integer from 1 through
2147483647; `per_page` is an integer from 1 through 100. Usernames are trimmed
and limited to 80 characters. Passwords must contain at least 8 characters and
at most 72 UTF-8 bytes.

## Deployment notes

Cookies are HTTP-only and SameSite=Strict; set `SESSION_COOKIE_SECURE=1` when
serving over HTTPS. Mutating requests with a cross-origin `Origin` or
`Sec-Fetch-Site: cross-site` are rejected. Serve the frontend and API on the
same origin. Configure a trusted reverse proxy so Flask sees the public scheme
and host for origin checks. Do not expose the Flask development server in
production; use HTTPS, a production WSGI server, and appropriate rate limiting.
Flask's signed cookies expire after seven days; logout clears the browser's
cookie but cannot revoke a copied cookie. Rotating the secret invalidates all
sessions.
