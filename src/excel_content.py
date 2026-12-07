"""
Module excel_content
"""

import os
from datetime import datetime, time
import pandas as pd

# from src.handle_other_objects import Adresse
from src.kunde import Kunde
from src.steuerung import Steuerung
from src.constants import (
    DATUM_NOT_FOUND_ERR,
    GERMAN_DATE,
    ANSCHRIFT_DEFAULT_SPALTE,
    RGNR_DEFAULT_SPALTE,
    RGDATUM_DEFAULT_SPALTE,
    STORNO_DEFAULT_SPALTE,
    STORNO_DEFAULT_VALUES,
    LEISTUNGSZEITRAUM_DEFAULT_SPALTE,
)
import decimal
import string


class ExcelContent:
    """Handle Content of Excel Files"""

    def __init__(self, filename: str, directory: str):
        self.fn: str = filename
        self.dir: str = directory
        self.path: str = (
            os.path.join(self.dir, self.fn) if "/" not in filename else filename
        )
        self.daten: pd.DataFrame = None
        try:
            self.xlsx = pd.ExcelFile(self.path)
            pd.options.mode.copy_on_write = True
        except FileNotFoundError:
            print(f"file not found '{self.path}'")
            pass

    @staticmethod
    def _strip_ods_text(value):
        """the odf reader returns the displayed text of a cell, which may be
        padded with blanks by the cell format; remove them like in xlsx"""
        return value.strip() if isinstance(value, str) else value

    def read_sheet_list(self):
        """Read the List of Sheets in this Excel File"""
        return self.xlsx.sheet_names

    def read_sheet(self, sheet_name) -> pd.DataFrame:
        """Read the specified sheet content"""
        # self.daten = self.xlsx.parse(sheet_name, header=None)
        self.daten = pd.read_excel(io=self.xlsx, sheet_name=sheet_name, header=None)
        if self.path.lower().endswith(".ods"):
            self.daten = self.daten.map(self._strip_ods_text)
        self.daten.columns = list(string.ascii_uppercase)[0 : len(self.daten.columns)]
        self.daten.index = range(1, len(self.daten.index) + 1)
        # print("excel_content.py: Line 49\n", self.daten)
        return self.daten

    def mapReducePositions(
        self, inp: pd.DataFrame, columns: list, start_row: str = "1"
    ) -> pd.DataFrame:
        """maps and reduces DataFrame inp to expected columns"""
        reduced = inp.loc[int(start_row) :, columns]
        noneIdx = self._get_index_of_nan(reduced[columns[0]])
        # print(f"NoneIdx = {noneIdx}\n", reduced[columns[0]])
        reduced.columns = reduced.loc[int(reduced.index[0])]
        return reduced.iloc[1:noneIdx] if noneIdx != -1 else reduced

    def _get_search_err(self, search_value: str, column_name: str) -> str:
        """return ErrorMessage for search_err"""
        return f"Ich konnte '{search_value}' in Spalte '{column_name}'\
 nicht finden."

    def _get_col_err(self, column_name: str) -> str:
        """return ErrorMessage for col_err"""
        return f"Ich konnte die Spalte '{column_name}' nicht finden."

    def _search_cell_in_column(self, column_name: str, search_value: str) -> list:
        """
        Search in row with column_name for search_value,
            return array with values right of the search_value
        """
        SEARCH_ERR = ValueError(self._get_search_err(search_value, column_name))
        COL_ERR = ValueError(self._get_col_err(column_name))
        try:
            arr = self.daten.loc[self.daten[column_name] == search_value]
        except IndexError:
            raise SEARCH_ERR
        except KeyError:
            raise COL_ERR
        return arr

    def _check_raise(self, error_msg: str, raiseIfNotFound: bool) -> None:
        SEARCH_ERR = ValueError(error_msg)
        if raiseIfNotFound:
            raise SEARCH_ERR

    def _get_value_of_row_in_next_column(
        self, arr: list, col: str, error_msg: str, raiseIfNotFound: bool = True
    ) -> any:
        """return value at next cell"""
        retval = None
        try:
            idx = list(arr.columns).index(col) + 1
            retval = arr.iat[0, idx]
        except TypeError:
            self._check_raise(error_msg, raiseIfNotFound)
        except IndexError:
            self._check_raise(error_msg, raiseIfNotFound)
        if pd.isna(retval):
            retval = None
        return retval

    def search_cell_right_of(
        self, column_name: str, search_value: str, raiseIfNotFound: bool = True
    ) -> any:
        """
        Search in row with column_name for search_value,
            return value right of the search_value
        """
        if self.daten is None:
            return ""
        arr = self._search_cell_in_column(column_name, search_value)
        return self._get_value_of_row_in_next_column(
            arr,
            column_name,
            self._get_search_err(search_value, column_name),
            raiseIfNotFound,
        )

    def _get_index_of_nan(self, df: pd.DataFrame) -> int:
        """get first index of next NaN"""
        return next((i for i, v in enumerate(df) if v != v), -1)

    def _search_anschrift(
        self, spalte: str, zeile: str, search: str, customer: Kunde
    ) -> None:
        """
        Search in specified column until next NaN,
        and fill it into anschrift of customer
        """
        if self.daten is None:
            return None
        an = self.daten[spalte]
        fromIdx = (
            self.daten.index.to_list().index(int(zeile))
            if zeile
            else self.daten.index[an == search].tolist()[0]
        )
        nan_idx = self._get_index_of_nan(an)  # get first index of NaN in an
        # arr = an[fromIdx:nan_idx].to_list()
        arr = ("\n".join(an[fromIdx:nan_idx].to_list())).splitlines()
        # print("_search_anschrift:\n", arr)
        if customer:
            customer.anschrift = arr
            customer.landeskennz = "DE"

    def _get_err_objects(self, column_name: str, search_value: str) -> list:
        SEARCH_ERR = ValueError(
            f"Ich konnte '{search_value}'\
 in Spalte '{column_name}' nicht finden."
        )
        COL_ERR = ValueError(
            f"Ich konnte\
 die Spalte '{column_name}' nicht finden."
        )
        return [SEARCH_ERR, COL_ERR]

    def _get_line_with_search_value_in_column(
        self, column_name: str, search_value: str
    ) -> pd.DataFrame:
        SEARCH_ERR, COL_ERR = self._get_err_objects(column_name, search_value)
        try:
            line = self.daten[self.daten[column_name] == search_value]
        except KeyError:
            raise COL_ERR
        except IndexError:
            raise SEARCH_ERR
        return line

    def _split_dataframe_by_search_value(
        self, column_name: str, search_value: str
    ) -> pd.DataFrame:
        """
        Search in specified column for search_value return rows until next NaN
        as pandas dataFrame
        """
        if self.daten is None:
            return None
        line = self._get_line_with_search_value_in_column(column_name, search_value)
        SEARCH_ERR, COL_ERR = self._get_err_objects(column_name, search_value)
        # print(line)
        try:
            start_index = int(line.index[0])  # + 1
        except IndexError:
            raise SEARCH_ERR

        tmpdf = self.daten.iloc[start_index : len(self.daten), :]  # noqa: E203
        nan_idx = self._get_index_of_nan(tmpdf[column_name])
        retval = tmpdf[0:nan_idx]
        retval.columns = line.loc[int(line.index[0])]
        # print(retval)
        return retval

    def get_address_of_customer(
        self,
        spalte: str = ANSCHRIFT_DEFAULT_SPALTE,
        anschrift: str = "An:",
        customer: Kunde = None,
        zeile: str = None,
    ):
        """returns address of customer in Excel Sheet with \\n joined values"""
        return self._search_anschrift(spalte, zeile, anschrift, customer)

    def _get_content_at(self, spalte: str, zeile: int) -> any:
        return self.daten.at[int(zeile), spalte]

    def get_invoice_number(
        self,
        spalte: str = RGNR_DEFAULT_SPALTE,
        rg_nr: str = "Rechnungs-Nr:",
        zeile: str = None,
    ) -> dict:
        """returns tuple ('InvoiceNumberText', invoiceNumber)"""
        theDict = {
            rg_nr: (
                self._get_content_at(spalte, zeile)
                if zeile
                else self.search_cell_right_of(spalte, rg_nr)
            )
        }
        # self.invoice.invoicenr = theDict   # ToDo. eliminate
        return theDict

    def get_invoice_date(
        self,
        spalte: str = RGDATUM_DEFAULT_SPALTE,
        rg_date: str = "Rechnungsdatum:",
        zeile: str = None,
    ) -> any:
        """returns tuple ('InvoiceDateText', invoiceDate)"""
        if zeile:
            value = self._get_content_at(spalte, zeile)
            if pd.isna(value):
                raise ValueError(DATUM_NOT_FOUND_ERR)
        else:
            value = self.search_cell_right_of(spalte, rg_date, False)
            if value is None:
                today = datetime.now()
                value = datetime.combine(today.date(), time.min)
        theDict = {rg_date: value}

        return theDict

    def get_leistungszeitraum(
        self,
        spalte: str = LEISTUNGSZEITRAUM_DEFAULT_SPALTE,
        search: str = "Leistungszeitraum:",
        zeile: str = None,
    ) -> list | None:
        """
        return [von, bis], None if there is no such row or both cells are
        empty (the value is optional).
        With zeile, von is the cell at spalte/zeile, else the cell right of
        search in column spalte; bis is the cell right of von.
        Raises ValueError if a date is missing or invalid or if the end is
        before the start.
        """
        if self.daten is None:
            return None
        cells = self._get_zeitraum_cells(spalte, search, zeile)
        values = [value for value in cells if not self._is_empty(value)]
        return self._to_zeitraum(values, search) if values else None

    def _get_zeitraum_cells(self, spalte: str, search: str, zeile: str) -> list:
        """cells of von and bis, empty list if search is not found"""
        if zeile:
            return self._get_two_cells(int(zeile), spalte, 0)
        arr = self._search_cell_in_column(spalte, search)
        return [] if arr.empty else self._get_two_cells(arr.index[0], spalte, 1)

    def _to_zeitraum(self, values: list, search: str) -> list:
        """
        return [von, bis] of the filled cells, raise ValueError if a date is
        missing or invalid or if the end is before the start
        """
        if len(values) != 2:
            raise ValueError(f"{search} Beginn und Ende müssen angegeben sein.")
        von, bis = (self._to_date(value, search) for value in values)
        if bis < von:
            raise ValueError(f"{search} Das Ende liegt vor dem Beginn.")
        return [von, bis]

    def _get_two_cells(self, zeile: int, spalte: str, offset: int) -> list:
        """
        return the 2 cells of row zeile starting offset columns right of
        spalte, cells outside of the used range of the sheet are left out
        """
        start = string.ascii_uppercase.index(spalte) + offset
        return [
            self.daten.at[zeile, column]
            for column in string.ascii_uppercase[start : start + 2]
            if zeile in self.daten.index and column in self.daten.columns
        ]

    def _is_empty(self, value) -> bool:
        """True for an empty cell"""
        return pd.isna(value) or str(value).strip() == ""

    def _to_date(self, value, name: str) -> datetime:
        """return date cell or text 'dd.mm.yyyy' as datetime"""
        if isinstance(value, datetime):
            return value
        try:
            return datetime.strptime(str(value).strip(), GERMAN_DATE)
        except ValueError:
            raise ValueError(f"{name} '{value}' ist kein Datum (TT.MM.JJJJ).")

    def _storno_code(self, value) -> int | None:
        """return value as int if it is a storno code, else None"""
        try:
            code = int(value)
        except (TypeError, ValueError):
            return None
        return code if code in STORNO_DEFAULT_VALUES else None

    def _storno_to_str(self, value, name: str) -> str:
        """return value as string (dates as dd.mm.yyyy), raise if empty"""
        if pd.isna(value) or str(value).strip() == "":
            raise ValueError(f"Storno: {name} darf nicht leer sein.")
        if isinstance(value, datetime):
            return value.strftime("%d.%m.%Y")
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)

    def _storno_date_to_str(self, value) -> str:
        """
        return date normalized as dd.mm.yyyy (1.2.2024 -> 01.02.2024),
        raise ValueError if it has another format
        """
        text = self._storno_to_str(value, "Rechnungsdatum").strip()
        try:
            return datetime.strptime(text, GERMAN_DATE).strftime(GERMAN_DATE)
        except ValueError:
            raise ValueError(
                f"Storno: Rechnungsdatum '{text}' muss das Format TT.MM.JJJJ haben."
            )

    def _find_storno_row(self, code_spalte: str) -> any:
        """return index of first row with a storno code in code_spalte, else None"""
        for idx, value in self.daten[code_spalte].items():
            if self._storno_code(value) is not None:
                return idx
        return None

    def get_storno_values(
        self,
        spalte: str = STORNO_DEFAULT_SPALTE,
        zeile: str = None,
        mgmnt: Steuerung = None,
    ) -> list | None:
        """
        return None or [text, code, invoice number, invoice date] of the
        invoice to cancel. The 4 fields are in the 4 columns starting at spalte.
        Without zeile (or mgmnt.storno_zeile, spalte is then mgmnt.storno_spalte)
        the first row with a storno code (field 2) is searched.
        An empty invoice number (field 3) means no storno: None.
        With an invoice number, an empty date or (with zeile) an invalid code
        raises ValueError.
        """
        if self.daten is None:
            return None
        if mgmnt and mgmnt.storno_zeile:
            spalte, zeile = mgmnt.storno_spalte, mgmnt.storno_zeile
        columns = self._get_storno_columns(spalte)
        row = int(zeile) if zeile else self._find_storno_row(columns[1])
        if row is None:
            return None
        return self._read_storno_row(columns, row)

    def _get_storno_columns(self, spalte: str) -> list:
        """return the 4 storno columns starting at spalte, raise if missing"""
        columns = self._get_tax_values_columns(spalte)
        if len(columns) < 4:
            raise ValueError(self._get_col_err(columns[-1]))
        return columns

    def _read_storno_row(self, columns: list, row: int) -> list | None:
        """
        return [text, code, invoice number, invoice date] of row,
        None if the invoice number is empty (no storno)
        """
        rg_nr = self._get_content_at(columns[2], row)
        if pd.isna(rg_nr) or str(rg_nr).strip() == "":
            return None
        code = self._storno_code(self._get_content_at(columns[1], row))
        if code is None:
            raise ValueError(f"Storno: ungültiger Code in Zeile {row}.")
        text = self._get_content_at(columns[0], row)
        return [
            "" if pd.isna(text) else str(text),
            code,
            self._storno_to_str(rg_nr, "Rechnungsnummer"),
            self._storno_date_to_str(self._get_content_at(columns[3], row)),
        ]

    # Spalten der Positionen, die Zahlen enthalten: Anzahl, Preis, Summe
    NUMBER_COLUMNS = (3, 5, 6)

    def _to_number(self, value: any) -> any:
        """
        convert text like '144,84', '22,00 €' or '1.149,86 €' to float,
        numbers, NaN, None and unreadable text are returned unchanged
        """
        if not isinstance(value, str):
            return value
        text = "".join(value.replace("€", " ").split())
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        try:
            return float(text)
        except ValueError:
            return value

    def _convert_number_columns(self, positions: pd.DataFrame) -> pd.DataFrame:
        """
        convert text numbers in the columns Anzahl, Preis and Summe,
        columns without any text stay untouched
        """
        retval = positions.copy()
        for idx in self.NUMBER_COLUMNS:
            if idx >= len(retval.columns):
                continue
            column = retval.iloc[:, idx]
            if column.map(lambda v: isinstance(v, str)).any():
                retval.isetitem(idx, column.map(self._to_number))
        return retval

    def get_invoice_positions(
        self, spalte: str = "A", search: str = "Pos.", mgmnt: Steuerung = None
    ) -> dict:
        """
        return pandas DataFrame with positions for invoice,
        numbers entered as text with comma are converted to float
        """
        if mgmnt and mgmnt.positionen_zeile:
            columns = [
                mgmnt.pos_spalte,
                mgmnt.dat_spalte,
                mgmnt.desc_spalte,
                mgmnt.anz_spalte,
                mgmnt.typ_spalte,
                mgmnt.preis_spalte,
                mgmnt.sum_spalte,
            ]
            if mgmnt.steuer_spalte:
                columns.append(mgmnt.steuer_spalte)
            positions = self.mapReducePositions(
                self.daten, columns, mgmnt.positionen_zeile
            )
        else:
            positions = self._split_dataframe_by_search_value(spalte, search)
        return self._convert_number_columns(positions)

    def _round(self, value, prec: int) -> decimal.Decimal:
        """round decimal to prec as in excel"""
        precStr = "1." + "0" * prec
        rounded = decimal.Decimal(value + 0.0000000001).quantize(
            decimal.Decimal(precStr), rounding=decimal.ROUND_HALF_UP
        )
        # print("_round:", value, ' = ', rounded)
        return rounded

    def _get_netto_sum(self, spalte: str, search: str, management: Steuerung) -> any:
        netto = None
        if management is not None and management.nettosumme_zeile is not None:
            netto = self._get_content_at(
                management.nettosumme_spalte, management.nettosumme_zeile
            )
        else:
            netto = self.search_cell_right_of(spalte, search)
        if pd.isna(netto):
            raise ValueError("Die Nettosumme darf nicht leer sein.")
        return netto

    def _get_ust_sum(self, spalte: str, search: str, management: Steuerung) -> any:
        ust = None
        if management is not None and management.mwstsumme_zeile is not None:
            ust = self._get_content_at(
                management.mwstsumme_spalte, management.mwstsumme_zeile
            )
        else:
            ust = self.search_cell_right_of(spalte, search)
        if pd.isna(ust):
            raise ValueError("Die MwSt Summe darf nicht leer sein.")
        return ust

    def _get_brutto_sum(self, spalte: str, search: str, management: Steuerung) -> any:
        brutto = None
        if management is not None and management.bruttosumme_zeile is not None:
            brutto = self._get_content_at(
                management.bruttosumme_spalte, management.bruttosumme_zeile
            )
        else:
            brutto = self.search_cell_right_of(spalte, search)
        if pd.isna(brutto):
            raise ValueError("Die Bruttosumme darf nicht leer sein.")
        return brutto

    def get_invoice_sums(
        self,
        spalte: str = "F",
        sum: str = "Summe",
        USt: str = "Umsatzsteuer 19%",
        bruttobetr: str = "Bruttobetrag",
        management: Steuerung = None,
    ):
        """return array of invoice sums"""
        netto = self._get_netto_sum(spalte, sum, management)
        umsatzsteuer = 0
        try:
            umsatzsteuer = self._get_ust_sum(spalte, USt, management)
        except (ValueError, TypeError):
            USt = "Umsatzsteuer"
            umsatzsteuer = self._get_ust_sum(spalte, USt, management)

        brutto = self._get_brutto_sum(spalte, bruttobetr, management)
        return [
            ("Summe netto:", self._round(netto, 2)),
            ("zzgl. Umsatzsteuer:", self._round(umsatzsteuer, 2)),
            ("Bruttobetrag:", self._round(brutto, 2)),
        ]

    def _get_tax_values_start(self, spalte: str, zeile: str, search: str) -> int | None:
        """
        return position of the first row with tax values: zeile if given,
        else the row below search in column spalte (None if not found)
        """
        if zeile:
            try:
                return self.daten.index.get_loc(int(zeile))
            except KeyError:
                raise ValueError(f"Ich konnte die Zeile '{zeile}' nicht finden.")
        arr = self._search_cell_in_column(spalte, search)
        if arr.empty:
            return None
        return self.daten.index.get_loc(arr.index[0]) + 1

    def _get_tax_values_columns(self, spalte: str) -> list:
        """
        return the 4 columns starting at spalte: key, steuersatz, wert, tax
        (shorter if the sheet has not enough columns)
        """
        columns = list(self.daten.columns)
        if spalte not in columns:
            raise ValueError(self._get_col_err(spalte))
        idx = columns.index(spalte)
        return columns[idx : idx + 4]

    def get_tax_values(
        self,
        spalte: str = "E",
        zeile: str = None,
        mgmnt: Steuerung = None,
        search: str = "Umsatzsteueraufschlüsselung:",
    ) -> dict:
        """
        return dict of tax values: starting at spalte the cells of a row are
        key, steuersatz, wert and tax; the rows are read from the first row
        up to the first empty key.
        The first row is zeile (or mgmnt.umsatzsteueraufschluesselung_zeile, spalte is then
        mgmnt.umsatzsteueraufschluesselung_spalte); without zeile it is the row below search
        in column spalte.
        """
        if self.daten is None:
            return {}
        if mgmnt and mgmnt.umsatzsteueraufschluesselung_zeile:
            spalte, zeile = mgmnt.umsatzsteueraufschluesselung_spalte, \
                            mgmnt.umsatzsteueraufschluesselung_zeile
        start = self._get_tax_values_start(spalte, zeile, search)
        if start is None:
            return {}
        columns = self._get_tax_values_columns(spalte)
        if len(columns) < 4:
            return {}
        return self._collect_tax_values(start, columns)

    def _collect_tax_values(self, start: int, columns: list) -> dict:
        """Collect tax values from the rows beginning at position start."""
        retval = {}
        for idx in self.daten.index[start:]:
            key = self.daten.at[idx, columns[0]]
            if pd.isna(key):
                break
            retval[key] = [self.daten.at[idx, col] for col in columns[1:]]
        return retval
