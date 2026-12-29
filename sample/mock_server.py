# Stateless mock for testing Django's normal and expired-response flows.
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()


class ChatRequest(BaseModel):
    session_id: str
    message: str


@app.post('/chat')
def chat(request: ChatRequest):
    # Use a test message to simulate an expired Redis context.
    print(request.session_id)
    if request.message.strip().lower() == 'expire':
        raise HTTPException(status_code=410, detail='Conversation expired')

    return {'answer': f'Mock response: {request.message}'}
