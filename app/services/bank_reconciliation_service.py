"""Parse bank statements and suggest / confirm matches against open invoices."""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Set, Tuple

import defusedxml.ElementTree as ET
from babel.numbers import get_currency_precision, get_currency_symbol

from app import db
from app.models import Invoice, Settings
from app.models.bank_transaction import BankTransaction
from app.services.payment_service import PaymentService
from app.utils.db import safe_commit
from app.utils.invoice_currency import normalize_currency_code, settings_currency

DEFAULT_AMOUNT_TOLERANCE = Decimal("0.05")

# ISO 20022 CAMT local-name matching (namespaces stripped)
_CAMT_DATE_TAGS = ("BookgDt", "ValDt")
_CAMT_REF_TAGS = ("EndToEndId", "AcctSvcrRef", "TxId", "MndtId", "Ref")
_CAMT_NAME_TAGS = ("Nm",)

_CSV_DELIMITERS = ",;\t"
_DAY_MONTH_YEAR = re.compile(r"(\d{1,2})([./-])(\d{1,2})\2(\d{4})(?!\d)")
# What stands around the number: a sign, a currency sign or code
_CSV_AMOUNT = re.compile(r"([^\d.,]*)([\d.,]+(?:[eE][+-]?\d+)?)([^\d.,]*)")
_AMOUNT_SIGNS = {"": 1, "+": 1, "-": -1, "()": -1}


