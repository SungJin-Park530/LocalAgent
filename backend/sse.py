import json

from fastapi.encoders import jsonable_encoder
from langchain_core.messages import BaseMessage, message_to_dict


def format_sse_event(event_type: str, data: dict) -> str:
    payload = jsonable_encoder(data, custom_encoder={BaseMessage: message_to_dict})
    encoded = json.dumps({"type": event_type, "payload": payload}, ensure_ascii=False, allow_nan=False)
    return f"event: {event_type}\ndata: {encoded}\n\n"