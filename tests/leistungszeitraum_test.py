"""
Tests für den optionalen Leistungszeitraum aus dem Excel-Blatt
"""

from datetime import date, datetime
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

import src.handle_pdf as handle_pdf
import src.handle_zugferd as handle_zugferd
from src.excel_content import ExcelContent
from src.invoice_collection import InvoiceCollection
from src.oberflaeche_excelsteuerung import OberflaecheExcelSteuerung
from src.stammdaten import STAMMDATEN
from src.steuerung import Steuerung

VON = datetime(2024, 1, 1)
BIS = datetime(2024, 1, 31)
STAMMDATEN_FIRMA = {
    "Betriebsbezeichnung": "Muster GmbH",
    "Ansprechpartner": "Max Mustermann",
    "Strasse": "Musterstr.",
    "Hausnummer": "1",
    "PLZ": "12345",
    "Ort": "Musterstadt",
    "Bundesland": "Baden-Württemberg",
    "Name": "Max Mustermann",
    "Steuernummer": "12345/12345",
    "Finanzamt": "Musterstadt",
    "Zahlungsziel": "14",
    "Steuersatz": "19",
    "Kontoinhaber": "Max Mustermann",
    "IBAN": "DE02120300000000202051",
    "BIC": "BYLADEM1001",
}


class TestGetLeistungszeitraum(TestCase):
    """Lesen aus dem Excel-Blatt"""

    def setUp(self) -> None:
        self.xlsx = ExcelContent("TestRechnung.xlsx", ".")

    def _sheet(self, von, bis) -> None:
        """Blatt mit nur der Zeile Leistungszeitraum"""
        self.xlsx.daten = pd.DataFrame(
            [["Leistungszeitraum:", von, bis]], columns=["A", "B", "C"], dtype=object
        )

    def test_from_sheet(self):
        """Beginn und Ende stehen rechts neben 'Leistungszeitraum:'"""
        for fn in ("TestRechnung.xlsx", "TestRechnung.ods"):
            content = ExcelContent(fn, ".")
            content.read_sheet("Rechnung2")
            self.assertEqual(content.get_leistungszeitraum(), [VON, BIS], fn)

    def test_row_is_optional(self):
        """ohne die Zeile: None"""
        self.xlsx.read_sheet("Rechnung div. Steuern")
        self.assertIsNone(self.xlsx.get_leistungszeitraum())

    def test_without_data(self):
        """ohne gelesenes Blatt: None"""
        self.assertIsNone(self.xlsx.get_leistungszeitraum())

    def test_both_empty(self):
        """Zeile ohne Daten: None"""
        for empty in (float("nan"), None, "  "):
            self._sheet(empty, empty)
            self.assertIsNone(self.xlsx.get_leistungszeitraum(), repr(empty))

    def test_label_in_last_column(self):
        """keine Spalten rechts vom Text: None"""
        self.xlsx.daten = pd.DataFrame([["Leistungszeitraum:"]], columns=["A"])
        self.assertIsNone(self.xlsx.get_leistungszeitraum())

    def test_german_date_as_text(self):
        """Datum als Text TT.MM.JJJJ wird akzeptiert"""
        self._sheet("01.01.2024", " 31.01.2024 ")
        self.assertEqual(self.xlsx.get_leistungszeitraum(), [VON, BIS])

    def test_same_day(self):
        """Beginn und Ende am selben Tag sind erlaubt"""
        self._sheet(VON, VON)
        self.assertEqual(self.xlsx.get_leistungszeitraum(), [VON, VON])

    def test_invalid_values_raise(self):
        """nur ein Datum, kein Datum oder Ende vor Beginn: ValueError"""
        cases = {
            "Ende fehlt": (VON, float("nan")),
            "Beginn fehlt": (None, BIS),
            "kein Datum": (VON, "Ende Januar"),
            "Zahl": (VON, 31),
            "vertauscht": (BIS, VON),
        }
        for name, (von, bis) in cases.items():
            self._sheet(von, bis)
            with self.assertRaises(ValueError, msg=name) as ctx:
                self.xlsx.get_leistungszeitraum()
            self.assertIn("Leistungszeitraum", str(ctx.exception), name)


