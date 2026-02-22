"""
Unit tests for the PeerTutor Swap matching algorithm using Python's
``unittest`` framework. These tests verify that complementary offers
between distinct users are matched correctly, that self‑matching is
prevented, that matching is case insensitive and that the earliest
open offer is used when multiple matches are possible.
"""

import os
import tempfile
import unittest

# Import from the model layer rather than the Flask app to avoid requiring Flask.
from peertutor_swap_app.model import (
    init_db,
    create_user,
    insert_offer,
    match_offers,
    query_db,
)

from peertutor_swap_app import model  # Needed to override DATABASE during tests


class MatchingTestCase(unittest.TestCase):
    """Test suite for matching logic in the PeerTutor Swap app."""

    def setUp(self) -> None:
        """Create a temporary database and push an app context."""
        # Create temporary file for SQLite database
        self.db_fd, self.db_path = tempfile.mkstemp()
        # Override DATABASE path in app module
        # Override the database path in the model so that test runs in isolation
        model.DATABASE = self.db_path  # type: ignore
        init_db()

    def tearDown(self) -> None:
        """Remove the temporary database and pop the app context."""
        os.close(self.db_fd)
        os.unlink(self.db_path)

    def test_match_success(self) -> None:
        """Complementary offers from different users should be matched."""
        user1 = create_user("alice", "pass", ["math"], ["history"])
        user2 = create_user("bob", "pass", ["history"], ["math"])
        offer1 = insert_offer(user1, "math", "history", 2)
        # First offer should not match anything
        self.assertIsNone(match_offers(offer1))
        offer2 = insert_offer(user2, "history", "math", 2)
        match = match_offers(offer2)
        self.assertIsNotNone(match)
        offer_a, offer_b = match  # type: ignore
        self.assertEqual({offer_a, offer_b}, {offer1, offer2})
        # Verify statuses are now pending (not matched until accepted)
        rows = query_db("SELECT status FROM offers WHERE id IN (?, ?)", (offer1, offer2))
        for row in rows:
            self.assertEqual(row['status'], 'pending')

    def test_no_self_match(self) -> None:
        """Offers by the same user should not match with each other."""
        user = create_user("charlie", "pass", ["math", "history"], ["math", "history"])
        o1 = insert_offer(user, "math", "history", 1)
        o2 = insert_offer(user, "history", "math", 1)
        self.assertIsNone(match_offers(o2))
        rows = query_db("SELECT status FROM offers WHERE id IN (?, ?)", (o1, o2))
        for row in rows:
            self.assertEqual(row['status'], 'open')

    def test_case_insensitivity(self) -> None:
        """Skills should be matched case-insensitively."""
        u1 = create_user("dan", "pass", ["Math"], ["History"])
        u2 = create_user("emma", "pass", ["history"], ["math"])
        o1 = insert_offer(u1, "Math", "History", 1)
        self.assertIsNone(match_offers(o1))
        o2 = insert_offer(u2, "HISTORY", "MATH", 1)
        match = match_offers(o2)
        self.assertIsNotNone(match)
        self.assertEqual(set(match), {o1, o2})  # type: ignore
        # After matching, both offers should be pending
        statuses = query_db("SELECT id, status FROM offers WHERE id IN (?, ?)", (o1, o2))
        for row in statuses:
            self.assertEqual(row['status'], 'pending')

    def test_multiple_matches_first_in_order(self) -> None:
        """When multiple open offers exist, the earliest should match first."""
        u1 = create_user("anna", "pass", ["math"], ["history"])
        u2 = create_user("bella", "pass", ["math"], ["history"])
        u3 = create_user("carl", "pass", ["history"], ["math"])
        o1 = insert_offer(u1, "math", "history", 2)
        self.assertIsNone(match_offers(o1))
        o2 = insert_offer(u2, "math", "history", 2)
        self.assertIsNone(match_offers(o2))
        o3 = insert_offer(u3, "history", "math", 2)
        match = match_offers(o3)
        self.assertIsNotNone(match)
        self.assertEqual(set(match), {o1, o3})  # type: ignore
        status_o2 = query_db("SELECT status FROM offers WHERE id = ?", (o2,), one=True)
        self.assertEqual(status_o2['status'], 'open')
        # Matched offers should be pending
        matched_statuses = query_db("SELECT status FROM offers WHERE id IN (?, ?)", (o1, o3))
        for row in matched_statuses:
            self.assertEqual(row['status'], 'pending')


if __name__ == '__main__':
    unittest.main()