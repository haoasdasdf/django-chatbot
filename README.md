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

GitHub Actions runs the Django checks and pytest on pushes and pull requests.
For automatic Heroku deployment, connect this repository to the existing app
from the Heroku Dashboard's Deploy tab, choose `main`, select **Wait for CI to
pass before deploy**, and enable automatic deploys only after the Heroku app's
production configuration (secret key, database, static files, backend URL) is
ready. See [Heroku GitHub integration](https://devcenter.heroku.com/articles/github-integration).
