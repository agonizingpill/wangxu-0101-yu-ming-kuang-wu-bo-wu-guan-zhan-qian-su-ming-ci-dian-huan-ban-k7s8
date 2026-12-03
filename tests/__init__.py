"""Isolated seeded catalogue per test, exercised through the same command dispatcher."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app import seed
from runtime.dispatch import invoke
from runtime.errors import BusinessError
from runtime.storage import transaction


class GalleryTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="jade-gallery-")
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "gallery.sqlite3"
        seed(self.path)

    def command(self, command, body=None, role="admin", key=None):
        return invoke(command, {} if body is None else body, role, self.path, key)

    def rejected(self, command, body, *, role="admin", code=None, status=409):
        with self.assertRaises(BusinessError) as caught:
            self.command(command, body, role)
        self.assertEqual(caught.exception.status, status)
        if code:
            self.assertEqual(caught.exception.code, code)
        return str(caught.exception)

    def draft(self, code="GLOSS-D2"):
        return self.command("open-glossary", {
            "edition": code, "title": "Winter cabinet wording", "predecessor": "GLOSS-01",
        })

    def alias(self, name, mineral="MIN-FLUORITE", edition="GLOSS-D2", **scope):
        claim = {"edition": edition, "alias": name, "mineral": mineral, **scope}
        self.command("propose-alias", {
            **claim, "source_ref": "SOURCE-W1", "wording_note": "Regional accession glossary recorded",
        }, "operator")
        return claim

    def review(self, claim, decision="accepted"):
        return self.command("review-alias", {
            **claim, "decision": decision, "review_note": "Museum label approval",
        })

    def sign(self, code="GLOSS-D2", key="A"):
        check = self.command("check-handover", {"edition": code})
        return self.command("sign-handover", {
            "edition": code, "expected_current": "GLOSS-01", "seal_ref": f"SEAL-{key}2",
            "label_check": f"LABEL-{key}2", "preview_digest": check["preview_digest"],
        })

    def move(self, *, key="MOVE-Q1", accession="JG-F01", origin="CAB-A12", destination="CAB-A20", receipt="TICKET-R1"):
        body = {"move": key, "accession": accession, "from_cabinet": origin,
                "to_cabinet": destination, "receipt": receipt}
        self.command("start-move", body, "operator")
        return body

    def place(self, move, *, action="place", store=False):
        return self.command("check-move", {
            "move": move["move"], "receipt": move["receipt"], "decision": action,
            "note": "Seal inspected at collection desk", "return_to_storage": store,
        })

    def count(self, table):
        allowed = {"label_lookups", "lookup_hits", "visitor_referrals", "catalog_changes"}
        if table not in allowed:
            raise ValueError("Fixture count only supports known audit tables")
        with transaction(self.path, write=False) as conn:
            return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
