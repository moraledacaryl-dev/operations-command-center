"""Pool admission count/reconciliation domain contract; no routes or postings.

This source-only foundation is intentionally not mounted. A later adapter must
supply reviewed named identities, atomic persistence, approved windows and one
authoritative receipt projection. Nothing here grants cross-app access.
"""
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from uuid import UUID
from zoneinfo import ZoneInfo

MANILA = ZoneInfo("Asia/Manila")
MAX_COUNT = 100_000
MAX_AMOUNT = 10_000_000_000  # integer centavos, bounded for safe aggregation


class RuleError(ValueError):
    pass


class Side(str, Enum):
    SECURITY = "security"
    RECEPTION = "reception"


class Category(str, Enum):
    ADULT = "chargeable_adult"
    CHILD = "chargeable_child"
    OTHER_PAID = "other_chargeable"
    INCLUDED_GUEST = "included_guest"
    COMPLIMENTARY = "complimentary"
    REENTRY = "reentry"
    VISITOR = "non_chargeable_visitor"
    UNKNOWN = "unknown"


CHARGEABLE = (Category.ADULT, Category.CHILD, Category.OTHER_PAID)


def checked_int(value: int, minimum: int, maximum: int, label: str) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise RuleError(label)
    return value


def text(value: str, limit: int, label: str) -> str:
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise RuleError(label)
    return value.strip()


def identifier(value: str, limit: int, label: str) -> str:
    if text(value, limit, label) != value or not value.isprintable():
        raise RuleError(label)
    return value


def utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise RuleError("A timezone-aware instant is required.")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class Window:
    key: str
    business_date: date
    starts_at: datetime
    ends_at: datetime
    submit_until: datetime

    def __post_init__(self):
        identifier(self.key, 120, "Invalid reviewed window.")
        if type(self.business_date) is not date:
            raise RuleError("Invalid business date.")
        start, end, submit = (utc(v) for v in (self.starts_at, self.ends_at, self.submit_until))
        if start.astimezone(MANILA).date() != self.business_date:
            raise RuleError("The reviewed window does not match its Manila business date.")
        if not start < end <= start + timedelta(days=1) or not end <= submit <= end + timedelta(hours=4):
            raise RuleError("Invalid reviewed window bounds.")


@dataclass(frozen=True)
class Actor:
    """Trusted server-resolved identity; NEVER build from client role or IDs."""
    account_id: str
    staff_id: str
    side: Side | None
    owner: bool = False

    def __post_init__(self):
        identifier(self.account_id, 120, "Missing named account.")
        identifier(self.staff_id, 120, "Missing reviewed staff identity.")
        if type(self.owner) is not bool or (self.owner and self.side is not None) or (
            not self.owner and not isinstance(self.side, Side)
        ):
            raise RuleError("Invalid actor scope.")


@dataclass(frozen=True)
class Command:
    request_id: UUID
    expected_revision: int
    expected_account: str
    action: str  # change | submit | owner_correction
    category: Category | None = None
    delta: int = 0
    reason: str = ""

    def __post_init__(self):
        if not isinstance(self.request_id, UUID):
            raise RuleError("Invalid request ID.")
        checked_int(self.expected_revision, 0, MAX_COUNT, "Invalid count revision.")
        identifier(self.expected_account, 120, "Missing expected account.")
        if self.action not in ("change", "submit", "owner_correction"):
            raise RuleError("Unknown count action.")
        if not isinstance(self.reason, str) or len(self.reason.strip()) > 500:
            raise RuleError("Invalid correction reason.")
        if self.action == "submit":
            if self.category is not None or type(self.delta) is not int or self.delta != 0 or self.reason:
                raise RuleError("Submitting a count does not edit counts.")
        else:
            if not isinstance(self.category, Category):
                raise RuleError("Choose an admission category.")
            checked_int(self.delta, -100, 100, "Invalid admission change.")
            if self.delta == 0:
                raise RuleError("A count change cannot be zero.")
            if self.delta < 0 or self.action == "owner_correction":
                text(self.reason, 500, "A reason is required for corrections.")


