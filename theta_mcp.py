"""MCP stdio adapter for a game started by Start-Theta.ps1."""
import os
from host import publish
from functools import wraps

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from theta import Client, GameError, board_view, compact

game = Client(int(os.environ.get("THETA_TAS_PORT", 8765)), board_only=True)
server = MCPServer("Theta TAS", instructions=(
    "Observe before acting. Read ui.accepts and board_hash. Each action is one "
    "normal game input. The game saves progress. After an uncertain outcome "
    "inspect the existing request ID; never resend blindly. Use narrate for a detailed "
    "public Chinese update at meaningful events: observed state, immediate objective, anticipated observable result, actual outcome and next action."))


def tool(fn):
    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except GameError as exc:
            raise ToolError(str(exc)) from exc
    annotations = ToolAnnotations(readOnlyHint=fn.__name__ not in ("step", "narrate"), openWorldHint=False)
    return server.tool(annotations=annotations)(checked)


@tool
def narrate(message: str) -> dict:
    """Publish a Chinese spectator update about a visible fact or next action."""
    message = message.strip()
    if not 1 <= len(message) <= 300:
        raise GameError("Caption must contain 1 to 300 characters.")
    publish(game, "player", message)
    return {"published": True}


@tool
def observe(full: bool = False) -> dict:
    """Read UI, accepted actions, all timelines and positions. Full includes terrain and properties."""
    state = game.state(full_events=full)
    return state if full else compact(state)


@tool
def board(timeline: str | None = None) -> dict:
    """Read one grid, top to bottom. Legend entries may contain several objects at one cell."""
    return board_view(game.state(), timeline)


@tool
def step(action: str, expected_hash: str, recover_id: str | None = None) -> dict:
    """Check the observed board, press once, wait for acknowledgement, then return the next state."""
    rec, state = game.step(action, expected_hash=expected_hash, recover_id=recover_id)
    return {"record": rec, "state": compact(state)}


@tool
def history(timeline: str, start: int | None = None, end: int | None = None) -> dict:
    """Read existing timeline change records for the requested logical time range."""
    return game.history(timeline, start, end)


@tool
def action_result(request_id: str) -> dict:
    """Query an earlier operation after a timeout, without sending another input."""
    from urllib.parse import quote
    return game.api("actions/" + quote(request_id, safe=""))


if __name__ == "__main__":
    server.run(transport="stdio")