class BankReconciliationService:
    """Import CAMT.053 / CSV bank lines and reconcile to invoices."""

    def parse_csv(self, content: str, *, account_label: Optional[str] = None) -> List[Dict[str, Any]]:
        """Parse CSV with date, amount, reference, counterparty columns (flexible headers)."""
        return self.read_csv(content, account_label=account_label)[0]

    def read_csv(
        self,
        content: str,
        *,
        account_label: Optional[str] = None,
        default_currency: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, List[Any]]]:
        """Return the rows of a CSV statement and what the user should know about them.

        ``skipped``: numbers of the lines without a readable date or amount. ``amounts`` (line, written,
        read) and ``dates`` (written, read): values that nothing in the file settles.
        """
        notes: Dict[str, List[Any]] = {"skipped": [], "amounts": [], "dates": []}
        for delimiter in _CSV_DELIMITERS:
            reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
            field_map = self._map_csv_headers(reader.fieldnames or [])
            if "date" in field_map and "amount" in field_map:
                break
        else:
            return [], notes

        lines = [(reader.line_num, raw) for raw in reader if any(raw.values())]
        # Clear values settle the unclear ones: 14/03/2026 the date 03/04/2026, 20.50 the amount 1,500
        date_readings = [self._date_readings(raw[field_map["date"]]) for _, raw in lines]
        orders = {next(iter(readings)) for readings in date_readings if len(readings) == 1}
        decimal_signs = {self._decimal_sign(raw[field_map["amount"]]) for _, raw in lines} - {None}

        rows: List[Dict[str, Any]] = []
        for (line, raw), readings in zip(lines, date_readings):
            written_date, written_amount = raw[field_map["date"]], raw[field_map["amount"]]
            currency = normalize_currency_code(raw.get(field_map["currency"])) if field_map.get("currency") else None
            booking = self._parse_date(written_date, day_first=orders != {False})
            amount, settled = self._read_amount(written_amount, decimal_signs, currency or default_currency)
            if booking is None or amount is None:
                notes["skipped"].append(line)
                continue
            # More fields than headings: perhaps 1,500 without quotes
            if not settled or any(raw.get(None) or []):
                notes["amounts"].append((line, written_amount.strip(), amount))
            if len(orders) != 1 and len(set(readings.values())) > 1:
                notes["dates"].append((written_date.strip(), booking))
            reference = (raw.get(field_map["reference"]) or "").strip() if field_map.get("reference") else ""
            counterparty = (raw.get(field_map["counterparty"]) or "").strip() if field_map.get("counterparty") else ""
            rows.append(
                {
                    "account_label": account_label,
                    "booking_date": booking,
                    "amount": amount,
                    "currency": currency,
                    "counterparty": counterparty or None,
                    "reference": reference or None,
                    "raw_payload": dict(raw),
                }
            )
        return rows, notes

    def parse_camt053(
        self,
        content: str,
        *,
        account_label: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Basic CAMT.053 XML parser for Ntry credit/debit entries."""
        try:
            root = ET.fromstring(content)
        except ET.ParseError as exc:
            raise ValueError(f"Invalid CAMT.053 XML: {exc}") from exc

        rows: List[Dict[str, Any]] = []
        for ntry in root.iter():
            if self._local(ntry.tag) != "Ntry":
                continue
            amount_el = None
            cdt_dbt = None
            booking = None
            reference_parts: List[str] = []
            counterparty = None

            for child in ntry.iter():
                local = self._local(child.tag)
                if local == "Amt" and child.text and amount_el is None:
                    amount_el = child
                elif local == "CdtDbtInd" and child.text and cdt_dbt is None:
                    # The entry's own comes first; later ones belong to its charges, interest or details
                    cdt_dbt = child.text.strip().upper()
                elif local in _CAMT_DATE_TAGS:
                    for sub in child.iter():
                        if self._local(sub.tag) == "Dt" and sub.text:
                            booking = self._parse_date(sub.text.strip()) or booking
                            break
                elif local in _CAMT_REF_TAGS and child.text:
                    reference_parts.append(child.text.strip())
                elif local in _CAMT_NAME_TAGS and child.text and counterparty is None:
                    counterparty = child.text.strip()

            if amount_el is None or not amount_el.text:
                continue
            try:
                amount = Decimal(str(amount_el.text).strip().replace(",", ""))
            except (InvalidOperation, ValueError):
                continue
            currency = normalize_currency_code(amount_el.attrib.get("Ccy"))
            if cdt_dbt in ("DBIT", "DEBIT"):
                amount = -abs(amount)
            else:
                amount = abs(amount)
            if booking is None:
                booking = date.today()
            rows.append(
                {
                    "account_label": account_label,
                    "booking_date": booking,
                    "amount": amount,
                    "currency": currency,
                    "counterparty": counterparty,
                    "reference": " ".join(reference_parts)[:255] if reference_parts else None,
                    "raw_payload": {"source": "camt053", "cdt_dbt": cdt_dbt},
                }
            )
        return rows

    def import_rows(self, parsed_rows: List[Dict[str, Any]]) -> List[BankTransaction]:
        created: List[BankTransaction] = []
        default_currency = settings_currency(Settings.get_settings())
        for row in parsed_rows:
            txn = BankTransaction(
                account_label=row.get("account_label"),
                booking_date=row["booking_date"],
                amount=row["amount"],
                currency=row.get("currency") or default_currency,
                counterparty=row.get("counterparty"),
                reference=row.get("reference"),
                raw_payload=row.get("raw_payload"),
                match_status=BankTransaction.MATCH_PENDING,
            )
            db.session.add(txn)
            created.append(txn)
        if created and not safe_commit("bank_txn_import", {"count": len(created)}):
            raise RuntimeError("Could not save bank transactions")
        return created

    def suggest_matches(
        self,
        transaction: BankTransaction,
        *,
        amount_tolerance: Optional[Decimal] = None,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """Suggest open invoices by amount ±tolerance and reference/invoice-number substring.

        Only for money received, and only invoices in the currency of the bank line.
        """
        tolerance = amount_tolerance if amount_tolerance is not None else DEFAULT_AMOUNT_TOLERANCE
        amount = Decimal(transaction.amount)
        if amount <= 0:
            return []
        low = amount - tolerance
        high = amount + tolerance

        open_statuses = ("unpaid", "partially_paid")
        candidates = Invoice.query.filter(Invoice.payment_status.in_(open_statuses)).all()

        ref_haystack = " ".join(filter(None, [transaction.reference or "", transaction.counterparty or ""])).lower()

        scored: List[Tuple[float, Invoice]] = []
        for inv in candidates:
            if not self._same_currency(transaction, inv):
                continue
            outstanding = Decimal(str(inv.outstanding_amount or 0))
            if outstanding <= 0:
                continue
            # Match against outstanding or full total within tolerance
            targets = [outstanding, Decimal(str(inv.total_amount or 0))]
            amount_ok = any(low <= abs(t) <= high for t in targets)
            if not amount_ok:
                continue

            score = 1.0
            inv_num = (inv.invoice_number or "").lower()
            if inv_num and inv_num in ref_haystack:
                score += 5.0
            elif inv_num and any(tok and tok in inv_num for tok in re.split(r"\W+", ref_haystack) if len(tok) >= 4):
                score += 3.0
            # Prefer closer amount
            best_diff = min(abs(abs(t) - amount) for t in targets)
            score += max(0.0, 1.0 - float(best_diff))
            scored.append((score, inv))

        scored.sort(key=lambda x: (-x[0], x[1].id or 0))
        results = []
        for score, inv in scored[:limit]:
            results.append(
                {
                    "invoice_id": inv.id,
                    "invoice_number": inv.invoice_number,
                    "client_name": inv.client_name,
                    "total_amount": float(inv.total_amount or 0),
                    "outstanding_amount": float(inv.outstanding_amount or 0),
                    "currency": inv.currency_code,
                    "score": round(score, 2),
                }
            )
        return results

    def confirm_match(
        self,
        transaction_id: int,
        invoice_id: int,
        *,
        received_by: int,
        amount_tolerance: Optional[Decimal] = None,
    ) -> Dict[str, Any]:
        txn = BankTransaction.query.get(transaction_id)
        if not txn:
            return {"success": False, "message": "Bank transaction not found", "error": "not_found"}
        if txn.match_status != BankTransaction.MATCH_PENDING:
            return {"success": False, "message": "Transaction is not pending", "error": "not_pending"}

        invoice = Invoice.query.get(invoice_id)
        if not invoice:
            return {"success": False, "message": "Invoice not found", "error": "invalid_invoice"}

        # Checked here too: the page may have been opened before the suggestions changed
        pay_amount = Decimal(txn.amount)
        if pay_amount <= 0:
            return {
                "success": False,
                "message": "Only money received can be matched to an invoice",
                "error": "not_incoming",
            }
        if not self._same_currency(txn, invoice):
            return {
                "success": False,
                "message": f"The bank line is in {txn.currency}, the invoice in {invoice.currency_code}",
                "error": "currency_mismatch",
            }

        result = PaymentService().create_payment(
            invoice_id=invoice.id,
            amount=pay_amount,
            payment_date=txn.booking_date,
            received_by=received_by,
            currency=txn.currency or invoice.currency_code,
            method="bank_transfer",
            reference=txn.reference,
            notes=f"Bank reconciliation txn #{txn.id}",
            status="completed",
        )
        if not result.get("success"):
            return result

        payment = result["payment"]
        txn.match_status = BankTransaction.MATCH_MATCHED
        txn.matched_invoice_id = invoice.id
        txn.matched_payment_id = payment.id
        if not safe_commit("bank_txn_confirm", {"txn_id": txn.id, "invoice_id": invoice.id}):
            return {
                "success": False,
                "message": "Payment created but could not update transaction",
                "error": "database_error",
            }

        return {"success": True, "message": "Matched", "transaction": txn, "payment": payment}

    def ignore_transaction(self, transaction_id: int) -> Dict[str, Any]:
        txn = BankTransaction.query.get(transaction_id)
        if not txn:
            return {"success": False, "message": "Bank transaction not found", "error": "not_found"}
        if txn.match_status == BankTransaction.MATCH_MATCHED:
            return {"success": False, "message": "Cannot ignore a matched transaction", "error": "already_matched"}
        txn.match_status = BankTransaction.MATCH_IGNORED
        if not safe_commit("bank_txn_ignore", {"txn_id": txn.id}):
            return {"success": False, "message": "Could not update transaction", "error": "database_error"}
        return {"success": True, "message": "Ignored", "transaction": txn}

    def list_queue(self, status: str = BankTransaction.MATCH_PENDING) -> List[BankTransaction]:
        q = BankTransaction.query
        if status:
            q = q.filter_by(match_status=status)
        return q.order_by(BankTransaction.booking_date.desc(), BankTransaction.id.desc()).all()

    @staticmethod
    def _same_currency(transaction: BankTransaction, invoice: Invoice) -> bool:
        currency = normalize_currency_code(transaction.currency)
        return currency is not None and currency == normalize_currency_code(invoice.currency_code)

    @staticmethod
    def _local(tag: str) -> str:
        if not tag:
            return ""
        if "}" in tag:
            return tag.rsplit("}", 1)[-1]
        return tag

    @staticmethod
    def _map_csv_headers(fieldnames: List[str]) -> Dict[str, str]:
        aliases = {
            "date": {"date", "booking_date", "bookingdate", "value_date", "valuedate", "bookgdt"},
            "amount": {"amount", "amt", "value", "sum"},
            "reference": {"reference", "ref", "remittance", "description", "narration", "memo"},
            "counterparty": {"counterparty", "name", "payer", "payee", "counterpart", "party"},
            "currency": {"currency", "ccy", "curr"},
        }
        normalized = {f: re.sub(r"[^a-z0-9]", "", (f or "").lower()) for f in fieldnames}
        mapping: Dict[str, str] = {}
        for key, names in aliases.items():
            for original, norm in normalized.items():
                if norm in names:
                    mapping[key] = original
                    break
        return mapping

    @staticmethod
    def _date_readings(value: Optional[str]) -> Dict[bool, date]:
        """The possible readings of 03/04/2026: {True: day first, False: month first}."""
        match = _DAY_MONTH_YEAR.match((value or "").strip())
        if not match:
            return {}
        first, separator, second, year = match.groups()
        readings = {}
        for day_first, day, month in ((True, first, second), (False, second, first)):
            try:
                readings[day_first] = date(int(year), int(month), int(day))
            except ValueError:
                continue
        if separator == "." and True in readings:  # 03.04.2026 always has the day first
            return {True: readings[True]}
        return readings

    @classmethod
    def _parse_date(cls, value: Optional[str], day_first: bool = True) -> Optional[date]:
        if not value:
            return None
        readings = cls._date_readings(value)
        if readings:
            return readings.get(day_first) or readings[not day_first]
        text = str(value).strip()
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"):
            try:
                return datetime.strptime(text[:10] if len(text) >= 8 else text, fmt).date()
            except ValueError:
                continue
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None

    @staticmethod
    def _split_amount(value: Optional[str]) -> Tuple[str, str, str]:
        """Split "-€1'250.00" into sign, number and currency ("-", "1250.00", "€"); no number if it is unclear."""
        # split() also knows the no-break spaces
        text = re.sub("['\u2019]", "", "".join((value or "").split())).replace("\u2212", "-")
        match = _CSV_AMOUNT.fullmatch(text)
        if not match:
            return "", "", ""
        around = match[1] + match[3]
        return re.sub(r"[^()+-]", "", around), match[2], re.sub(r"[()+-]", "", around).upper()

    @classmethod
    def _decimal_sign(cls, value: Optional[str]) -> Optional[str]:
        """The decimal sign of an amount that shows it by itself: "." for 20.50 and 1,234,567, None for 1,500."""
        number = cls._split_amount(value)[1]
        last = max(number.rfind("."), number.rfind(","))
        if last < 0:
            return None
        head, sign, tail = number[:last], number[last], number[last + 1 :]
        other = "," if sign == "." else "."
        if other in head or not re.fullmatch(r"\d{3}", tail):
            return sign
        if sign in head:
            return other
        return None if 1 <= len(head) <= 3 and not head.startswith("0") else sign

    @classmethod
    def _read_amount(
        cls, value: Optional[str], decimal_signs: Set[str], currency: Optional[str]
    ) -> Tuple[Optional[Decimal], bool]:
        """The amount, or None, and whether the file settles it. ``decimal_signs``: those seen in the file."""
        sign, number, mark = cls._split_amount(value)
        if mark and mark != currency:
            symbol = get_currency_symbol(currency, "en") if currency else ""
            if mark not in (symbol, re.sub(r"\w", "", symbol)):  # "CA$" or "$" for CAD
                return None, True
        decimal_sign, settled = cls._decimal_sign(value), True
        if decimal_sign is None and re.search("[.,]", number):
            # Three digits after the only sign. If the file does not settle it: 1,500 thousands, 1.500 decimals
            separator, other = (",", ".") if "," in number else (".", ",")
            three_decimals = bool(currency) and get_currency_precision(currency) == 3
            decimals = decimal_signs == {separator} or (
                decimal_signs != {other} and (separator == "." or three_decimals)
            )
            decimal_sign = separator if decimals else other
            settled = decimal_signs == {other} or (three_decimals and decimal_signs == {separator})
        whole, cents = number, ""
        if decimal_sign and decimal_sign in number:
            whole, _, cents = number.rpartition(decimal_sign)
        try:
            amount = Decimal(re.sub("[.,]", "", whole) + ("." + cents if cents else ""))
            return _AMOUNT_SIGNS[sign] * amount, settled
        except (InvalidOperation, KeyError):
            return None, True
