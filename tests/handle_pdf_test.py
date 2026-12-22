"""
Modul handle_pdf_test
"""

import os
from pathlib import Path
import unittest
import locale
from decimal import Decimal
from datetime import datetime
from types import SimpleNamespace
import numpy as np
import src.handle_pdf as handle_pdf
from src.excel_content import ExcelContent

# Tabellenblatt 3 (Index) "Rechnung div. Steuern" in TestRechnung.xlsx
POSITIONS_DIV_STEUERN_EXPECTED = np.array(
    [
        ["Pos.", "Datum", "Tätigkeit", "Anzahl", "Typ", "Preis", "Summe", "Steuer"],
        [
            "1",
            "01.01.2024",
            "WhatsApp wg. Netzteil für USB-Server",
            "1",
            "10 Min.",
            "22,00 €",
            "22,00 €",
            "1",
        ],
        [
            "2",
            "02.01.2024",
            "Telefonat wg. KVSiServer (steht in der Doku)",
            "1",
            "10 Min.",
            "22,00 €",
            "22,00 €",
            "1",
        ],
        ["3", "03.01.2024", "Taxifahrt", "1", "Stk.", "55,00 €", "55,00 €", "2"],
        [
            "4",
            "03.01.2024",
            "Bewerbungsgespräch mit Frau A und B",
            "2",
            "h",
            "75,00 €",
            "150,00 €",
            "1",
        ],
        [
            "5",
            "04.01.2024",
            "Email wg. Herrn R Anmeldung im AWS (hat versucht sich anzumelden mehr als 120 Tage vor Beginn der Reha, \
steht in der Logdatei im W2k19-fs)",
            "1",
            "10 Min.",
            "22,00 €",
            "22,00 €",
            "1",
        ],
        [
            "6",
            "05.01.2024",
            "Anmeldung im AWS von Patienten mit falscher MassnahmeID verbessert. Gemäß Email Fr. S.",
            "1",
            "h",
            "75,00 €",
            "75,00 €",
            "1",
        ],
        [
            "7",
            "11.01.2024",
            "Änderung Rehaziele im AWS und KVS-React gemäß Besprechung mit Frau S vom 01.12.2023",
            "7",
            "h",
            "75,00 €",
            "525,00 €",
            "1",
        ],
        ["8", "11.01.2024", "TÜV", "1", "Stk.", "130,00 €", "130,00 €", "3"],
        [
            "9",
            "17.01.2024",
            "Prüfung der Anmeldungen im AWS nach Email vom 17.01.2024 von Hrn. F",
            "1",
            "h",
            "75,00 €",
            "75,00 €",
            "1",
        ],
        ["10", "18.01.2024", "Schulung VHS Kurs", "2", "h", "75,00 €", "150,00 €", "4"],
        ["11", "", "Anfahrt dazu per Taxi", "1", "Stk.", "96,00 €", "96,00 €", "2"],
        [
            "12",
            "18.01.2024",
            "Programmiertätigkeiten",
            "5",
            "AW",
            "22,00 €",
            "110,00 €",
            "1",
        ],
    ]
)


