"""Unit tests for PDF datasheet extraction, datasheets.db FTS5 search, and confirm/reject/correct flow."""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[4]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from eelab.physics.datasheets import (
    DatasheetDB,
    parse_datasheet_pdf,
    query_ds_command,
)

FIXTURE_DIR = ROOT / "tests" / "fixtures" / "datasheets"


class TestDatasheets(unittest.TestCase):
    def test_extract_three_fixture_pdfs(self) -> None:
        lm = parse_datasheet_pdf(FIXTURE_DIR / "LM358.pdf")
        self.assertEqual(lm.part_number, "LM358")
        self.assertEqual(lm.page_count, 3)
        self.assertEqual(lm.package, "SOIC-8")
        self.assertEqual(len(lm.pins), 8)
        self.assertEqual(lm.pins[2].pin_number, 3)
        self.assertEqual(lm.pins[2].name, "IN1+")
        self.assertEqual(lm.pins[2].page, 3)
        self.assertEqual(lm.abs_max["Vcc_max"].value, 32.0)
        self.assertEqual(lm.abs_max["Vcc_max"].page, 2)
        self.assertIn("Vcc", lm.recommended_op)

        ne = parse_datasheet_pdf(FIXTURE_DIR / "NE555.pdf")
        self.assertEqual(ne.part_number, "NE555")
        self.assertEqual(ne.package, "DIP-8")
        self.assertEqual(len(ne.pins), 8)
        self.assertEqual(ne.abs_max["Vcc_max"].value, 18.0)

        q = parse_datasheet_pdf(FIXTURE_DIR / "2N3904.pdf")
        self.assertEqual(q.part_number, "2N3904")
        self.assertEqual(q.package, "TO-92")
        self.assertEqual(len(q.pins), 3)
        self.assertEqual(q.abs_max["Vceo_max"].value, 40.0)
        self.assertEqual(q.abs_max["Ic_max"].value, 0.2)

    def test_index_confirm_reject_correct_and_fts5_search(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "datasheets.db"
            db = DatasheetDB(db_path)
            try:
                ext_lm = db.index_pdf(FIXTURE_DIR / "LM358.pdf")
                ext_ne = db.index_pdf(FIXTURE_DIR / "NE555.pdf")
                ext_q = db.index_pdf(FIXTURE_DIR / "2N3904.pdf")

                # Initially queued for user confirmation
                pending = db.list_pending_extractions()
                self.assertEqual(len(pending), 3)

                # Confirm LM358
                db.confirm_extraction(ext_lm)
                # Correct 2N3904 Vceo_max limit before confirming
                db.correct_extraction(ext_q, limits_override={"Vceo_max": (45.0, "V")})
                # Reject NE555
                db.reject_extraction(ext_ne, reason="Test reject flow")

                self.assertEqual(len(db.list_pending_extractions()), 0)

                # Lookup LM358 returns structured card
                card = db.datasheet_lookup("LM358")
                self.assertIsNotNone(card)
                assert card is not None
                self.assertEqual(card["part_number"], "LM358")
                self.assertEqual(card["page_count"], 3)
                self.assertEqual(card["package"], "SOIC-8")
                self.assertEqual(len(card["pins"]), 8)
                self.assertIn("Vcc_max", card["limits"])

                # Corrected part persists corrected limit
                q_card = db.datasheet_lookup("2N3904")
                self.assertIsNotNone(q_card)
                assert q_card is not None
                self.assertEqual(q_card["limits"]["Vceo_max"]["value"], 45.0)

                # Rejected part is NOT returned by datasheet_lookup
                self.assertIsNone(db.datasheet_lookup("NE555"))

                # Palette query syntax: ?ds LM358 and ?ds LM358 pin 3
                res_card = query_ds_command(db, "?ds LM358")
                self.assertEqual(res_card["kind"], "card")
                self.assertEqual(res_card["part_number"], "LM358")

                res_pin = query_ds_command(db, "?ds LM358 pin 3")
                self.assertEqual(res_pin["kind"], "pin")
                self.assertEqual(res_pin["pin"]["pin_number"], 3)
                self.assertEqual(res_pin["pin"]["name"], "IN1+")
                self.assertEqual(res_pin["pin"]["page"], 3)

                # FTS5 keyword search
                hits = db.search("operational amplifier")
                self.assertTrue(any(h["part_number"] == "LM358" for h in hits))
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
