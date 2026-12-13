"""The calendar feed (see ``calendar_feed``): the learner's private link and the feed itself.

``/calendar/<key>.ics`` is outside ``/api`` so calendar apps, which send no sign-in, reach it; the
key picks the account and runs the request in its data space. Resetting the key ends the old link.
"""

from typing import Any

from fastapi import APIRouter, HTTPException, Response

from . import auth, calendar_feed
from .config import base_settings
from .db import session_scope


def _user_id() -> int:
    """The account the request runs as; 0 is the shared tracker when accounts are off."""
    if base_settings().auth == "off":
        return 0
    user = auth.current_user()
    if user is None or user.id is None:
        raise HTTPException(401, "Sign in to continue.")
    return user.id


def router() -> APIRouter:
    api = APIRouter()

    @api.get("/api/calendar")
    def calendar_info() -> dict[str, Any]:
        return auth.calendar_key_info(_user_id())

    @api.post("/api/calendar/key")
    def new_key() -> dict[str, Any]:
        """A new private feed link, shown this once. An earlier link stops working."""
        key = auth.new_calendar_key(_user_id())
        return {**auth.calendar_key_info(_user_id()), "path": f"/calendar/{key}.ics"}

    @api.delete("/api/calendar/key")
    def revoke_key() -> dict[str, Any]:
        return {"revoked": auth.revoke_calendar_key(_user_id())}

    @api.get("/calendar/{key}.ics", include_in_schema=False)
    def feed(key: str) -> Response:
        owner = auth.calendar_key_owner(key)
        if owner is None:
            raise HTTPException(404, "No calendar at this link. Make a new one in Settings → Calendar.")
        user = auth.get_user(owner) if owner else None
        if owner and user is None:
            raise HTTPException(404, "No calendar at this link.")
        with auth.acting_as(user), session_scope() as s:
            text = calendar_feed.build(s)
        return Response(
            text,
            media_type="text/calendar; charset=utf-8",
            headers={"Content-Disposition": 'inline; filename="learning-tracker.ics"', "Cache-Control": "no-store"},
        )

    return api
