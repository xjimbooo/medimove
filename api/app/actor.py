"""Who is acting. No login in v1: the web app sends the role and name picked in its role switcher.

Every write endpoint declares which roles may use it, so a nurse can't receive deliveries even
though there are no passwords yet. Real login replaces the headers later; the checks stay.
"""

from collections.abc import Callable

from fastapi import Header, HTTPException

from app.ledger import Actor
from app.models import ROLES

LABEL = {"storekeeper": "Storekeeper", "nurse": "Nurse", "runner": "Runner", "supervisor": "Supervisor", "admin": "Admin"}


def current_actor(
    x_actor_role: str | None = Header(default=None),
    x_actor_name: str | None = Header(default=None),
) -> Actor:
    if not x_actor_role or not x_actor_name:
        raise HTTPException(400, "Say who is acting: pick a role in the top bar.")
    if x_actor_role not in ROLES or x_actor_role == "system":
        raise HTTPException(400, f"Unknown role: {x_actor_role}")
    return Actor(x_actor_role, x_actor_name.strip()[:80])


def require(*roles: str, to: str) -> Callable[..., Actor]:
    """Dependency: the acting role must be one of roles. `to` completes "Only ... can <to>"."""

    allowed = ", ".join(LABEL[r] for r in roles)

    def check(x_actor_role: str | None = Header(default=None), x_actor_name: str | None = Header(default=None)) -> Actor:
        actor = current_actor(x_actor_role, x_actor_name)
        if actor.role not in roles:
            raise HTTPException(403, f"{LABEL[actor.role]}s can't {to}. Switch role to: {allowed}.")
        return actor

    return check