class TestHandlePdf(unittest.TestCase):
    """
    Test Class for handling pdf
    """

    def setUp(self) -> None:
        self.pdf = handle_pdf.Pdf()
        return super().setUp()

    def test_get_invoice_positions_div_steuern(self):
        """
        Positionen aus Tabellenblatt 3 (mit Steuer-Spalte) müssen im
        Rückgabewert dieselben Daten wie in der Tabelle enthalten
        Die Daten stammen aus der festen Testdatei testdaten_steuern.xlsx.
        """
        xlsx = ExcelContent(
            os.path.join(os.path.dirname(__file__), "testdaten_steuern.xlsx"), "."
        )
        xlsx.read_sheet(3)
        positions = xlsx.get_invoice_positions()
        value = self.pdf.get_invoice_positions(positions)
        self.assertEqual(
            value["daten"].tolist(),
            POSITIONS_DIV_STEUERN_EXPECTED.tolist(),
            "should be equal",
        )
        self.assertEqual(
            value["maxlengths"], [4, 10, 138, 6, 7, 8, 8, 6], "should be equal"
        )

    def test_logo_rect_wide_logo_limited_by_width(self):
        """breites Logo: Breite der Box ausgefüllt, Seitenverhältnis bleibt"""
        box = (26, 25.5, 105, 32.6)
        x, y, w, h = self.pdf._logo_rect((400, 100), box, "L")
        self.assertAlmostEqual(w, 105)
        self.assertAlmostEqual(h, 26.25)
        self.assertAlmostEqual(x, 26)
        self.assertAlmostEqual(y, 25.5)

    def test_logo_rect_high_logo_limited_by_height(self):
        """hohes Logo: Höhe der Box ausgefüllt"""
        box = (26, 25.5, 105, 32.6)
        x, y, w, h = self.pdf._logo_rect((100, 200), box, "L")
        self.assertAlmostEqual(h, 32.6)
        self.assertAlmostEqual(w, 16.3)
        self.assertAlmostEqual(x, 26)

    def test_print_logo_legacy_fills_box(self):
        """A: Verhalten bis 0.27.3, Logo füllt die Box 27, 30, 20, 20 (auch vergrößert)"""
        from unittest.mock import MagicMock
        from PIL import Image
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            fn = os.path.join(tmp, "logo.jpg")
            Image.new("RGB", (20, 10)).save(fn)
            self.pdf.add_page()
            self.pdf.start_section = MagicMock()
            self.pdf.image = MagicMock()
            self.pdf.print_logo(fn, "A")
        args, kwargs = self.pdf.image.call_args
        self.assertEqual(args, (fn, 27, 30, 20, 20))
        self.assertTrue(kwargs["keep_aspect_ratio"])

    def test_logo_placement_legacy_fills_legacy_box_centered(self):
        """A: Logo füllt die Box 27, 30, 20, 20 (zentriert), Seitenverhältnis bleibt"""
        x, y, w, h = handle_pdf.logo_placement((200, 100), "A")
        self.assertAlmostEqual((w, h), (20, 10))
        self.assertAlmostEqual(x, 27)
        self.assertAlmostEqual(y, 30 + 5)

    def test_logo_placement_other_uses_logo_rect(self):
        """L/C/R: wie _logo_rect mit der natürlichen Größe bei 96 DPI"""
        px = (96, 96)  # 25.4 mm x 25.4 mm
        x, y, w, h = handle_pdf.logo_placement(px, "R")
        self.assertAlmostEqual(w, 25.4)
        self.assertAlmostEqual(x, 26 + 105 - 25.4)
        self.assertAlmostEqual(y, 25.5)

    def test_logo_rect_small_logo_not_enlarged(self):
        """kleines Logo (in mm) wird nicht vergrößert, nur platziert"""
        box = (26, 25.5, 105, 32.6)
        x, y, w, h = self.pdf._logo_rect((40, 10), box, "L")
        self.assertAlmostEqual((x, y, w, h), (26, 25.5, 40, 10))
        x, _, _, _ = self.pdf._logo_rect((40, 10), box, "C")
        self.assertAlmostEqual(x, 26 + (105 - 40) / 2)
        x, _, _, _ = self.pdf._logo_rect((40, 10), box, "R")
        self.assertAlmostEqual(x, 26 + 105 - 40)

    def test_logo_rect_align_center_and_right(self):
        """mittig und rechtsbündig verschieben x"""
        box = (26, 25.5, 105, 32.6)
        x_c, _, w, _ = self.pdf._logo_rect((100, 200), box, "C")
        x_r, _, _, _ = self.pdf._logo_rect((100, 200), box, "R")
        self.assertAlmostEqual(x_c, 26 + (105 - w) / 2)
        self.assertAlmostEqual(x_r, 26 + 105 - w)

    def test_logo_rect_invalid_align(self):
        """ungültige Ausrichtung ist ein Fehler"""
        with self.assertRaises(ValueError):
            self.pdf._logo_rect((100, 100), (0, 0, 10, 10), "X")

    def test_get_bezug_text_without_storno(self):
        """ohne Storno: Rechnungsnummer vom Datum"""
        self.pdf.invoice = SimpleNamespace(storno=None)
        retval = self.pdf._get_bezug_text(
            {"Rechnungs-Nr:": "R-002"}, datetime(2024, 2, 4)
        )
        self.assertEqual(retval, "Rechnungs-Nr: R-002 vom 04.02.2024", "should be equal")

    def test_get_bezug_text_with_storno(self):
        """mit Storno: Text, Nummer und Datum, dazu die stornierte Rechnung"""
        self.pdf.invoice = SimpleNamespace(
            storno=["Gutschrift", 381, "R-001", "01.02.2024"]
        )
        retval = self.pdf._get_bezug_text({"Nr.:": "G-001"}, datetime(2024, 2, 4))
        self.assertEqual(
            retval,
            "Gutschrift G-001 vom 04.02.2024 zu Nr.: R-001 vom 01.02.2024",
            "should be equal",
        )

    def _sums(self, brutto):
        return [("netto:", brutto), ("USt.:", 0), ("Bruttobetrag:", brutto)]

    def _numeric_locale_c(self):
        """Zahlenformat auf 'C' zurücksetzen (Währungsformat bleibt deutsch)"""
        old = locale.setlocale(locale.LC_NUMERIC)
        locale.setlocale(locale.LC_NUMERIC, "C")
        self.addCleanup(locale.setlocale, locale.LC_NUMERIC, old)

    def _invoice_for_girocode(self, create_girocode, storno, brutto=Decimal("10.00")):
        return SimpleNamespace(
            management=SimpleNamespace(create_girocode=create_girocode),
            storno=storno,
            sums=self._sums(brutto),
        )

    def test_brutto_amount(self):
        """der Bruttobetrag kommt als Zahl aus den Summen, nicht aus dem Text"""
        for brutto in (Decimal("144.84"), Decimal("0.00"), Decimal("-12.50"), 1149.86):
            self.pdf.invoice = self._invoice_for_girocode(True, None, brutto)
            self.assertEqual(self.pdf._brutto_amount(), float(brutto), str(brutto))

    def test_needs_girocode(self):
        """GiroCode nur bei Einstellung, positivem Betrag und ohne Gutschrift (381)"""
        self.pdf.invoice = self._invoice_for_girocode(True, None)
        self.assertTrue(self.pdf._needs_girocode(), "should be True")
        self.pdf.invoice = self._invoice_for_girocode(True, None, Decimal("0.00"))
        self.assertFalse(self.pdf._needs_girocode(), "should be False")
        self.pdf.invoice = self._invoice_for_girocode(True, None, Decimal("-5.00"))
        self.assertFalse(self.pdf._needs_girocode(), "should be False")
        self.pdf.invoice = self._invoice_for_girocode(False, None)
        self.assertFalse(self.pdf._needs_girocode(), "should be False")

    def test_needs_girocode_with_storno(self):
        """bei Gutschrift (381) kein GiroCode, bei Korrekturrechnung (384) schon"""
        self.pdf.invoice = self._invoice_for_girocode(
            True, ["Gutschrift", 381, "R-001", "01.02.2024"]
        )
        self.assertFalse(self.pdf._needs_girocode(), "should be False")
        self.pdf.invoice = self._invoice_for_girocode(
            True, ["Korrekturrechnung", 384, "R-001", "01.02.2024"]
        )
        self.assertTrue(self.pdf._needs_girocode(), "should be True")

    def test_needs_girocode_independent_of_numeric_locale(self):
        """unabhängig vom Zahlenformat des Prozesses (Fehler could not convert '144,84')"""
        self._numeric_locale_c()
        self.pdf.invoice = self._invoice_for_girocode(True, None, Decimal("144.84"))
        self.assertTrue(self.pdf._needs_girocode(), "should be True")

    def _invoice_for_abspann(self, storno, brutto=Decimal("10.00")):
        return SimpleNamespace(
            management=SimpleNamespace(abspann="Mit Gruß\nFirma"),
            supplier=SimpleNamespace(name="Firma"),
            storno=storno,
            sums=self._sums(brutto),
        )

    def test_get_abspann_text(self):
        """positiver Betrag ohne Storno: mit Überweisungsaufforderung"""
        self.pdf.invoice = self._invoice_for_abspann(None)
        retval = self.pdf._get_abspann_text("10,00 €", datetime(2024, 2, 4))
        self.assertEqual(
            retval,
            "Bitte überweisen Sie den Betrag von 10,00 € bis zum 04.02.2024 auf "
            "u.a. Konto.\n\nMit Gruß\nFirma",
            "should be equal",
        )

    def test_get_abspann_text_not_positive(self):
        """Betrag nicht positiv: nur der Abspann"""
        for brutto in (Decimal("0.00"), Decimal("-10.00")):
            self.pdf.invoice = self._invoice_for_abspann(None, brutto)
            retval = self.pdf._get_abspann_text("0,00 €", datetime(2024, 2, 4))
            self.assertEqual(retval, "Mit Gruß\nFirma", "should be equal")

    def test_get_abspann_text_with_storno(self):
        """Gutschrift (381): keine Überweisungsaufforderung, Korrektur (384) schon"""
        self.pdf.invoice = self._invoice_for_abspann(
            ["Gutschrift", 381, "R-001", "01.02.2024"]
        )
        retval = self.pdf._get_abspann_text("10,00 €", datetime(2024, 2, 4))
        self.assertEqual(retval, "Mit Gruß\nFirma", "should be equal")
        self.pdf.invoice = self._invoice_for_abspann(
            ["Korrekturrechnung", 384, "R-001", "01.02.2024"]
        )
        retval = self.pdf._get_abspann_text("10,00 €", datetime(2024, 2, 4))
        self.assertTrue(retval.startswith("Bitte überweisen Sie"), "should be True")

    def test_get_abspann_text_independent_of_numeric_locale(self):
        """unabhängig vom Zahlenformat des Prozesses"""
        self._numeric_locale_c()
        self.pdf.invoice = self._invoice_for_abspann(None, Decimal("144.84"))
        retval = self.pdf._get_abspann_text("144,84 €", datetime(2024, 2, 4))
        self.assertTrue(retval.startswith("Bitte überweisen Sie"), "should be True")
        self.assertIn("144,84 €", retval, "amount is shown as formatted text")

    def test_tax_values_to_print(self):
        """Zeilen mit Nettosumme != 0 werden gedruckt, auch negative (Gutschrift)"""
        tax_values = {
            1: [0.19, -100, -19.0],
            2: [0.07, 50, 3.5],
            3: [0, -30, "Durchlaufender Posten"],
            4: [0, 0, "Nichts"],
            5: [0.19, 0, 0.0],
        }
        self.assertEqual(
            [key for key, _ in self.pdf._tax_values_to_print(tax_values)],
            [1, 2, 3],
            "should be equal",
        )

    def test_tax_values_to_print_empty(self):
        """nichts zu drucken: leere Liste"""
        self.assertEqual(self.pdf._tax_values_to_print({}), [], "should be equal")
        self.assertEqual(
            self.pdf._tax_values_to_print({1: [0.19, 0, 0.0]}), [], "should be equal"
        )

    def test_uniquify(self):
        """
        Check whether uniquify counts up filename if file already exists
        """
        fn = "testUniquify.pdf"
        expected = "testUniquify (1).pdf"
        try:
            Path(fn).touch()
        except OSError:
            pass
        retval = self.pdf.uniquify(fn)
        self.assertEqual(retval, expected, "should be equal")
        try:
            os.remove(fn)
        except OSError:
            pass

    def test_uniquify_appendix(self):
        """
        Check whether uniquify counts up filename if file already exists
        """
        fn = "testUniquify.pdf"
        expected = "testUniquify_E.pdf"
        try:
            Path(fn).touch()
        except OSError:
            pass
        retval = self.pdf.uniquify(fn, "_E")
        self.assertEqual(retval, expected, "should be equal")
        try:
            os.remove(fn)
        except OSError:
            pass

    def test_uniquify_appendix_with_already_existant_appendix(self):
        """
        Check whether uniquify counts up filename if file already exists
        without appending already existant appendix
        """
        fn = "testUniquify_E.pdf"
        expected = "testUniquify_E (1).pdf"
        try:
            Path(fn).touch()
        except OSError:
            pass
        retval = self.pdf.uniquify(fn, "_E")
        self.assertEqual(retval, expected, "should be equal")
        try:
            os.remove(fn)
        except OSError:
            pass


