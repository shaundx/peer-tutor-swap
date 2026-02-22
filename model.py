"""
Data and business logic layer for the PeerTutor Swap application.

This module encapsulates all persistence and matching functions for
users, offers and matches. It uses SQLite for storage and exposes
functions to create users, authenticate users, insert offers and
automatically match complementary offers.

The functions defined here are deliberately independent of any web
framework so that they can be imported and tested without pulling in
Flask or other dependencies. The Flask application defined in
``app.py`` wraps these functions for the user interface.
"""

from __future__ import annotations

import os
import sqlite3
import json
from datetime import datetime
from typing import List, Optional, Tuple

# Path to the SQLite database file.  This variable may be overridden in
# tests to use a temporary file.  The default location stores the
# database alongside this module.
DATABASE = os.path.join(os.path.dirname(__file__), "app.db")


def get_db() -> sqlite3.Connection:
    """Return a connection to the SQLite database.

    Connections are configured with ``row_factory`` set to return
    ``sqlite3.Row`` objects for convenience when accessing columns by
    name.  Callers are responsible for closing the connection when
    finished.
    """
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Initialise the database schema using ``schema.sql`` in this package."""
    conn = get_db()
    with open(os.path.join(os.path.dirname(__file__), 'schema.sql'), 'r') as f:
        conn.executescript(f.read())
    conn.commit()
    conn.close()


def query_db(query: str, args: tuple = (), one: bool = False) -> List[sqlite3.Row]:
    """Execute a read‑only SQL query and return the results.

    Args:
        query: SQL statement to execute.
        args: Parameters to bind to the SQL statement.
        one: If True, return only the first row (or None). Otherwise
            return all rows.

    Returns:
        A list of sqlite3.Row objects (or a single row when ``one`` is True).
    """
    conn = get_db()
    cur = conn.execute(query, args)
    rv = cur.fetchall()
    cur.close()
    conn.close()
    if one:
        return rv[0] if rv else None  # type: ignore[return-value]
    return rv


def create_user(
    username: str,
    password: str,
    skills_offered: List[str],
    skills_wanted: List[str],
    contact: str = "",
) -> int:
    """Insert a new user record and return its id.

    A contact field is now required to allow users to share their preferred
    communication method (email or mobile).  If no contact is supplied
    explicitly, it defaults to an empty string.  Raises
    ``sqlite3.IntegrityError`` if the username already exists.
    """
    conn = get_db()
    hashed_password = password  # Note: store plain for demo; do not use in production.
    cur = conn.execute(
        "INSERT INTO users (username, password, skills_offered, skills_wanted, contact) VALUES (?, ?, ?, ?, ?)",
        (
            username,
            hashed_password,
            json.dumps(skills_offered),
            json.dumps(skills_wanted),
            contact.strip(),
        ),
    )
    conn.commit()
    uid = cur.lastrowid
    conn.close()
    return uid


def authenticate_user(username: str, password: str) -> Optional[int]:
    """Return the user's id if credentials are correct, otherwise None."""
    row = query_db("SELECT * FROM users WHERE username = ?", (username,), one=True)
    if row and row['password'] == password:
        return row['id']
    return None


def insert_offer(user_id: int, skill_offered: str, skill_wanted: str, hours: int) -> int:
    """Insert a new offer record and return its id."""
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO offers (user_id, skill_offered, skill_wanted, hours, status, created_at) "
        "VALUES (?, ?, ?, ?, 'open', ?)",
        (
            user_id,
            skill_offered.strip().lower(),
            skill_wanted.strip().lower(),
            hours,
            datetime.utcnow().isoformat(),
        ),
    )
    conn.commit()
    oid = cur.lastrowid
    conn.close()
    return oid


def match_offers(new_offer_id: int) -> Optional[Tuple[int, int]]:
    """Attempt to match the specified offer with a complementary open offer.

    The function retrieves the new offer's details, then searches for
    another open offer from a different user where the offered and
    desired skills are the inverse of the new offer.  If a match is
    found, both offers' statuses are updated to 'matched' and an entry
    is inserted into the ``matches`` table.

    Args:
        new_offer_id: ID of the offer to match.

    Returns:
        A tuple containing the IDs of the two matched offers, or None if
        no match was found.
    """
    conn = get_db()
    new_offer = conn.execute("SELECT * FROM offers WHERE id = ?", (new_offer_id,)).fetchone()
    if not new_offer:
        conn.close()
        return None
    complementary = conn.execute(
        "SELECT * FROM offers WHERE status = 'open' AND user_id != ? "
        "AND skill_offered = ? AND skill_wanted = ? ORDER BY id ASC LIMIT 1",
        (new_offer['user_id'], new_offer['skill_wanted'], new_offer['skill_offered']),
    ).fetchone()
    if complementary:
        # Mark both offers as pending. They will remain pending until both parties accept.
        conn.execute(
            "UPDATE offers SET status = 'pending' WHERE id IN (?, ?)",
            (new_offer_id, complementary['id']),
        )
        # Create a match record with acceptance flags set to 0.
        conn.execute(
            "INSERT INTO matches (offer1_id, offer2_id, created_at, accepted1, accepted2, declined) "
            "VALUES (?, ?, ?, 0, 0, 0)",
            (new_offer_id, complementary['id'], datetime.utcnow().isoformat()),
        )
        conn.commit()
        conn.close()
        return (new_offer_id, complementary['id'])
    conn.close()
    return None


