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