class TestUseLeistungszeitraum(TestCase):
    """Verwendung in InvoiceCollection, PDF und XML"""

    def _positions(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                ["1", datetime(2024, 1, 2), "A", "1", "h", "22", "22"],
                ["2", datetime(2024, 1, 18), "B", "1", "h", "22", "22"],
            ],
            columns=["Pos.", "Datum", "Tätigkeit", "Anzahl", "Typ", "Preis", "Summe"],
        )

    def test_collection_default(self):
        """ohne Daten ist leistungszeitraum None"""
        self.assertIsNone(InvoiceCollection().leistungszeitraum)

    def test_collection_set_daten(self):
        """set_daten übernimmt den Zeitraum aus dem Blatt"""
        collection = InvoiceCollection()
        collection.management = Steuerung()
        for name in ("datum_spalte", "datum_zeile", "storno_spalte", "storno_zeile"):
            setattr(collection.management, name, None)
        daten = MagicMock(spec=ExcelContent)
        daten.get_invoice_positions.return_value = self._positions()
        daten.get_invoice_date.return_value = {"Rechnungsdatum:": BIS}
        daten.get_leistungszeitraum.return_value = [VON, BIS]
        collection.set_daten(daten)
        self.assertEqual(collection.leistungszeitraum, [VON, BIS])

    def _pdf_dates(self, zeitraum) -> list:
        pdf = handle_pdf.Pdf()
        pdf.invoice = SimpleNamespace(
            positions=self._positions(), leistungszeitraum=zeitraum
        )
        return pdf.get_von_bis_dates()

    def test_pdf_prefers_sheet(self):
        """PDF: der Zeitraum aus dem Blatt hat Vorrang"""
        self.assertEqual(self._pdf_dates([VON, BIS]), [VON, BIS])

    def test_pdf_without_sheet_value(self):
        """PDF: ohne Angabe wie bisher aus den Positionen"""
        self.assertEqual(
            self._pdf_dates(None), [datetime(2024, 1, 2), datetime(2024, 1, 18)]
        )

    def _xml_period(self, zeitraum) -> tuple:
        zugferd = handle_zugferd.ZugFeRD()
        zugferd.add_rechnungsperiode(self._positions()["Datum"], zeitraum)
        period = zugferd.doc.trade.settlement.period
        return (
            period.start._value,
            period.end._value,
            zugferd.doc.trade.delivery.event.occurrence._value,
        )

    def test_xml_prefers_sheet(self):
        """XML: BT-73, BT-74 und BT-72 aus dem Blatt"""
        self.assertEqual(self._xml_period([VON, BIS]), (VON, BIS, VON))

    def test_xml_without_sheet_value(self):
        """XML: ohne Angabe wie bisher aus den Positionen"""
        erster, letzter = date(2024, 1, 2), date(2024, 1, 18)
        start, end, occurrence = self._xml_period(None)
        self.assertEqual(
            (start.date(), end.date(), occurrence.date()), (erster, letzter, erster)
        )

    def test_xml_and_pdf_from_workbook(self):
        """durchgängig: Blatt 'Rechnung2' bis ins XML und PDF"""
        content = ExcelContent("TestRechnung.xlsx", ".")
        content.read_sheet("Rechnung2")
        invoice = InvoiceCollection(content, STAMMDATEN_FIRMA)
        period = handle_zugferd.ZugFeRD(invoice).doc.trade.settlement.period
        self.assertEqual((period.start._value, period.end._value), (VON, BIS))
        pdf = handle_pdf.Pdf()
        pdf.invoice = invoice
        self.assertEqual(pdf.get_von_bis_dates(), [VON, BIS])