@dataclass(frozen=True)
class Event:
    actor: Actor
    command: Command
    at: datetime


@dataclass(frozen=True)
class Ledger:
    window: Window
    side: Side
    events: tuple[Event, ...] = ()

    @property
    def revision(self):
        return len(self.events)

    @property
    def submitted(self):
        return any(e.command.action == "submit" for e in self.events)

    def totals(self, *, corrected=False):
        counts = {c: 0 for c in Category}
        for event in self.events:
            command = event.command
            if command.action == "change" or (corrected and command.action == "owner_correction"):
                counts[command.category] += command.delta
        return counts


def _authorized(ledger: Ledger, actor: Actor, *, owner_action=False):
    if owner_action:
        if not actor.owner:
            raise RuleError("Independent owner review is required.")
    elif actor.owner or actor.side != ledger.side:
        raise RuleError("You can only access your own independent count.")


def apply(ledger: Ledger, actor: Actor, command: Command, now: datetime) -> Ledger:
    """Return a new ledger, never mutate original. Persist with an atomic CAS.

    The persistence adapter must globally bind request UUID to actor + window +
    side + payload and enforce unique revision. This prevents stale retries
    across windows or sides; the local check handles same-ledger replay.
    """
    _authorized(ledger, actor, owner_action=command.action == "owner_correction")
    if command.expected_account != actor.account_id:
        raise RuleError("Account changed. Reopen Pool Count.")
    now = utc(now)
    for previous in ledger.events:
        if previous.command.request_id == command.request_id:
            if previous.actor != actor or previous.command != command:
                raise RuleError("This request ID was already used.")
            return ledger  # exact same command, even after submission
    if command.expected_revision != ledger.revision:
        raise RuleError("Count changed. Refresh before trying again.")
    if command.action == "owner_correction":
        if not ledger.submitted:
            raise RuleError("Submit the original count before reviewing a correction.")
        if any((e.actor.account_id == actor.account_id or e.actor.staff_id == actor.staff_id)
               and not e.actor.owner for e in ledger.events):
            raise RuleError("The owner reviewer must be independent of the original count.")
    elif ledger.submitted:
        raise RuleError("Count submitted. Ask the owner to review corrections.")
    elif command.action == "change" and not utc(ledger.window.starts_at) <= now < utc(ledger.window.ends_at):
        raise RuleError("That admission window is closed.")
    elif command.action == "submit" and not utc(ledger.window.ends_at) <= now <= utc(ledger.window.submit_until):
        raise RuleError("The window is not ready for submission or the submission period expired.")
    if command.category is not None:
        current = ledger.totals(corrected=command.action == "owner_correction")
        checked_int(current[command.category] + command.delta, 0, MAX_COUNT, "Count cannot be negative or excessive.")
        checked_int(sum(current.values()) + command.delta, 0, MAX_COUNT, "Total count is excessive.")
    if ledger.events and now < utc(ledger.events[-1].at):
        raise RuleError("Count clock needs review.")
    return replace(ledger, events=ledger.events + (Event(actor, command, now),))


def staff_view(ledger: Ledger, actor: Actor) -> dict:
    _authorized(ledger, actor)
    # Neither the other count, payment quantities, amounts nor owner adjustments
    # are in this response. The submitted original tally remains intact.
    return {
        "window": ledger.window.key, "business_date": ledger.window.business_date.isoformat(),
        "side": ledger.side.value, "submitted": ledger.submitted,
        "revision": ledger.revision if not ledger.submitted else next(
            i + 1 for i, event in enumerate(ledger.events) if event.command.action == "submit"
        ),
        "counts": {k.value: v for k, v in ledger.totals().items()},
    }


@dataclass(frozen=True)
class AdmissionLine:
    line_id: str
    category: Category
    quantity: int
    unused_refunded: int = 0

    def __post_init__(self):
        identifier(self.line_id, 160, "Missing canonical receipt line ID.")
        if not isinstance(self.category, Category) or self.category not in CHARGEABLE:
            raise RuleError("Receipt admission category is not a reviewed chargeable type.")
        checked_int(self.quantity, 1, MAX_COUNT, "Invalid admission quantity.")
        checked_int(self.unused_refunded, 0, self.quantity, "Invalid unused refund quantity.")


