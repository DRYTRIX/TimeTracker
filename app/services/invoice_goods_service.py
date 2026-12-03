"""Goods on a draft invoice: a project's goods moved onto the invoice, and goods of the invoice itself.

A good with a ``project_id`` belongs to its project: on an invoice it is *moved* there (its
``invoice_id`` is set) so one good is never billed twice, and it goes back to the project when it is
taken off, the draft is deleted or the invoice is cancelled. A good without a ``project_id`` was
added to the invoice itself and is deleted with it.

``Invoice.extra_goods`` deletes its goods as orphans, so a good goes back to its project by setting
``invoice_id = None`` directly, never by removing it from that collection. A cancelled invoice keeps
its rows as they are: its project goods stay on it without a project and their projects get copies.
"""

from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Set

from app import db
from app.models import ExtraGood, Invoice, ProjectCost
from app.services.invoice_time_service import InvalidLineValueError, InvoiceNotDraftError, InvoiceTimeService

GOOD_CATEGORIES = ("product", "service", "material", "license", "other")
GOOD_FIELDS = ("name", "description", "sku", "category", "quantity", "unit_price")
MONEY_PLACES = Decimal("0.01")


class InvoiceGoodsService:
    """Add, change and take off the goods of a draft."""

    @staticmethod
    def _require_draft(invoice: Invoice) -> None:
        if invoice.status != "draft":
            raise InvoiceNotDraftError(invoice)

    @staticmethod
    def project_ids(invoice: Invoice) -> Set[int]:
        """Projects of the invoice, as step 1 shows them: its own, those of its entries and of its costs."""
        from app.services.invoice_step_one_service import InvoiceStepOneService

        ids = set(InvoiceStepOneService().draft_selection(invoice).project_ids)
        if invoice.project_id:
            ids.add(invoice.project_id)
        rows = db.session.query(ProjectCost.project_id).filter(ProjectCost.invoice_id == invoice.id).distinct().all()
        ids.update(project_id for (project_id,) in rows if project_id)
        return ids

    def available_goods(self, invoice: Invoice) -> List[ExtraGood]:
        """Goods of the invoice's projects that are on no invoice yet and billable, in any currency."""
        ids = self.project_ids(invoice)
        if not ids:
            return []
        return (
            ExtraGood.query.filter(
                ExtraGood.project_id.in_(ids),
                ExtraGood.invoice_id.is_(None),
                ExtraGood.billable.is_(True),
            )
            .order_by(ExtraGood.name.asc(), ExtraGood.id.asc())
            .all()
        )

    @staticmethod
    def same_currency(good: ExtraGood, invoice: Invoice) -> bool:
        return (good.currency_code or "").upper() == (invoice.currency_code or "").upper()

    def add_project_goods(self, invoice: Invoice, good_ids: Iterable[int]) -> Dict[str, int]:
        """Move goods of the invoice's projects onto the draft. Returns ``added`` and ``skipped``.

        Only goods the draft may take are moved: on one of its projects, on no invoice, billable, in
        the invoice's currency. Any other id is skipped, so adding a good again changes nothing.
        """
        self._require_draft(invoice)
        wanted = {int(i) for i in good_ids}
        allowed = {good.id: good for good in self.available_goods(invoice) if self.same_currency(good, invoice)}
        added = 0
        for good_id in sorted(wanted):
            good = allowed.get(good_id)
            if good is None:
                continue
            good.invoice_id = invoice.id
            added += 1
        db.session.flush()
        invoice.calculate_totals()
        return {"added": added, "skipped": len(wanted) - added}

    def add_good(self, invoice: Invoice, values: Dict, created_by: Optional[int]) -> ExtraGood:
        """Add a good of the invoice itself (no project), in the invoice's currency."""
        self._require_draft(invoice)
        clean = self._values(values, new=True)
        good = ExtraGood(
            name=clean["name"],
            description=clean.get("description"),
            category=clean.get("category") or "product",
            quantity=clean.get("quantity", Decimal("1")),
            unit_price=clean["unit_price"],
            sku=clean.get("sku"),
            invoice_id=invoice.id,
            created_by=created_by,
            currency_code=invoice.currency_code,
        )
        db.session.add(good)
        db.session.flush()
        invoice.calculate_totals()
        return good

    def update_good(self, invoice: Invoice, good: ExtraGood, values: Dict) -> ExtraGood:
        """Change a good on the draft; only the keys present in ``values`` change."""
        self._require_draft(invoice)
        clean = self._values(values, new=False)
        for field, value in clean.items():
            setattr(good, field, value)
        good.update_total()
        db.session.flush()
        invoice.calculate_totals()
        return good

    def remove_good(self, invoice: Invoice, good: ExtraGood) -> str:
        """× on a good: a project's good goes back to its project (``released``), the invoice's own is ``deleted``."""
        self._require_draft(invoice)
        if good.project_id is not None:
            good.invoice_id = None
            result = "released"
        else:
            db.session.delete(good)
            result = "deleted"
        db.session.flush()
        invoice.calculate_totals()
        return result

    @staticmethod
    def sync_currency(invoice: Invoice) -> int:
        """The invoice's own goods take its currency (after step 1 changed it). Returns how many changed."""
        changed = 0
        for good in invoice.extra_goods.filter(ExtraGood.project_id.is_(None)).all():
            if good.currency_code != invoice.currency_code:
                good.currency_code = invoice.currency_code
                changed += 1
        return changed

    @staticmethod
    def carry_to_reissue(invoice: Invoice, draft: Invoice, user_id: Optional[int]) -> None:
        """Reissue: the draft gets the invoice's goods, in their order.

        A good of the invoice itself is copied. A project's good moves to the draft: the cancelled
        invoice keeps this row without a project (its PDF does not change) and the draft gets the
        project's good (``ExtraGood.hand_back``), so it is billed once.
        """
        for good in invoice.extra_goods.order_by(ExtraGood.id.asc()).all():
            if good.project_id is not None:
                db.session.add(good.hand_back(draft.id))
                continue
            db.session.add(
                ExtraGood(
                    name=good.name,
                    description=good.description,
                    category=good.category,
                    quantity=good.quantity,
                    unit_price=good.unit_price,
                    sku=good.sku,
                    invoice_id=draft.id,
                    created_by=user_id or good.created_by,
                    currency_code=good.currency_code,
                    billable=good.billable,
                    stock_item_id=good.stock_item_id,
                )
            )
        db.session.flush()

    @staticmethod
    def _values(values: Dict, *, new: bool) -> Dict:
        """The good's fields from a draft form, checked. Raises ``InvalidLineValueError``."""
        clean: Dict = {}
        if "name" in values or new:
            name = (values.get("name") or "").strip()
            if not name:
                raise InvalidLineValueError("name", "required")
            clean["name"] = name[:200]
        if "description" in values:
            clean["description"] = (values.get("description") or "").strip() or None
        if "sku" in values:
            clean["sku"] = (values.get("sku") or "").strip()[:100] or None
        if "category" in values:
            category = (values.get("category") or "").strip().lower()
            if category not in GOOD_CATEGORIES:
                raise InvalidLineValueError("category", "unknown")
            clean["category"] = category
        if "quantity" in values:
            quantity = InvoiceTimeService.parse_amount(values["quantity"], "quantity", minimum=Decimal("0"))
            clean["quantity"] = quantity.quantize(MONEY_PLACES)
        if "unit_price" in values or new:
            price = InvoiceTimeService.parse_amount(values.get("unit_price"), "unit_price", minimum=Decimal("0"))
            clean["unit_price"] = price.quantize(MONEY_PLACES)
        return clean