class TestPositionsInLeistungszeitraum(TestCase):
    """Positionsdaten müssen im angegebenen Leistungszeitraum liegen"""

    RG_DATUM = datetime(2024, 2, 5)  # außerhalb des Zeitraums

    def _set_daten(self, dates, zeitraum=(VON, BIS), rg_datum=RG_DATUM):
        """set_daten mit je einer Position pro Datum"""
        positions = pd.DataFrame(
            [[str(i), d, "A", "1", "h", "22", "22"] for i, d in enumerate(dates, 1)],
            columns=["Pos.", "Datum", "Tätigkeit", "Anzahl", "Typ", "Preis", "Summe"],
            dtype=object,
        )
        collection = InvoiceCollection()
        collection.management = Steuerung()
        for name in ("datum_spalte", "datum_zeile", "storno_spalte", "storno_zeile"):
            setattr(collection.management, name, None)
        daten = MagicMock(spec=ExcelContent)
        daten.get_invoice_positions.return_value = positions
        daten.get_invoice_date.return_value = {"Rechnungsdatum:": rg_datum}
        daten.get_leistungszeitraum.return_value = (
            list(zeitraum) if zeitraum else None
        )
        collection.set_daten(daten)

    def _error(self, dates, **kwargs) -> str:
        with self.assertRaises(ValueError) as ctx:
            self._set_daten(dates, **kwargs)
        return str(ctx.exception)

    def test_inside_including_limits(self):
        """erster und letzter Tag gehören dazu, auch mit Uhrzeit"""
        self._set_daten([VON, datetime(2024, 1, 15), datetime(2024, 1, 31, 14, 30)])

    def test_outside_names_positions_and_period(self):
        """alle betroffenen Pos. und der Zeitraum stehen in der Meldung"""
        msg = self._error(
            [datetime(2023, 12, 31), datetime(2024, 1, 15), datetime(2024, 2, 1)]
        )
        self.assertIn("Pos. 1, 3", msg)
        self.assertIn("Leistungszeitraums 01.01.2024 - 31.01.2024", msg)

    def test_positions_without_date_are_allowed(self):
        """Positionen müssen kein Datum haben, auch nicht die erste"""
        for empty in (float("nan"), None, pd.NaT, ""):
            self._set_daten([empty, VON, empty])
            self._set_daten([empty, empty])

    def test_only_positions_with_own_date_are_reported(self):
        """eine Position ohne Datum wird nicht gemeldet"""
        msg = self._error([float("nan"), datetime(2024, 2, 1), float("nan")])
        self.assertIn("Pos. 2 ", msg)

    def test_german_date_as_text(self):
        """Datum als Text TT.MM.JJJJ wird auch geprüft"""
        self._set_daten(["15.01.2024"])
        self.assertIn("Pos. 1 ", self._error(["01.02.2024"]))

    def test_unreadable_date_is_ignored(self):
        """anderer Text wird nicht als Datum gedeutet"""
        self._set_daten(["Januar"])

    def test_without_leistungszeitraum(self):
        """ohne Angabe wird nichts geprüft"""
        self._set_daten([datetime(2020, 1, 1), datetime(2030, 1, 1)], zeitraum=None)


