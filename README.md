# django-chatbot
chatbot in django

## Development

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
# Generate a private local key once (preserves an existing .env).
(umask 077; test -e .env || python -c 'import secrets; print("DJANGO_SECRET_KEY=" + secrets.token_urlsafe(64))' > .env)
python manage.py migrate
python manage.py collectstatic --noinput
uvicorn chatbot.asgi:application --reload --port 8000
```

To run the local mock backend (if present):

```sh
uvicorn sample.mock_server:app --reload --port 8001
```

## Production dependencies

Heroku installs the dependencies in `requirements.txt`.
Development-only dependencies are listed in `requirements-dev.txt`.

## Automated tests

```sh
python -m pytest
```

Each test prints its expected and actual results, followed by PASS/FAIL.
The tests use a local in-process mock and a temporary test database. No Ollama,
Redis, external API, or separately running mock server is required.

## CI/CD

GitHub Actions runs the Django checks and pytest on pushes to `main`, pull
requests, and manual runs. After a successful push to `main`, the promotion job pushes
the exact tested commit to the `heroku` branch without force-pushing. Failed
checks, pull requests, and outdated commits cannot promote a release.

For automatic Heroku deployment, connect this repository to the existing app
from the Heroku Dashboard's Deploy tab and select the `heroku` branch, not
`main`. Enable automatic deploys only after the production configuration
(secret key, database, static files, backend URL) is ready. The promotion job
is the CI gate; verify the Heroku release after the first promoted commit.
See [Heroku GitHub integration](https://devcenter.heroku.com/articles/github-integration).

## Secret key

Django reads `DJANGO_SECRET_KEY` from the process environment or the ignored
local `.env` file. Never commit the real key. `.env.example` lists the configuration variables and safe local defaults. For Heroku, generate a separate random key and set it in
Settings > Config Vars under `DJANGO_SECRET_KEY` before deploying. Keep the same
key across deploys. Set `CHAT_BACKEND_URL` to the reachable FastAPI endpoint in
Heroku Config Vars; the example URL is for local development only. CI generates
a temporary key for each test run.

## Environment configuration

Copy the variable names from `.env.example`. Django reads local `.env` values
without overriding process environment variables; use Config Vars on Heroku.

- `DJANGO_DEBUG`: keep `False` in production.
- `DJANGO_ALLOWED_HOSTS`: comma-separated hostnames (no scheme or port). Set the
  exact Heroku app hostname in production.
- `CHAT_BACKEND_URL`: use HTTPS for remote endpoints.
- `CHAT_BACKEND_API_TOKEN`: optional Bearer token shared with FastAPI, required
  before exposing FastAPI publicly. Never commit the token.
- `CHAT_BACKEND_TIMEOUT`: timeout in seconds (default 25).
- `CF_ACCESS_CLIENT_ID` and `CF_ACCESS_CLIENT_SECRET`: optional Cloudflare Access
  service credentials. Set both or neither.
- `DATABASE_URL`: optional PostgreSQL URL. Without PostgreSQL, Django uses
  SQLite for database features and signed cookies for chat session IDs, so chat
  works on Heroku without a persistent database. With PostgreSQL configured,
  Django uses database-backed sessions; use SSL (e.g. `sslmode=require`).
  Signed cookies are not encrypted: do not store secrets or conversation text
  in them. Existing sessions may expire when switching session backends.
  Keep `DJANGO_DEBUG=False`; unexpected request errors appear in server logs.

## Chat backend request

Django sends `session_id`, `message`, and `new_chat` to FastAPI. Django sets
`new_chat=true` only when it generates a new conversation UUID, and
`new_chat=false` for subsequent messages. The browser does not control this flag. FastAPI also accepts `null` or an
omitted flag as a follow-up.
The existing UI and the stateless mock's `expire` trigger are unchanged.

## Frontend files

- `chatbotapp/templates/home.html`: HTML layout and Django template tags.
- `chatbotapp/static/chatbotapp/chat.js`: browser chat and session-storage logic.
- `chatbotapp/static/chatbotapp/chat.css`: chat styling.

WhiteNoise serves collected static assets with `DEBUG=False`, including on
Heroku. Run `python manage.py collectstatic --noinput` after editing the static
files, before starting Uvicorn or running tests. Heroku runs collectstatic during
its Python build. The generated `staticfiles/` directory is ignored by Git.
