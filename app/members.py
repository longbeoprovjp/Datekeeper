"""Family members and tags."""

from contextlib import closing
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.store import db


router = APIRouter()

# ---------- family members & tags ----------


def clean_tag(tag):
    tag = (tag or "").strip()[:40]
    return tag or None


def check_member(c, member_id):
    if member_id is None:
        return None
    if not c.execute("SELECT 1 FROM members WHERE id=?", (member_id,)).fetchone():
        raise HTTPException(400, "Unknown family member")
    return member_id


class MemberIn(BaseModel):
    name: str


@router.get("/api/members")
def list_members():
    with closing(db()) as c:
        return [dict(r) for r in c.execute("SELECT id,name FROM members ORDER BY name COLLATE NOCASE")]


@router.post("/api/members")
def add_member(m: MemberIn):
    name = m.name.strip()[:40]
    if not name:
        raise HTTPException(400, "Name is required")
    with closing(db()) as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM members WHERE name=? COLLATE NOCASE", (name,)).fetchone():
            raise HTTPException(400, "That name already exists")
        cur = c.execute("INSERT INTO members (name) VALUES (?)", (name,))
        c.commit()
    return {"id": cur.lastrowid, "name": name}


@router.delete("/api/members/{member_id}")
def delete_member(member_id: int):
    # their events and feeds are kept and become "Everyone"
    with closing(db()) as c:
        c.execute("UPDATE local_events SET member_id=NULL WHERE member_id=?", (member_id,))
        c.execute("UPDATE sources SET member_id=NULL WHERE member_id=?", (member_id,))
        c.execute("UPDATE foods SET member_id=NULL WHERE member_id=?", (member_id,))
        c.execute("DELETE FROM members WHERE id=?", (member_id,))
        c.commit()
    return {"ok": True}


@router.patch("/api/members/{member_id}")
def rename_member(member_id: int, m: MemberIn):
    name = m.name.strip()[:40]
    if not name:
        raise HTTPException(400, "Name is required")
    with closing(db()) as c:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM members WHERE id=?", (member_id,)).fetchone():
            raise HTTPException(404, "no such account")
        if c.execute(
            "SELECT 1 FROM members WHERE name=? COLLATE NOCASE AND id<>?", (name, member_id)
        ).fetchone():
            raise HTTPException(400, "That name already exists")
        c.execute("UPDATE members SET name=? WHERE id=?", (name, member_id))
        c.commit()
    return {"id": member_id, "name": name}


@router.get("/api/tags")
def list_tags(scope: Optional[str] = None):
    """All tags, or with scope=local only the tags on events you added yourself."""
    sql = "SELECT tag FROM local_events WHERE tag IS NOT NULL"
    if scope != "local":
        sql += " UNION SELECT tag FROM sources WHERE tag IS NOT NULL"
    with closing(db()) as c:
        rows = c.execute(sql).fetchall()
    unique = {}
    for r in rows:  # "Health" and "health" count as one tag
        unique.setdefault(r[0].casefold(), r[0])
    return sorted(unique.values(), key=str.casefold)


def _visible(item_member, item_tag, member, tag):
    """Everyone-items (no member) always show; a chosen member only hides other members' items."""
    if member is not None and item_member is not None and item_member != member:
        return False
    if tag and (item_tag or "").casefold() != tag.casefold():
        return False
    return True
