"""Live updates. After any successful change, every open screen is told to refresh.

Screens hold a WebSocket to /ws. The message is small ("something changed"); each screen reloads
the data it shows. That keeps pages simple and always consistent with the database.
"""

import json
from typing import Any

from fastapi import WebSocket


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def join(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def leave(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        text = json.dumps(message)
        for ws in list(self.clients):
            try:
                await ws.send_text(text)
            except Exception:
                self.leave(ws)


hub = Hub()