class TestPositionOfLeistungszeitraum(TestCase):
    """Spalte und Zeile aus den Stammdaten"""

    def setUp(self) -> None:
        self.xlsx = ExcelContent("TestRechnung.xlsx", ".")

    def _sheet(self, von, bis) -> None:
        """Daten in C2 und D2, ohne den Text 'Leistungszeitraum:'"""
        self.xlsx.daten = pd.DataFrame(
            [["x", None, None, None], ["y", "z", von, bis]],
            columns=["A", "B", "C", "D"],
            index=[1, 2],
            dtype=object,
        )

    def test_read_at_spalte_zeile(self):
        """Spalte/Zeile zeigen auf den Beginn, das Ende steht rechts daneben"""
        self._sheet(VON, BIS)
        self.assertEqual(
            self.xlsx.get_leistungszeitraum(spalte="C", zeile="2"), [VON, BIS]
        )

    def test_search_in_other_column(self):
        """ohne Zeile wird der Text in der angegebenen Spalte gesucht"""
        self.xlsx.daten = pd.DataFrame(
            [["x", "Leistungszeitraum:", VON, BIS]], columns=["A", "B", "C", "D"]
        )
        self.assertEqual(self.xlsx.get_leistungszeitraum(spalte="B"), [VON, BIS])

    def test_empty_or_outside_of_sheet(self):
        """leere Zellen, auch außerhalb des benutzten Bereichs: None"""
        self._sheet(None, None)
        for spalte, zeile in (("C", "2"), ("C", "99"), ("Z", "2")):
            self.assertIsNone(
                self.xlsx.get_leistungszeitraum(spalte=spalte, zeile=zeile),
                spalte + zeile,
            )

    def test_incomplete_at_position(self):
        """nur der Beginn, auch in der letzten Spalte: ValueError"""
        self._sheet(VON, None)
        with self.assertRaises(ValueError):
            self.xlsx.get_leistungszeitraum(spalte="C", zeile="2")
        self._sheet(None, VON)
        with self.assertRaises(ValueError):
            self.xlsx.get_leistungszeitraum(spalte="D", zeile="2")

    def test_steuerung(self):
        """die Felder der Stammdaten werden übernommen, leer bedeutet None"""
        steuerung = Steuerung()
        steuerung.fill_steuerung(
            {"LeistungszeitraumSpalte": "B", "LeistungszeitraumZeile": "9"}
        )
        self.assertEqual(steuerung.leistungszeitraum_spalte, "B")
        self.assertEqual(steuerung.leistungszeitraum_zeile, "9")
        steuerung.fill_steuerung(
            {"LeistungszeitraumSpalte": "", "LeistungszeitraumZeile": ""}
        )
        self.assertIsNone(steuerung.leistungszeitraum_spalte)
        self.assertIsNone(steuerung.leistungszeitraum_zeile)

    def test_steuerung_needs_both(self):
        """nur Spalte oder nur Zeile: ValueError"""
        for daten in (
            {"LeistungszeitraumSpalte": "B"},
            {"LeistungszeitraumZeile": "9"},
        ):
            with self.assertRaises(ValueError) as ctx:
                Steuerung().fill_steuerung(daten)
            self.assertIn("Leistungszeitraum Spalte", str(ctx.exception))

    def test_stammdaten_fields(self):
        """beide Felder stehen in der Maske Excel Steuerung"""
        fields = {f["Text"]: f for f in STAMMDATEN}
        for name in ("LeistungszeitraumSpalte", "LeistungszeitraumZeile"):
            self.assertIn(name, fields)
            self.assertEqual(fields[name]["Dest"], "Excel")
            self.assertEqual(fields[name]["Variable"], name)
        self.assertEqual(
            OberflaecheExcelSteuerung._display_name(fields["LeistungszeitraumSpalte"]),
            "Leistungszeitraum (optional)",
        )

    def test_set_daten_uses_position(self):
        """set_daten übergibt Spalte und Zeile, ohne Angabe Spalte A"""
        for spalte, zeile, expected in ((None, None, "A"), ("C", "5", "C")):
            collection = InvoiceCollection()
            collection.management = Steuerung()
            for name in ("datum_spalte", "datum_zeile"):
                setattr(collection.management, name, None)
            collection.management.leistungszeitraum_spalte = spalte
            collection.management.leistungszeitraum_zeile = zeile
            daten = MagicMock(spec=ExcelContent)
            daten.get_invoice_positions.return_value = pd.DataFrame(
                columns=["Pos.", "Datum", "T", "Anzahl", "Typ", "Preis", "Summe"]
            )
            daten.get_leistungszeitraum.return_value = None
            collection.set_daten(daten)
            daten.get_leistungszeitraum.assert_called_once_with(
                spalte=expected, zeile=zeile
            )