class TestHeaderCompanyName(unittest.TestCase):
    """the company name in the header is hidden if it is part of the logo"""

    def _make_pdf(self, show_title: bool, pages: int = 2):
        pdf = handle_pdf.PDF()
        pdf.show_title = show_title
        pdf.set_title("Musterfirma GmbH")
        pdf.set_font("helvetica", size=10)
        for _ in range(pages):
            pdf.add_page()
            pdf.cell(0, 5, "Inhalt")
        return pdf

    def _text_and_y(self, pdf):
        from io import BytesIO
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(bytes(pdf.output())))
        texts = [page.extract_text() for page in reader.pages]
        return texts

    def test_title_shown_by_default(self):
        texts = self._text_and_y(self._make_pdf(True))
        for text in texts:
            self.assertIn("Musterfirma GmbH", text, "should be on every page")

    def test_title_hidden_when_name_is_in_logo(self):
        texts = self._text_and_y(self._make_pdf(False))
        self.assertEqual(len(texts), 2, "should be equal")
        for text in texts:
            self.assertNotIn("Musterfirma GmbH", text, "should be hidden")
            self.assertIn("Inhalt", text, "content must stay")

    def test_same_start_of_content_with_and_without_title(self):
        """the content starts at the same y position"""
        shown = self._make_pdf(True, 1)
        hidden = self._make_pdf(False, 1)
        self.assertAlmostEqual(shown.get_y(), hidden.get_y(), msg="same position")

    def test_pdf_class_default_shows_title(self):
        self.assertTrue(handle_pdf.PDF().show_title, "should be equal")


# if __name__ == "__main__":
#     unittest.main()
