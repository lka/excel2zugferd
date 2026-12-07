"""
Module handle_zugferd
"""

# import re
import numpy as np
import pandas as pd
import math

from datetime import datetime
from decimal import Decimal

from drafthorse.models.accounting import ApplicableTradeTax
from drafthorse.models.document import Document
from drafthorse.models.note import IncludedNote
from drafthorse.models.tradelines import LineItem
from drafthorse.models.payment import PaymentTerms
from drafthorse.models.party import TaxRegistration
from drafthorse.pdf import attach_xml

# from drafthorse.models import NS_QDT

from src.kunde import Kunde
from src.lieferant import Lieferant
from src.invoice_collection import InvoiceCollection
from src.constants import (
    P19USTG,
    GERMAN_DATE,
    EINHEITEN,
    NEGATIVE_PRICE_ERR,
    STORNO_TYPE_NAMES,
)


class ZugFeRD:
    """Class ZugFeRD"""

    def __init__(self, invoice: InvoiceCollection = None):
        # Build data structure
        self.doc = Document()
        self.doc.context.guideline_parameter.id = (
            "urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended"
        )
        self.doc.header.type_code = "380"
        self.doc.header.name = "RECHNUNG"
        # self.doc.header.languages.add("de")
        self.debug = False
        self.first_date = None
        self.last_date = None
        self.rg_date: datetime = None
        self.tax_free_positions: dict[int, list[str]] = {}
        self.fill_xml(invoice)

    def add_rgnr(self, rgnr: str, datum: datetime):
        """Set Rechnungsnummer to id in header"""
        self.doc.header.id = str(rgnr)
        self.doc.header.issue_date_time = (
            self.rg_date.date() if datum is None else datum.date()
        )

    def add_note(self, text):
        """Add note to notes"""
        note = IncludedNote()
        note.content.add(text)
        note.subject_code = "REG"
        self.doc.header.notes.add(note)

    def add_bundesland(self, bundesland):
        """Add Bundesland"""
        if bundesland:
            self.doc.trade.agreement.seller.address.country_subdivision = bundesland

    def add_zahlungsempfaenger(self, text):
        """set Zahlungsempfaenger to correct value"""
        self.doc.trade.settlement.payment_means.type_code = (
            "58"  # SEPA Überweisung else "ZZZ"
        )
        self.doc.trade.settlement.payment_means.information.add(
            "Zahlung per SEPA Überweisung."
        )
        arr = text.split("\n")
        # self.doc.trade.settlement.payee.name = arr[0] # BR-17
        self.doc.trade.settlement.payment_means.payee_account.account_name = arr[0]
        if len(arr) > 1:
            self.doc.trade.settlement.payment_means.payee_account.iban = arr[1].split(
                " ", 1
            )[1]
        if len(arr) == 3:
            self.doc.trade.settlement.payment_means.payee_institution.bic = arr[
                2
            ].split(" ", 1)[1]

    def _add_buyer_from_text(self, text: str) -> None:
        arr = text.split("\n")
        # self.doc.trade.settlement.invoicee.name = arr[0]
        self.doc.trade.agreement.buyer.name = arr[0]
        if len(arr) > 2:
            self.doc.trade.agreement.buyer.address.line_one = arr[1]
        if len(arr) > 3:
            self.doc.trade.agreement.buyer.address.line_one = arr[-2]
        if len(arr) > 1:
            self.doc.trade.agreement.buyer.address.postcode = arr[-1].split(" ", 1)[0]
            self.doc.trade.agreement.buyer.address.city_name = arr[-1].split(" ", 1)[1]

    def _add_str_hnr(self, buyer: Kunde) -> None:
        if buyer.postfach is not None:  # BT-50
            self.doc.trade.agreement.buyer.address.line_one = (
                "Postfach: " + buyer.postfach
            )
        elif buyer.strasse is not None:  # BT-50
            self.doc.trade.agreement.buyer.address.line_one = buyer.strasse + (
                " " + buyer.hausnummer if buyer.hausnummer else ""
            )

    def _add_plz_ort(self, buyer: Kunde) -> None:
        if buyer.plz is not None:  # BT-53
            self.doc.trade.agreement.buyer.address.postcode = buyer.plz
        if buyer.ort is not None:  # BT-52
            self.doc.trade.agreement.buyer.address.city_name = buyer.ort

    def _add_buyer_from_object(self, buyer: Kunde) -> None:
        if buyer.betriebsbezeichnung is not None:  # BT-44
            self.doc.trade.agreement.buyer.name = buyer.betriebsbezeichnung
        if buyer.adresszusatz is not None:  # BT-51
            self.doc.trade.agreement.buyer.address.line_two = buyer.adresszusatz
            if buyer.name is not None:  # BT-163
                self.doc.trade.agreement.buyer.address.line_three = buyer.name
        else:
            if buyer.name is not None:  # BT-51
                self.doc.trade.agreement.buyer.address.line_two = buyer.name
        self._add_str_hnr(buyer)
        self._add_plz_ort(buyer)

    def add_rechnungsempfaenger(self, text: str, adr: Kunde = None):
        """set Rechnungsempfänger"""
        self.doc.trade.settlement.currency_code = "EUR"
        # self.doc.trade.settlement.tax_currency_code = "EUR" # BR-53-1
        if adr is not None:
            self._add_buyer_from_object(adr)
        else:
            self._add_buyer_from_text(text)
        self.doc.trade.agreement.buyer.address.country_id = "DE"

    def _add_my_adresse(self, lieferant: Lieferant):
        self.doc.trade.agreement.seller.id = lieferant.betriebsbezeichnung

        self.doc.trade.agreement.seller.name = lieferant.betriebsbezeichnung
        if lieferant.adresszusatz:
            self.doc.trade.agreement.seller.address.line_two = lieferant.adresszusatz
        if lieferant.postfach:
            self.doc.trade.agreement.seller.address.line_two = lieferant.postfach
        else:
            self.doc.trade.agreement.seller.address.line_one = lieferant.strasse + (
                " " + lieferant.hausnummer if lieferant.hausnummer else ""
            )
        self.doc.trade.agreement.seller.address.postcode = lieferant.plz
        self.doc.trade.agreement.seller.address.city_name = lieferant.ort
        self.doc.trade.agreement.seller.address.country_id = "DE"

    def _add_my_kontakt(self, lieferant: Lieferant):
        if lieferant.name:
            self.doc.trade.agreement.seller.contact.person_name = lieferant.name
        if lieferant.telefon:
            self.doc.trade.agreement.seller.contact.telephone.number = lieferant.telefon
        if lieferant.fax:
            self.doc.trade.agreement.seller.contact.fax.number = lieferant.fax
        if lieferant.email:
            self.doc.trade.agreement.seller.contact.email.address = lieferant.email

    def add_my_company(self, lieferant: Lieferant):
        """Add Address of my company to zugferd"""
        self._add_my_adresse(lieferant)
        self._add_my_kontakt(lieferant)
        self.add_bundesland(lieferant.bundesland)
        taxreg = TaxRegistration()
        taxreg.id = (
            ("VA", lieferant.steuerid)
            if lieferant.steuerid
            else ("FC", lieferant.steuernr)
        )
        self.doc.trade.agreement.seller.tax_registrations.add(taxreg)
        # self.doc.trade.agreement.seller.tax = ustid

    def add_verwendungszweck(self, rg_nr: dict, datum: str) -> None:
        """Add Verwendungszweck to zugferd BT-83"""
        self.doc.trade.settlement.payment_reference = (
            f"{list(rg_nr.keys())[0]} {list(rg_nr.values())[0]} vom {datum}"
        )

    def _fillPosAndNameOfLi(self, li: LineItem, item: list) -> None:
        li.document.line_id = item[0]  # Pos.
        # Datum + ': ' + Tätigkeit
        # li.product.name = item[1] + ": " + item[2]
        li.product.name = item[2]

    def _replaceCommaWithDot(self, item: str) -> float:
        return float(item.split()[0].replace(",", "."))

    def _setTaxInLi(self, li: LineItem, item: str, the_tax: str, excemption_reason: str = None) -> None:
        li.settlement.trade_tax.type_code = "VAT"
        li.settlement.trade_tax.category_code = "E" if the_tax == "0.00" else "S"
        li.settlement.trade_tax.rate_applicable_percent = Decimal(the_tax)
        gesamt = self._replaceCommaWithDot(item)
        li.settlement.monetary_summation.total_amount = Decimal(f"{gesamt:.2f}")
        if excemption_reason:
            li.settlement.trade_tax.exemption_reason = excemption_reason

    def _set_date(self, item: str) -> datetime:
        if item == "nan" or item == "":
            return (
                self.last_date if self.last_date is not None else self.rg_date
            )  # datetime.today()
        else:
            return datetime.strptime(item, "%Y-%m-%d %H:%M:%S")

    def _setOccurrenceInLi(self, li: LineItem, item: str) -> None:
        if item is not None:
            the_date = self._set_date(item)
            # BG-26
            li.settlement.period.start = the_date  # BT-134
            # li.settlement.period.end = the_date  # BT-135
            if self.first_date is None:
                self.first_date = the_date
            self.last_date = the_date

    def _get_einheit(self, inp: str, li: LineItem = None) -> str:
        """search converted Einheit in Einheiten, default 'Stück'"""
        if inp is None:
            return None
        if inp in EINHEITEN.keys():
            return EINHEITEN[inp]
        else:
            if li is not None:
                li.product.description = f"Die Einheit '{inp}' ist nicht\
 verfügbar und wurde durch 'C62' (Stück) ersetzt."  # BT-154
            return "C62"  # Stück

    def _collect_tax_free_position(self, steuertyp: int, pos: str) -> None:
        """merke die Pos. der steuerfreien Zeilen, gruppiert nach Steuertyp"""
        self.tax_free_positions.setdefault(steuertyp, []).append(pos)

    def _get_tax_of_type(self, steuertyp: int, pos: str = None) -> str:
        """Steuersatz des Steuertyps in Prozent als Text, z.B. '19.00'

        raises ValueError wenn der Steuertyp nicht in der
        Umsatzsteueraufschlüsselung steht (pos: Pos. der Zeile für die Meldung)
        """
        try:
            satz = float(self.invoice.invoice_tax[steuertyp][0])
        except KeyError:
            raise ValueError(
                f"Position {pos}: Der Steuertyp {steuertyp} kommt in der "
                "Umsatzsteueraufschlüsselung nicht vor."
            )
        return f"{satz * 100:.2f}"

    def _collect_tax_free_positions(self, dat) -> None:
        """sammle vorab die Pos. aller steuerfreien Zeilen je Steuertyp"""
        self.tax_free_positions = {}  # {Steuertyp: [Pos., ...]}
        for item in dat[1:]:
            if len(item) > 7 and item[7] != "nan":
                steuertyp = int(item[7])
                if self._get_tax_of_type(steuertyp, item[0]) == "0.00":
                    self._collect_tax_free_position(steuertyp, item[0])

    def _get_tax_and_reason(
        self, item: list, the_tax: str, reasons: dict, default_reason: str = None
    ) -> tuple:
        """Steuersatz und Steuerbefreiungsgrund (nur bei 0.00) der Position"""
        if len(item) > 7 and item[7] != "nan":
            steuertyp = int(item[7])
            tax = self._get_tax_of_type(steuertyp, item[0])
            fallback = self.invoice.invoice_tax[steuertyp][2]
            reason = reasons.get(steuertyp, fallback)
        else:
            tax = the_tax
            reason = default_reason
        return tax, (reason if tax == "0.00" else None)

    def add_items(self, dat, the_tax: str, default_reason: str = None):
        """add items to invoice

        default_reason: Steuerbefreiungsgrund für Positionen ohne Steuertyp
        (z.B. Kleinunternehmerregelung); muss mit dem der Steuerzeile
        identisch sein
        """
        # ("Pos.", "Datum", "Tätigkeit", "Menge", "Typ",
        #  "Einzel €", "Gesamt €")
        self._collect_tax_free_positions(dat)
        reasons = self._get_tax_free_reasons() if self.tax_free_positions else {}
        for i, item in enumerate(dat):
            if i > 0:
                li = LineItem()
                self._fillPosAndNameOfLi(li, item)
                self._setOccurrenceInLi(li, item[1])
                menge, einzelpreisnetto = self._line_amounts(
                    item[0], float(item[3]), float(item[5])
                )
                # self._replaceCommaWithDot(item[5])
                li.agreement.net.amount = Decimal(f"{einzelpreisnetto:.2f}")
                li.delivery.billed_quantity = (
                    Decimal(f"{menge:.4f}"),
                    self._get_einheit(item[4], li),  # BT-130
                )  # C62 == pieces - BT-150 ?
                tax, excemption_reason = self._get_tax_and_reason(
                    item, the_tax, reasons, default_reason
                )
                self._setTaxInLi(li, item[6], tax, excemption_reason)
                self.doc.trade.items.add(li)

    def _line_amounts(self, pos: str, menge: float, preis: float) -> tuple:
        """
        return (quantity, net price) of an item.
        The net price must not be negative (BR-27), negative amounts have to be
        entered with a negative quantity: ValueError otherwise.
        """
        if preis < 0:
            raise ValueError(NEGATIVE_PRICE_ERR.format(pos=pos))
        return menge, preis

    def _get_float_value(self, tuple) -> float:
        _, v = tuple
        return float(v)

    def add_rechnungsperiode(self, posDatum: pd.DataFrame = None) -> None:
        posDatum = posDatum.copy()
        posDatum = posDatum.dropna()
        # pd.to_datetime(posDatum, errors="ignore")
        # print(posDatum)
        startDatum = posDatum.min(axis=0, skipna=True)
        endDatum = posDatum.max(axis=0, skipna=True)
        # print(f"{startDatum} - {endDatum}")
        self.doc.trade.delivery.event.occurrence = startDatum
        # BG-14 - Rechnungszeitraum
        self.doc.trade.settlement.period.start = startDatum  # BT-73
        self.doc.trade.settlement.period.end = endDatum  # BT-74

    def add_applicable_trade_tax(self, netto: Decimal, steuer: Decimal, the_tax: str, steuerbefreiungsgrund: str = None):
        """add applicable trade tax to invoice"""
        trade_tax = ApplicableTradeTax()
        trade_tax.calculated_amount = steuer
        trade_tax.basis_amount = netto
        trade_tax.type_code = "VAT"
        trade_tax.category_code = "E" if the_tax == "0.00" else "S"
        # trade_tax.exemption_reason_code = 'VATEX-EU-AE'
        trade_tax.rate_applicable_percent = Decimal(the_tax)
        if steuerbefreiungsgrund:
            trade_tax.exemption_reason = steuerbefreiungsgrund
        self.doc.trade.settlement.trade_tax.add(trade_tax)

    def add_gesamtsummen(
        self, dat
    ) -> None:
        """add gesamtsumme to invoice"""
        netto = Decimal(f"{self._get_float_value(dat[0]):.2f}")
        steuer = Decimal(f"{self._get_float_value(dat[1]):.2f}")
        brutto = Decimal(f"{self._get_float_value(dat[2]):.2f}")

        # self.add_applicable_trade_tax(netto, steuer, the_tax, steuerbefreiungsgrund)

        self.doc.trade.settlement.monetary_summation.line_total = netto
        # self.doc.trade.settlement.monetary_summation\
        #   .charge_total = Decimal("0.00")
        # self.doc.trade.settlement.monetary_summation\
        #   .allowance_total = Decimal("0.00")
        self.doc.trade.settlement.monetary_summation.tax_basis_total = netto
        self.doc.trade.settlement.monetary_summation.tax_total = (
            steuer,
            "EUR",
        )
        self.doc.trade.settlement.monetary_summation.grand_total = brutto
        self.doc.trade.settlement.monetary_summation.due_amount = brutto
        self.doc.trade.settlement.monetary_summation.charge_total = Decimal("0.00")
        self.doc.trade.settlement.monetary_summation.allowance_total = Decimal("0.00")

        self.doc.trade.settlement.monetary_summation.line_total = netto
        # self.doc.trade.settlement.monetary_summation\
        #   .charge_total = Decimal("0.00")
        # self.doc.trade.settlement.monetary_summation\
        #   .allowance_total = Decimal("0.00")
        self.doc.trade.settlement.monetary_summation.tax_basis_total = netto
        self.doc.trade.settlement.monetary_summation.tax_total = (
            steuer,
            "EUR",
        )
        self.doc.trade.settlement.monetary_summation.grand_total = brutto
        self.doc.trade.settlement.monetary_summation.due_amount = brutto
        self.doc.trade.settlement.monetary_summation.charge_total = Decimal("0.00")
        self.doc.trade.settlement.monetary_summation.allowance_total = Decimal("0.00")

    def add_zahlungsziel(self, text, datum=None):
        """add zahlungsziel to zugferd, datum is optional"""
        terms = PaymentTerms()
        terms.description = text
        if datum is not None:
            terms.due = datum
        self.doc.trade.settlement.terms.add(terms)

    def add_xml2pdf(self, in_file=None, out_file=None) -> None:
        """add xml content to out_file"""
        # Generate XML file
        # xml = self.modify_xml(self.doc.serialize(schema="FACTUR-X_EXTENDED"))
        xml = self.doc.serialize(schema="FACTUR-X_EXTENDED")

        # print ('XML:', xml[:512])

        # Attach XML to an existing PDF.
        # Note that the existing PDF should be compliant to PDF/A-3!
        # You can validate this here:
        #   https://www.pdf-online.com/osa/validate.aspx
        if in_file:
            with open(in_file, "rb") as original_file:
                new_pdf_bytes = attach_xml(original_file.read(), xml, "EXTENDED")
        if self.debug:
            with open("factur-x.xml", "wb") as f:
                f.write(xml)
        if out_file:
            with open(out_file, "wb") as f:
                f.write(new_pdf_bytes)

    # def modify_xml(self, xml=None):
    #     """insert xmlns:qdt if it is not in namespaces"""
    #     decoded = xml.decode('utf-8')
    #     searchstr = re.search(r'<rsm:CrossIndustryInvoice(.*)>',
    #                           decoded).group()
    #     # print(searchstr)
    #     nsmap = searchstr.split(' ')
    #     _QDT = 'xmlns:qdt='
    #     QDT = _QDT + '\"' + NS_QDT + '\"'
    #     if QDT not in nsmap:
    #         nsmap.insert(1, QDT)
    #         decoded = decoded.replace(searchstr, ' '.join(nsmap))
    #     # print ('MAP:', nsmap)

    #     return decoded.encode('utf-8')

    def fill_lieferant_to_note(self, lieferant: Lieferant) -> None:
        """
        populate note with addressfields for ZugFeRD
        """
        txt = (
            lieferant.anschrift
            + "\n"
            + lieferant.kontakt
            + "\n"
            + lieferant.umsatzsteuer
        )
        self.add_note(txt)

    def _get_the_tax(
        self, steuersatz: str = "19.00", is_kleinunternehmen: bool = False
    ) -> str:
        return "0.00" if is_kleinunternehmen else steuersatz

    def _fill_invoice_positions_in_xml(
        self,
        positions: np.ndarray = None,
        steuersatz: str = None,
        default_reason: str = None,
    ) -> None:
        """fills invoice positions into ZugFeRD"""
        if positions is not None:
            self.add_items(positions, steuersatz, default_reason)

    def _get_brutto(self, sums: list = None) -> float:
        return self._get_float_value(sums[-1])

    def _format_euro(self, amount: float) -> str:
        """Betrag im deutschen Format, z.B. '1.149,86 €', unabhängig von der Locale"""
        return f"{amount:,.2f} €".translate(str.maketrans(",.", ".,"))

    def _set_first_datum(self, df: pd.DataFrame, headers: list) -> None:
        """I expect 'Datum' at second position in df"""
        tmp = df.loc[df[headers[1]].index[0], headers[1]]
        if isinstance(tmp, datetime):
            return
        if math.isnan(tmp):
            df.loc[df[headers[1]].index[0], headers[1]] = self.rg_date

    def _is_next_position(self, prev: str, pos: str) -> bool:
        """True, wenn pos die Zahl direkt nach prev ist"""
        return prev.isdigit() and pos.isdigit() and int(pos) == int(prev) + 1

    def _format_positions(self, positions: list) -> str:
        """Pos. als Text; mindestens 3 fortlaufende Zahlen als Bereich,
        z.B. ['1', '2', '3', '5'] -> '1-3, 5'"""
        runs = []  # Gruppen fortlaufender Pos.
        for pos in map(str, positions):
            if runs and self._is_next_position(runs[-1][-1], pos):
                runs[-1].append(pos)
            else:
                runs.append([pos])
        return ", ".join(
            f"{run[0]}-{run[-1]}" if len(run) >= 3 else ", ".join(run)
            for run in runs
        )

    def _tax_free_reason(self, steuertyp: int, value: list) -> str:
        """Pos. des Steuertyps, Steuerbefreiungsgrund und Nettosumme als Text"""
        pos = self._format_positions(self.tax_free_positions.get(steuertyp, []))
        prefix = f"Pos. {pos}: " if pos else ""
        return f"{prefix}{value[2]} (Netto {self._format_euro(value[1])})"

    def _tax_free_types(self) -> dict:
        """Steuertypen mit Steuersatz 0 und Nettosumme > 0"""
        return {
            key: value
            for key, value in self.invoice.invoice_tax.items()
            if value[1] != 0 and value[0] == 0
        }

    def _get_tax_free_reasons(self) -> dict:
        """Steuerbefreiungsgrund je Steuertyp {Steuertyp: Text}

        Bei einem Steuertyp ist es sein eigener Grund, bei mehreren Typen
        derselbe zusammengesetzte Text für alle (Pos., Grund, Nettosumme).
        Der Text muss bei den Positionen und in der Steuerzeile identisch sein.
        """
        tax_free = self._tax_free_types()
        if len(tax_free) == 1:
            return {key: value[2] for key, value in tax_free.items()}
        reason = "; ".join(
            self._tax_free_reason(key, value) for key, value in tax_free.items()
        )
        return dict.fromkeys(tax_free, reason)

    def _add_tax_free_trade_tax(self) -> None:
        """Steuersatz 0: ein Eintrag mit der Summe der Nettobeträge"""
        tax_free = self._tax_free_types()
        if not tax_free:
            return
        netto = sum(value[1] for value in tax_free.values())
        reason = next(iter(self._get_tax_free_reasons().values()))
        self.add_applicable_trade_tax(
            Decimal(f"{netto:.2f}"), Decimal("0.00"), "0.00", reason
        )

    def _add_tax_free_positions_if_needed(self) -> None:
        """Fill invoice tax items into applicable trade tax.

        invoice.invoice_tax is a dict with key=Steuertyp
        and value=[Steuersatz, Nettosumme,
        Steuersumme oder Steuerbefreiungsgrund bei Steuersatz == 0]
        Nur Steuertypen mit Nettosumme != 0 werden eingetragen (auch negative).
        """
        for value in self.invoice.invoice_tax.values():
            if value[1] != 0 and value[0] != 0:
                self.add_applicable_trade_tax(
                    Decimal(f"{value[1]:.2f}"),
                    Decimal(f"{value[2]:.2f}"),
                    f"{(value[0]*100):.2f}",
                )
        self._add_tax_free_trade_tax()

    def _set_document_type(self, storno: list | None) -> None:
        """set type_code and name of the document: invoice or, with storno, as storno[1]"""
        code = storno[1] if storno is not None else 380
        self.doc.header.type_code = str(code)
        self.doc.header.name = STORNO_TYPE_NAMES.get(code, "RECHNUNG")

    def _add_preceding_invoice(self, storno: list | None) -> None:
        """
        add number (BT-25) and date (BT-26) of the cancelled invoice,
        storno[3] has to be formatted as dd.mm.yyyy (ValueError otherwise)
        """
        if storno is None:
            return
        ref = self.doc.trade.settlement.invoice_referenced_document
        ref.issuer_assigned_id = storno[2]
        ref.issue_date_time = datetime.strptime(storno[3], GERMAN_DATE).date()

    def _add_payment_terms(self, invoice: InvoiceCollection) -> None:
        """
        add request to pay with due date (BT-9),
        only if the amount is positive (as in the PDF)
        """
        brutto = self._get_brutto(invoice.sums)
        if brutto <= 0:
            self.add_zahlungsziel("Keine Zahlung erforderlich.")
            return
        self.add_zahlungsziel(
            f"Bitte überweisen Sie den Betrag von {self._format_euro(brutto)} bis zum",
            invoice.supplier.get_ueberweisungsdatum(self.rg_date),
        )

    def _add_payment_data(self, invoice: InvoiceCollection) -> None:
        """
        add payment means, payment terms and payment reference,
        for a credit note (storno code 381) only a payment term without date,
        because BR-CO-25 requires BT-9 or BT-20 if the amount due is positive
        """
        if invoice.storno is not None and invoice.storno[1] == 381:
            self.add_zahlungsziel("Gutschrift - keine Zahlung erforderlich.")
            return
        self.add_zahlungsempfaenger(invoice.supplier_account.multiliner())
        self._add_payment_terms(invoice)
        self.add_verwendungszweck(invoice.invoicenr, self.rg_date.strftime(GERMAN_DATE))

    def fill_xml(self, invoice: InvoiceCollection = None) -> None:
        """
        fills data into ZugFeRD part
        """
        if invoice is None:
            return
        self.invoice = invoice
        self._set_document_type(invoice.storno)
        kleinunternehmen = invoice.management.is_kleinunternehmen
        steuersatz = invoice.supplier.steuersatz

        self.fill_lieferant_to_note(invoice.supplier)
        self.add_my_company(invoice.supplier)
        rg_nr = list(invoice.invoicenr.values())[0]
        self.rg_date = list(invoice.invoicedate.values())[0]
        self.add_rgnr(rg_nr, self.rg_date)
        self.add_rechnungsempfaenger(None, invoice.customer)
        positions = invoice.positions.copy()
        headers = list(positions.columns)
        self._set_first_datum(positions, headers)
        self._fill_invoice_positions_in_xml(
            np.r_[[positions.columns], positions.astype(str).values],
            self._get_the_tax(steuersatz, kleinunternehmen),
            P19USTG if kleinunternehmen else None,
        )
        if len(invoice.invoice_tax) > 0:
            self._add_tax_free_positions_if_needed()
        else:
            self.add_applicable_trade_tax(
                Decimal(f"{self._get_float_value(invoice.sums[0]):.2f}"),
                Decimal(f"{self._get_float_value(invoice.sums[1]):.2f}"),
                self._get_the_tax(steuersatz, kleinunternehmen),
                P19USTG if kleinunternehmen else None,
            )

        self.add_gesamtsummen(invoice.sums)
        # Datum
        self.add_rechnungsperiode(positions[headers[1]])
        self._add_payment_data(invoice)
        self._add_preceding_invoice(invoice.storno)
