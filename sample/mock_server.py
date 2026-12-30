# Stateless mock for testing Django's normal and expired-response flows.
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, StrictBool

app = FastAPI()


class ChatRequest(BaseModel):
    session_id: str
    message: str
    new_chat: StrictBool | None = None


@app.post('/chat')
def chat(request: ChatRequest):
    # Use a test message to simulate an expired Redis context.
    print(request.session_id)
    if request.message.strip().lower() == 'expire':
        raise HTTPException(status_code=410, detail='Conversation expired')

    return {'answer': f'Mock response: {request.message}'}