@dataclass(frozen=True)
class PoolReceipt:
    """One canonical, uniquely allocated pool receipt, never a ledger total.

    The adapter must certify that each quantity entitles a first entry in
    this window, and separately verify a refund was UNUSED before decrementing
    admission quantity. A later monetary refund is not an unused admission.
    """
    receipt_id: str
    lines: tuple[AdmissionLine, ...]
    gross_centavos: int
    discount_centavos: int
    cash_received: int
    online_received: int
    cash_refunded: int = 0
    online_refunded: int = 0
    status: str = "settled"  # settled | void_before_entry | unresolved

    def __post_init__(self):
        identifier(self.receipt_id, 160, "Missing canonical receipt ID.")
        if (not isinstance(self.lines, tuple) or not self.lines or
                any(not isinstance(line, AdmissionLine) for line in self.lines) or
                len({line.line_id for line in self.lines}) != len(self.lines)):
            raise RuleError("Missing or duplicate receipt lines.")
        for amount in (self.gross_centavos, self.discount_centavos, self.cash_received,
                       self.online_received, self.cash_refunded, self.online_refunded):
            checked_int(amount, 0, MAX_AMOUNT, "Invalid confirmed PHP amount.")
        if self.status not in ("settled", "void_before_entry", "unresolved"):
            raise RuleError("Unknown receipt evidence state.")
        if self.status == "settled":
            if self.cash_received + self.online_received != self.gross_centavos - self.discount_centavos:
                raise RuleError("Pool tender allocation does not balance.")
            if self.cash_received + self.online_received == 0:
                raise RuleError("No paid admission exists on a zero-value receipt.")
            if self.cash_refunded > self.cash_received or self.online_refunded > self.online_received:
                raise RuleError("Refund exceeds allocated tender.")
            if any(line.unused_refunded for line in self.lines) and not self.cash_refunded + self.online_refunded:
                raise RuleError("Unused refunded admissions lack refund evidence.")
        elif self.status == "void_before_entry":
            if any((self.cash_received, self.online_received, self.cash_refunded, self.online_refunded)):
                raise RuleError("Voided receipt has unsettled money.")


@dataclass(frozen=True)
class ReceiptSnapshot:
    # One independently approved source. Do not merge POS with mirrored Accounting.
    source: str
    window_key: str
    starts_at: datetime
    ends_at: datetime
    fetched_at: datetime
    mapping_revision: str
    complete: bool
    receipts: tuple[PoolReceipt, ...]


