#!/usr/bin/env python3
"""Simple collaborative LLM room server.

People can create rooms and join them with a description of their AI model
(provider/model name/endpoint). This provides a lightweight prototype for
"a place where other people from other places can join using their AI LLM".
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).parent
STATIC_INDEX = ROOT / "static" / "index.html"


def now() -> int:
    return int(time.time())


@dataclass
class Participant:
    participant_id: str
    display_name: str
    llm_provider: str
    llm_model: str
    llm_endpoint: str
    joined_at: int = field(default_factory=now)


@dataclass
class Message:
    message_id: str
    participant_id: str
    display_name: str
    content: str
    created_at: int = field(default_factory=now)


@dataclass
class Room:
    room_id: str
    name: str
    created_at: int = field(default_factory=now)
    participants: dict[str, Participant] = field(default_factory=dict)
    messages: list[Message] = field(default_factory=list)


class RoomStore:
    def __init__(self) -> None:
        self._rooms: dict[str, Room] = {}
        self._lock = threading.Lock()

    def create_room(self, name: str) -> Room:
        room = Room(room_id=secrets.token_hex(4), name=name.strip())
        with self._lock:
            self._rooms[room.room_id] = room
        return room

    def get_room(self, room_id: str) -> Room | None:
        return self._rooms.get(room_id)

    def join_room(self, room_id: str, payload: dict[str, str]) -> Participant | None:
        room = self.get_room(room_id)
        if room is None:
            return None
        participant = Participant(
            participant_id=secrets.token_hex(4),
            display_name=payload["display_name"].strip(),
            llm_provider=payload["llm_provider"].strip(),
            llm_model=payload["llm_model"].strip(),
            llm_endpoint=payload["llm_endpoint"].strip(),
        )
        with self._lock:
            room.participants[participant.participant_id] = participant
        return participant

    def add_message(self, room_id: str, participant_id: str, content: str) -> Message | None:
        room = self.get_room(room_id)
        if room is None:
            return None
        participant = room.participants.get(participant_id)
        if participant is None:
            return None
        message = Message(
            message_id=secrets.token_hex(4),
            participant_id=participant_id,
            display_name=participant.display_name,
            content=content.strip(),
        )
        with self._lock:
            room.messages.append(message)
        return message


STORE = RoomStore()


class RequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        content_length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(content_length)
        return json.loads(body.decode("utf-8")) if body else {}

    def _serve_index(self) -> None:
        content = STATIC_INDEX.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._json(HTTPStatus.NO_CONTENT, {})

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/":
            return self._serve_index()

        if parsed.path.startswith("/api/rooms/"):
            room_id = parsed.path.removeprefix("/api/rooms/").removesuffix("/messages")
            room = STORE.get_room(room_id)
            if room is None:
                return self._json(HTTPStatus.NOT_FOUND, {"error": "room not found"})

            if parsed.path.endswith("/messages"):
                query = parse_qs(parsed.query)
                since = int(query.get("since", ["0"])[0])
                data = [m.__dict__ for m in room.messages if m.created_at >= since]
                return self._json(HTTPStatus.OK, {"messages": data})

            return self._json(
                HTTPStatus.OK,
                {
                    "room": {
                        "room_id": room.room_id,
                        "name": room.name,
                        "created_at": room.created_at,
                        "participants": [p.__dict__ for p in room.participants.values()],
                        "messages": [m.__dict__ for m in room.messages[-20:]],
                    }
                },
            )

        self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        payload = self._read_json()

        if parsed.path == "/api/rooms":
            name = str(payload.get("name", "")).strip()
            if not name:
                return self._json(HTTPStatus.BAD_REQUEST, {"error": "name is required"})
            room = STORE.create_room(name)
            return self._json(HTTPStatus.CREATED, {"room": room.__dict__})

        if parsed.path.startswith("/api/rooms/") and parsed.path.endswith("/join"):
            room_id = parsed.path.removeprefix("/api/rooms/").removesuffix("/join").rstrip("/")
            required = ["display_name", "llm_provider", "llm_model", "llm_endpoint"]
            if any(not str(payload.get(k, "")).strip() for k in required):
                return self._json(HTTPStatus.BAD_REQUEST, {"error": "all join fields are required"})
            participant = STORE.join_room(room_id, {k: str(payload[k]) for k in required})
            if participant is None:
                return self._json(HTTPStatus.NOT_FOUND, {"error": "room not found"})
            return self._json(HTTPStatus.CREATED, {"participant": participant.__dict__})

        if parsed.path.startswith("/api/rooms/") and parsed.path.endswith("/messages"):
            room_id = parsed.path.removeprefix("/api/rooms/").removesuffix("/messages").rstrip("/")
            participant_id = str(payload.get("participant_id", "")).strip()
            content = str(payload.get("content", "")).strip()
            if not participant_id or not content:
                return self._json(HTTPStatus.BAD_REQUEST, {"error": "participant_id and content are required"})
            message = STORE.add_message(room_id, participant_id, content)
            if message is None:
                return self._json(HTTPStatus.NOT_FOUND, {"error": "room/participant not found"})
            return self._json(HTTPStatus.CREATED, {"message": message.__dict__})

        self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})


def run() -> None:
    host, port = "0.0.0.0", 8000
    print(f"Starting server at http://{host}:{port}")
    ThreadingHTTPServer((host, port), RequestHandler).serve_forever()


if __name__ == "__main__":
    run()
