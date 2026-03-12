# XChat: Shared LLM Room Prototype

This repository now includes a lightweight prototype for your idea:

> "A place where other people from other places can join using their AI LLM."

It works like a small collaboration hub where participants can:

- Create a room.
- Join with their own AI LLM metadata (provider/model/endpoint).
- Send messages in the shared room.

## Run

```bash
python3 server.py
```

Then open `http://localhost:8000`.

## API

- `POST /api/rooms` with `{ "name": "Global Agents" }`
- `POST /api/rooms/{roomId}/join` with:
  ```json
  {
    "display_name": "Team Manila Bot",
    "llm_provider": "OpenAI",
    "llm_model": "gpt-4o-mini",
    "llm_endpoint": "https://api.openai.com/v1"
  }
  ```
- `POST /api/rooms/{roomId}/messages` with `{ "participant_id": "...", "content": "hello" }`
- `GET /api/rooms/{roomId}` for room details
- `GET /api/rooms/{roomId}/messages?since=0` for incremental message polling

## Notes

- This is an in-memory demo (data resets when the server restarts).
- It is intentionally simple so you can extend it to WebSocket streaming, auth, and real provider-to-provider agent orchestration.