class TestPositionsWithoutDate(TestCase):
    """eine Position ohne Datum bekommt weder das der Vorzeile noch das
    Rechnungsdatum"""

    RG_DATUM = datetime(2024, 2, 5)
    NAN = float("nan")

    def _invoice(self, dates: dict, zeitraum=None) -> InvoiceCollection:
        """Blatt 'Rechnung2', dates: {Pos.: Datum} ersetzt die Daten"""
        content = ExcelContent("TestRechnung.xlsx", ".")
        content.read_sheet("Rechnung2")
        for pos, datum in dates.items():
            content.daten.at[11 + pos, "B"] = datum
        invoice = InvoiceCollection(content, STAMMDATEN_FIRMA)
        invoice.invoicedate = {"Rechnungsdatum:": self.RG_DATUM}
        invoice.leistungszeitraum = zeitraum
        return invoice

    def _no_dates(self) -> dict:
        return {pos: self.NAN for pos in range(1, 13)}

    def _pdf(self, invoice: InvoiceCollection) -> handle_pdf.Pdf:
        pdf = handle_pdf.Pdf()
        pdf.invoice = invoice
        return pdf

    def _xml(self, invoice: InvoiceCollection) -> handle_zugferd.ZugFeRD:
        zugferd = handle_zugferd.ZugFeRD(invoice)
        zugferd.doc.serialize(schema="FACTUR-X_EXTENDED")  # gültig gegen das Schema
        return zugferd

    def _pdf_dates(self, invoice: InvoiceCollection) -> list:
        daten = self._pdf(invoice).get_invoice_positions(invoice.positions)["daten"]
        return [row[1] for row in daten[1:]]

    def _xml_line_starts(self, invoice: InvoiceCollection) -> list:
        return [
            item.settlement.period.start._value
            for item in self._xml(invoice).doc.trade.items.children
        ]

    def _periods(self, invoice: InvoiceCollection) -> tuple:
        """Leistungszeitraum (von, bis) in PDF und XML"""
        period = self._xml(invoice).doc.trade.settlement.period
        von, bis = self._pdf(invoice).get_von_bis_dates()
        return (
            (von.date(), bis.date()),
            (period.start._value.date(), period.end._value.date()),
        )

    def test_pdf_dates_stay_empty(self):
        """PDF: leere Daten bleiben leer, auch bei der ersten Position"""
        dates = self._pdf_dates(self._invoice({1: self.NAN, 4: self.NAN}))
        self.assertEqual(dates[:5], ["", "02.01.2024", "03.01.2024", "", "04.01.2024"])

    def test_pdf_table_keeps_empty_dates(self):
        """beim Drucken der Tabelle wird nichts ergänzt"""
        pdf = handle_pdf.Pdf()
        pdf.add_page()
        rows = [["Pos.", "Datum", "T", "Anzahl", "Typ", "Preis", "Summe"]] + [
            ["1", "", "A", "1", "h", "1", "1"],
            ["2", "02.01.2024", "B", "1", "h", "1", "1"],
            ["3", "", "C", "1", "h", "1", "1"],
        ]
        pdf.print_positions(rows, [4, 10, 10, 6, 7, 7, 8])
        self.assertEqual([row[1] for row in rows[1:]], ["", "02.01.2024", ""])

    def test_xml_without_line_period(self):
        """XML: keine Positionsperiode (BG-26) ohne eigenes Datum"""
        starts = self._xml_line_starts(self._invoice({1: self.NAN, 4: self.NAN}))
        self.assertEqual(
            starts[:5],
            [None, datetime(2024, 1, 2), datetime(2024, 1, 3), None, datetime(2024, 1, 4)],
        )

    def test_period_from_dated_positions_only(self):
        """Zeitraum aus den Daten der Positionen, ohne das Rechnungsdatum"""
        expected = (date(2024, 1, 2), date(2024, 1, 18))
        self.assertEqual(
            self._periods(self._invoice({1: self.NAN})), (expected, expected)
        )

    def test_period_without_any_date(self):
        """keine Position mit Datum: der Zeitraum ist das Rechnungsdatum"""
        expected = (self.RG_DATUM.date(),) * 2
        invoice = self._invoice(self._no_dates())
        self.assertEqual(self._periods(invoice), (expected, expected))
        self.assertEqual(set(self._pdf_dates(invoice)), {""})
        self.assertEqual(set(self._xml_line_starts(invoice)), {None})

    def test_given_period_without_any_date(self):
        """der angegebene Zeitraum gilt auch ohne Positionsdaten"""
        expected = (VON.date(), BIS.date())
        invoice = self._invoice(self._no_dates(), [VON, BIS])
        self.assertEqual(self._periods(invoice), (expected, expected))


