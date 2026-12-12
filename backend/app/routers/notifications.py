from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..database import db_session
from ..deps import get_current_user

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


@router.get("")
def list_notifications(user: dict = Depends(get_current_user)) -> dict:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 40",
            (user["id"],),
        ).fetchall()
        unread = conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
            (user["id"],),
        ).fetchone()[0]

    return {
        "notifications": [
            {
                "id": r["id"],
                "type": r["type"],
                "title": r["title"],
                "message": r["message"],
                "link": r["link"],
                "is_read": bool(r["is_read"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ],
        "unread_count": unread,
    }


@router.post("/{notification_id}/read")
def mark_read(notification_id: int, user: dict = Depends(get_current_user)) -> dict:
    with db_session() as conn:
        row = conn.execute("SELECT id, user_id FROM notifications WHERE id = ?", (notification_id,)).fetchone()
        if not row or row["user_id"] != user["id"]:
            raise HTTPException(status_code=404, detail="Notification not found.")
        conn.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notification_id,))
    return {"ok": True}


@router.post("/read-all")
def mark_all_read(user: dict = Depends(get_current_user)) -> dict:
    with db_session() as conn:
        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user["id"],))
    return {"ok": True}