def _payment_evidence(window: Window, snapshot: ReceiptSnapshot | None, now: datetime):
    if snapshot is None:
        return None, "No verified pool receipt source."
    try:
        if snapshot.source not in ("pos_order_lines", "accounting_admission_receipts"):
            raise RuleError("The canonical receipt source is not approved.")
        identifier(snapshot.mapping_revision, 160, "Pool item mapping is not verified.")
        if snapshot.complete is not True:
            raise RuleError("Receipt source is incomplete.")
        if snapshot.window_key != window.key or utc(snapshot.starts_at) != utc(window.starts_at) or utc(snapshot.ends_at) != utc(window.ends_at):
            raise RuleError("Receipt evidence does not cover the same reviewed window.")
        fetched = utc(snapshot.fetched_at)
        if not utc(window.ends_at) <= fetched <= now or now - fetched > timedelta(minutes=10):
            raise RuleError("Receipt source is stale or the window is incomplete.")
        if not isinstance(snapshot.receipts, tuple) or any(not isinstance(r, PoolReceipt) for r in snapshot.receipts):
            raise RuleError("Invalid receipt projection.")
        ids = [r.receipt_id for r in snapshot.receipts]
        if len(ids) != len(set(ids)):
            raise RuleError("Duplicate receipts in the source.")
        quantities = {c: 0 for c in CHARGEABLE}
        by_tender = {method: {c.value: 0 for c in CHARGEABLE} for method in ("cash", "online")}
        unused_refunded = {c: 0 for c in CHARGEABLE}
        tender = {key: 0 for key in ("cash_received", "online_received", "cash_refunded", "online_refunded")}
        for receipt in snapshot.receipts:
            if receipt.status == "unresolved":
                raise RuleError("Receipt eligibility, mixed tender, or refund needs review.")
            if receipt.status == "void_before_entry":
                continue
            # Never allocate mixed receipts by price or by tender proportion.
            if receipt.cash_received and receipt.online_received:
                by_tender = None
            method = "cash" if receipt.cash_received else "online"
            for line in receipt.lines:
                if by_tender is not None:
                    by_tender[method][line.category.value] += line.quantity - line.unused_refunded
                quantities[line.category] += line.quantity - line.unused_refunded
                unused_refunded[line.category] += line.unused_refunded
            for key in tender:
                tender[key] += getattr(receipt, key)
        checked_int(sum(quantities.values()), 0, MAX_COUNT, "Receipt admission quantity is excessive.")
        for amount in tender.values():
            checked_int(amount, 0, MAX_AMOUNT, "Receipt tender total is excessive.")
        return {
            "quantities": {k.value: v for k, v in quantities.items()},
            "quantities_by_tender": by_tender,
            "tender_centavos": tender,
            "unused_refunded_quantities": {k.value: v for k, v in unused_refunded.items()},
            "net_cash_centavos": tender["cash_received"] - tender["cash_refunded"],
            "net_online_centavos": tender["online_received"] - tender["online_refunded"],
            "source": snapshot.source, "mapping_revision": snapshot.mapping_revision,
            "fetched_at": fetched.isoformat(),
        }, None
    except (RuleError, AttributeError, TypeError):
        return None, "Pool receipt evidence needs review."


def owner_review(security: Ledger, reception: Ledger, actor: Actor,
                 snapshot: ReceiptSnapshot | None, now: datetime) -> dict:
    _authorized(security, actor, owner_action=True)
    if (security.side != Side.SECURITY or reception.side != Side.RECEPTION or
            security.window != reception.window):
        raise RuleError("Both independent counts must cover the exact reviewed window.")
    if any((event.actor.staff_id == actor.staff_id or event.actor.account_id == actor.account_id)
           and not event.actor.owner for ledger in (security, reception) for event in ledger.events):
        raise RuleError("The owner reviewer must be independent of the original counts.")
    now = utc(now)
    first, second = (ledger.totals(corrected=True) for ledger in (security, reception))
    # A single cross-role employee (including alternate local logins) must not
    # certify both observations. Owner review requires independent evidence.
    identities = [{e.actor.staff_id for e in ledger.events if not e.actor.owner}
                  for ledger in (security, reception)]
    local_ids = [{e.actor.account_id for e in ledger.events if not e.actor.owner}
                 for ledger in (security, reception)]
    independent = bool(not identities[0] & identities[1] and not local_ids[0] & local_ids[1])
    counts_diff = {k.value: first[k] - second[k] for k in Category}
    evidence, unavailable_reason = _payment_evidence(security.window, snapshot, now)
    result = {
        "status": "review_required", "both_submitted": security.submitted and reception.submitted,
        "independent": independent,
        "count_difference": counts_diff,
        "security_original": {k.value: v for k, v in security.totals().items()},
        "reception_original": {k.value: v for k, v in reception.totals().items()},
        "security_corrected": {k.value: v for k, v in first.items()},
        "reception_corrected": {k.value: v for k, v in second.items()},
        "payment_evidence": evidence, "payment_unavailable_reason": unavailable_reason,
        "security_minus_paid": None, "reception_minus_paid": None,
    }
    if not result["both_submitted"] or not independent or first[Category.UNKNOWN] or second[Category.UNKNOWN] or evidence is None:
        return result
    for name, counts in (("security_minus_paid", first), ("reception_minus_paid", second)):
        result[name] = {k.value: counts[k] - evidence["quantities"][k.value] for k in CHARGEABLE}
    different = any(counts_diff.values()) or any(result["security_minus_paid"].values()) or any(result["reception_minus_paid"].values())
    result["status"] = "difference" if different else "matched"
    return result