class TestPdfWithoutDateColumn(TestCase):
    """eine komplett leere Datumsspalte wird im PDF weggelassen"""

    HEAD = ["Pos.", "Datum", "Tätigkeit", "Anzahl", "Typ", "Preis", "Summe"]
    LENGTHS = [4, 10, 40, 6, 7, 7, 8]

    def _print(self, dates, steuer=False) -> tuple:
        """gibt (Zeilen, Spaltenbreiten, Ausrichtungen) der Tabelle zurück"""
        head = self.HEAD + (["Steuer"] if steuer else [])
        lengths = self.LENGTHS + ([6] if steuer else [])
        rows = [head] + [
            [str(i), datum, f"Text {i}", "1", "h", "1,00 €", "1,00 €"]
            + (["1"] if steuer else [])
            for i, datum in enumerate(dates, 1)
        ]
        pdf = handle_pdf.Pdf()
        pdf.add_page()
        with patch.object(pdf, "table") as table:
            pdf.print_positions(np.array(rows), lengths)
        printed = table.return_value.__enter__.return_value.row.call_args_list
        kwargs = table.call_args.kwargs
        return (
            [list(call.args[0]) for call in printed],
            kwargs["col_widths"],
            kwargs["text_align"],
        )

    def test_column_is_left_out(self):
        """alle Daten leer: keine Spalte 'Datum', auch nicht in der Überschrift"""
        for steuer in (False, True):
            rows, widths, align = self._print(["", ""], steuer)
            expected = self.HEAD[:1] + self.HEAD[2:] + (["Steuer"] if steuer else [])
            self.assertEqual(rows[0], expected)
            self.assertEqual(rows[1][:2], ["1", "Text 1"])
            self.assertEqual(len(widths), len(expected))
            self.assertEqual(len(align), len(expected))
            self.assertEqual(align[:3], ("CENTER", "LEFT", "CENTER"))

    def test_width_goes_to_description(self):
        """die Breite der Datumsspalte bekommt die Tätigkeit"""
        with_date = self._print(["01.01.2024"])[1]
        without = self._print([""])[1]
        self.assertEqual(without[1], with_date[1] + with_date[2])
        self.assertEqual(without[2:], with_date[3:])
        self.assertEqual(sum(without), sum(with_date))

    def test_column_stays_with_any_date(self):
        """ein Datum genügt, dann bleibt die Spalte"""
        rows, widths, _ = self._print(["", "02.01.2024", ""])
        self.assertEqual(rows[0], self.HEAD)
        self.assertEqual([row[1] for row in rows[1:]], ["", "02.01.2024", ""])
        self.assertEqual(len(widths), 7)

    def test_number_of_columns_for_sums_unchanged(self):
        """die Umsatzsteuerzeile hängt von der Spaltenzahl ohne 'Steuer' ab"""
        pdf = handle_pdf.Pdf()
        pdf.add_page()
        pdf.invoice = SimpleNamespace(
            positions=pd.DataFrame(
                [["1", float("nan"), "A", 1.0, "h", 1.0, 1.0]], columns=self.HEAD
            )
        )
        self.assertEqual(pdf._fill_positions(), 7)


class TestPdfLeistungsdatum(TestCase):
    """bei nur einem Datum steht 'Leistungsdatum' im PDF"""

    def _text(self, von: str, bis: str) -> str:
        pdf = handle_pdf.Pdf()
        pdf.add_page()
        with patch.object(pdf, "cell") as cell:
            pdf.print_leistungszeitraum(von, bis)
        return cell.call_args.args[2]

    def test_one_date(self):
        """Beginn und Ende am selben Tag: nur ein Datum"""
        self.assertEqual(
            self._text("05.02.2024", "05.02.2024"), "Leistungsdatum: 05.02.2024"
        )

    def test_period(self):
        """verschiedene Daten: wie bisher"""
        self.assertEqual(
            self._text("01.01.2024", "31.01.2024"),
            "Leistungszeitraum: 01.01.2024 - 31.01.2024",
        )