def accept_match(match_id: int, user_id: int) -> Optional[str]:
    """Mark the specified match as accepted by the given user.

    If both parties have now accepted the match, the corresponding offers
    will be transitioned from 'pending' to 'matched'.  The function
    returns the contact information for the partner if the match is fully
    confirmed; otherwise it returns None.

    Args:
        match_id: The ID of the match record.
        user_id: The ID of the user performing the acceptance.

    Returns:
        The partner's contact information when the match becomes
        fully accepted, otherwise None.
    """
    conn = get_db()
    # Retrieve match and related offers/users
    match = conn.execute("SELECT * FROM matches WHERE id = ? AND declined = 0", (match_id,)).fetchone()
    if not match:
        conn.close()
        return None
    offer1 = conn.execute("SELECT * FROM offers WHERE id = ?", (match['offer1_id'],)).fetchone()
    offer2 = conn.execute("SELECT * FROM offers WHERE id = ?", (match['offer2_id'],)).fetchone()
    # Determine which side the accepting user is on
    if offer1['user_id'] == user_id:
        # Accepting user is party 1
        if match['accepted1'] == 0:
            conn.execute("UPDATE matches SET accepted1 = 1 WHERE id = ?", (match_id,))
    elif offer2['user_id'] == user_id:
        # Accepting user is party 2
        if match['accepted2'] == 0:
            conn.execute("UPDATE matches SET accepted2 = 1 WHERE id = ?", (match_id,))
    else:
        conn.close()
        return None
    # Fetch updated match
    updated = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    partner_contact: Optional[str] = None
    # If both have accepted, update offers to 'matched'
    if updated['accepted1'] == 1 and updated['accepted2'] == 1 and updated['declined'] == 0:
        conn.execute(
            "UPDATE offers SET status = 'matched' WHERE id IN (?, ?)",
            (match['offer1_id'], match['offer2_id']),
        )
        # Determine partner's contact information
        if offer1['user_id'] == user_id:
            partner = conn.execute(
                "SELECT contact FROM users WHERE id = ?",
                (offer2['user_id'],),
            ).fetchone()
        else:
            partner = conn.execute(
                "SELECT contact FROM users WHERE id = ?",
                (offer1['user_id'],),
            ).fetchone()
        partner_contact = partner['contact'] if partner else None
    conn.commit()
    conn.close()
    return partner_contact


def decline_match(match_id: int, user_id: int) -> None:
    """Decline the specified match on behalf of the given user.

    When a match is declined by either party the record is marked as
    declined and both associated offers are reset back to 'open' so
    they can be matched again with other partners.

    Args:
        match_id: The ID of the match record to decline.
        user_id: The ID of the user performing the decline (unused but
            kept for API symmetry).
    """
    conn = get_db()
    match = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    if not match:
        conn.close()
        return
    # Mark declined
    conn.execute("UPDATE matches SET declined = 1 WHERE id = ?", (match_id,))
    # Reset both offers to 'open'
    conn.execute(
        "UPDATE offers SET status = 'open' WHERE id IN (?, ?)",
        (match['offer1_id'], match['offer2_id']),
    )
    conn.commit()
    conn.close()


def get_matches_for_user(user_id: int) -> List[sqlite3.Row]:
    """Return all match records where the user is involved.

    This function performs a join across the ``matches`` table and
    associated offers and users to return rich match information
    including which skills are offered/wanted, who the tutors are,
    their contact details, and acceptance flags.  Matches marked
    as declined are excluded from the results.

    Args:
        user_id: The ID of the user whose matches should be returned.

    Returns:
        A list of sqlite3.Row objects.  Each row contains:

        ``match_id``         – ID of the match record.
        ``created_at``       – Timestamp when the match was created.
        ``accepted1``        – Whether the first party has accepted (0/1).
        ``accepted2``        – Whether the second party has accepted (0/1).
        ``declined``         – Whether the match has been declined (0/1).
        ``offer1_id``        – ID of the first offer.
        ``a1_skill_offered`` – Skill offered by the first offer.
        ``a1_skill_wanted``  – Skill wanted by the first offer.
        ``tutor1``           – Username of the first offer's creator.
        ``contact1``         – Contact detail of the first offer's creator.
        ``offer2_id``        – ID of the second offer.
        ``a2_skill_offered`` – Skill offered by the second offer.
        ``a2_skill_wanted``  – Skill wanted by the second offer.
        ``tutor2``           – Username of the second offer's creator.
        ``contact2``         – Contact detail of the second offer's creator.
    """
    return query_db(
        """
        SELECT
            m.id AS match_id,
            m.created_at,
            m.accepted1,
            m.accepted2,
            m.declined,
            a1.id AS offer1_id,
            a1.skill_offered AS a1_skill_offered,
            a1.skill_wanted AS a1_skill_wanted,
            u1.username AS tutor1,
            u1.contact AS contact1,
            a2.id AS offer2_id,
            a2.skill_offered AS a2_skill_offered,
            a2.skill_wanted AS a2_skill_wanted,
            u2.username AS tutor2,
            u2.contact AS contact2
        FROM matches m
        JOIN offers a1 ON m.offer1_id = a1.id
        JOIN offers a2 ON m.offer2_id = a2.id
        JOIN users u1 ON a1.user_id = u1.id
        JOIN users u2 ON a2.user_id = u2.id
        WHERE (a1.user_id = ? OR a2.user_id = ?) AND m.declined = 0
        ORDER BY m.id DESC
        """,
        (user_id, user_id),
    )


def get_user_by_id(user_id: int) -> Optional[sqlite3.Row]:
    """Return a user row by its ID."""
    return query_db("SELECT * FROM users WHERE id = ?", (user_id,), one=True)


def get_offers_for_user(user_id: int) -> List[sqlite3.Row]:
    """Return all offers created by the specified user."""
    return query_db("SELECT * FROM offers WHERE user_id = ? ORDER BY id DESC", (user_id,))