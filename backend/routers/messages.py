import re
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator

import coding_manager
import room_manager
from backend.runtime import coding_state_lock, room_state_lock
from backend.state_store import StateStore


router = APIRouter(prefix="/api/messages", tags=["messages"])


class FeedbackUpdate(BaseModel):
    feedback: Literal[1, -1] | None

    @field_validator("feedback", mode="before")
    @classmethod
    def validate_feedback(cls, value):
        if value is not None and (type(value) is not int or value not in (1, -1)):
            raise ValueError("Feedback must be 1, -1, or null")
        return value


@router.patch("/{message_id}/feedback")
def update_feedback(message_id: str, body: FeedbackUpdate):
    match = re.fullmatch(r"(chat|coding)-([1-9][0-9]*)", message_id)
    if not match:
        raise HTTPException(404, "Message not found")
    domain, identifier = match.groups()
    if len(identifier) > 19 or int(identifier) > 9223372036854775807:
        raise HTTPException(404, "Message not found")
    lock = room_state_lock if domain == "chat" else coding_state_lock
    path = room_manager.ROOM_STATE_PATH if domain == "chat" else coding_manager._state_path()
    with lock:
        if not StateStore(path).update_message_feedback(domain, int(identifier), body.feedback):
            raise HTTPException(404, "Message not found")
    return {"id": message_id, "feedback": body.feedback}