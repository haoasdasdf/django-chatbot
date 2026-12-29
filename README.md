# django-chatbot
chatbot in django

## Development

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python manage.py migrate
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
