"""
Module invoice_collection
"""

from datetime import datetime

from src.invoice import Invoice
from src.konto import Konto
from src.steuerung import Steuerung
from src.lieferant import Lieferant
from src.kunde import Kunde
from src.excel_content import ExcelContent
from src.constants import (
    ANSCHRIFT_DEFAULT_SPALTE,
    RGNR_DEFAULT_SPALTE,
    RGDATUM_DEFAULT_SPALTE,
    UST_KEY_DEFAULT_SPALTE,
    STORNO_DEFAULT_SPALTE,
    LEISTUNGSZEITRAUM_DEFAULT_SPALTE,
    NEGATIVE_PRICE_ERR,
    ZEITRAUM_ERR,
    GERMAN_DATE,
)


def _as_date(value):
    """date of a date cell or a text 'dd.mm.yyyy', else None"""
    try:
        if isinstance(value, datetime):
            return value.date()
        return datetime.strptime(str(value).strip(), GERMAN_DATE).date()
    except ValueError:
        return None


def in_leistungszeitraum(value, zeitraum: list | None) -> bool:
    """
    False if value is a date outside of zeitraum [von, bis],
    True for an empty or unreadable value or without zeitraum
    """
    datum = _as_date(value)
    if not zeitraum or datum is None or datum != datum:  # NaT
        return True
    von, bis = zeitraum
    return von.date() <= datum <= bis.date()


class InvoiceCollection(Invoice):
    """
    add functionality to Invoice class
    """

    def __init__(self, daten: ExcelContent = None, stammdaten: dict = None) -> None:
        super().__init__()
        self.storno: list | None = None
        self.leistungszeitraum: list | None = None
        self.set_stammdaten(stammdaten)
        self.set_daten(daten)

    def set_stammdaten(self, stammdaten: dict) -> None:
        if stammdaten is not None:
            keys = stammdaten.keys()
            self.supplier = Lieferant()
            self.supplier.fill_lieferant(stammdaten)
            self.supplier_account = Konto()
            self.supplier_account.fill_konto(stammdaten, keys)
            self.management = Steuerung()
            self.management.fill_steuerung(stammdaten)

    def _check_prices(self, positions) -> None:
        """raise ValueError if an item has a negative net price (6th column)"""
        for pos, preis in zip(positions.iloc[:, 0], positions.iloc[:, 5]):
            if float(preis) < 0:
                raise ValueError(NEGATIVE_PRICE_ERR.format(pos=pos))

    def _check_leistungszeitraum(self) -> None:
        """
        raise ValueError if the date of a position is outside the
        Leistungszeitraum, positions without date are not checked
        """
        if not self.leistungszeitraum:
            return
        outside = [
            str(pos)
            for pos, datum in zip(
                self.positions.iloc[:, 0], self.positions.iloc[:, 1]
            )
            if not in_leistungszeitraum(datum, self.leistungszeitraum)
        ]
        if outside:
            von, bis = self.leistungszeitraum
            raise ValueError(
                ZEITRAUM_ERR.format(
                    pos=", ".join(outside),
                    von=von.strftime(GERMAN_DATE),
                    bis=bis.strftime(GERMAN_DATE),
                )
            )

    def set_daten(self, daten: ExcelContent = None) -> None:
        if daten is not None:
            self.customer = Kunde()
            spalte = (
                self.management.anschrift_spalte
                if self.management.anschrift_spalte
                else ANSCHRIFT_DEFAULT_SPALTE
            )
            daten.get_address_of_customer(
                spalte=spalte,
                zeile=self.management.anschrift_zeile,
                customer=self.customer,
            )
            self.positions = daten.get_invoice_positions(mgmnt=self.management)
            self._check_prices(self.positions)
            self.sums = daten.get_invoice_sums(management=self.management)
            spalte = (
                self.management.rechnung_spalte
                if self.management.rechnung_spalte
                else RGNR_DEFAULT_SPALTE
            )
            self.invoicenr = daten.get_invoice_number(
                spalte=spalte, zeile=self.management.rechnung_zeile
            )
            spalte = (
                self.management.datum_spalte
                if self.management.datum_spalte
                else RGDATUM_DEFAULT_SPALTE
            )
            self.invoicedate = daten.get_invoice_date(
                spalte=spalte, zeile=self.management.datum_zeile
            )
            spalte = (
                self.management.umsatzsteueraufschluesselung_spalte
                if self.management.umsatzsteueraufschluesselung_spalte
                else UST_KEY_DEFAULT_SPALTE
            )
            zeile = (
                self.management.umsatzsteueraufschluesselung_zeile
                if self.management.umsatzsteueraufschluesselung_zeile
                else None
            )
            self.invoice_tax = daten.get_tax_values(spalte=spalte, zeile=zeile, mgmnt=self.management)
            spalte = (
                self.management.storno_spalte
                if self.management.storno_spalte
                else STORNO_DEFAULT_SPALTE
            )
            self.leistungszeitraum = daten.get_leistungszeitraum(
                spalte=self.management.leistungszeitraum_spalte
                or LEISTUNGSZEITRAUM_DEFAULT_SPALTE,
                zeile=self.management.leistungszeitraum_zeile,
            )
            self._check_leistungszeitraum()
            self.storno = daten.get_storno_values(
                spalte=spalte, zeile=self.management.storno_zeile, mgmnt=self.management
            )
