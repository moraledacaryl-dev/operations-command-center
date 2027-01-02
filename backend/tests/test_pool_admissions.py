import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from app.services.pool_admissions import (
    Actor, AdmissionLine, Category, Command, Ledger, PoolReceipt,
    ReceiptSnapshot, RuleError, Side, Window, apply, owner_review, staff_view,
)

START = datetime(2026, 12, 28, 0, tzinfo=timezone.utc)
END = START + timedelta(hours=12)
WINDOW = Window("fictional-day-shift", date(2026, 12, 28), START, END, END + timedelta(hours=1))
SEC = Actor("101", "501", Side.SECURITY)
REC = Actor("102", "502", Side.RECEPTION)
OWNER = Actor("103", "503", None, owner=True)
NOW = END + timedelta(minutes=2)


def change(ledger, actor, category, delta, at=START + timedelta(hours=1), reason=""):
    return apply(ledger, actor, Command(uuid4(), ledger.revision, actor.account_id,
                 "change", category, delta, reason), at)


def close(ledger, actor):
    return apply(ledger, actor, Command(uuid4(), ledger.revision, actor.account_id, "submit"), END)


def counts(side, actor, adult=3, child=2, unknown=0):
    ledger = Ledger(WINDOW, side)
    for category, quantity in ((Category.ADULT, adult), (Category.CHILD, child),
                               (Category.INCLUDED_GUEST, 2), (Category.REENTRY, 1),
                               (Category.COMPLIMENTARY, 1), (Category.VISITOR, 1),
                               (Category.UNKNOWN, unknown)):
        if quantity:
            ledger = change(ledger, actor, category, quantity)
    return close(ledger, actor)


def receipt():
    # Entirely fictional values, not the resort's actual admission prices.
    return PoolReceipt("fiction-1", (AdmissionLine("1", Category.ADULT, 3),
                                    AdmissionLine("2", Category.CHILD, 2)),
                       73000, 3000, 40000, 30000)


def proof(*receipts):
    return ReceiptSnapshot("pos_order_lines", WINDOW.key, START, END, NOW,
                           "approved-fictional-map-v1", True, tuple(receipts))


def split_review(swap=False):
    adult = PoolReceipt("A", (AdmissionLine("A1", Category.ADULT, 2),),
                        30000, 0, 0 if swap else 30000, 30000 if swap else 0)
    child = PoolReceipt("B", (AdmissionLine("B1", Category.CHILD, 3),),
                        30000, 0, 30000 if swap else 0, 0 if swap else 30000)
    return owner_review(counts(Side.SECURITY, SEC, 2, 3), counts(Side.RECEPTION, REC, 2, 3),
                        OWNER, proof(adult, child), NOW)


class PoolAdmissionContractTests(unittest.TestCase):
    def test_equal_value_tenders_preserve_actual_admissions(self):
        for swap in (False, True):
            review = split_review(swap)
            self.assertEqual(review["status"], "matched")
            self.assertEqual(review["security_original"]["included_guest"], 2)
            evidence = review["payment_evidence"]
            self.assertEqual(evidence["net_cash_centavos"], 30000)
            self.assertEqual(evidence["net_online_centavos"], 30000)
            split = evidence["quantities_by_tender"]
            self.assertEqual(split["online" if swap else "cash"],
                             {"chargeable_adult": 2, "chargeable_child": 0, "other_chargeable": 0})
            self.assertEqual(split["cash" if swap else "online"],
                             {"chargeable_adult": 0, "chargeable_child": 3, "other_chargeable": 0})

    def test_mixed_receipt_has_no_inferred_split(self):
        result = owner_review(counts(Side.SECURITY, SEC), counts(Side.RECEPTION, REC),
                              OWNER, proof(receipt()), NOW)
        self.assertIsNone(result["payment_evidence"]["quantities_by_tender"])

    def test_blind_response_and_owner_review(self):
        sec, rec = counts(Side.SECURITY, SEC), counts(Side.RECEPTION, REC)
        view = staff_view(sec, SEC)
        self.assertEqual(view["counts"]["chargeable_adult"], 3)
        self.assertEqual(set(view), {"window", "business_date", "side", "submitted", "revision", "counts"})
        for ledger, actor in ((sec, REC), (rec, SEC), (sec, OWNER)):
            with self.assertRaises(RuleError):
                staff_view(ledger, actor)
        for actor in (SEC, REC):
            with self.assertRaises(RuleError):
                owner_review(sec, rec, actor, proof(receipt()), NOW)
        result = owner_review(sec, rec, OWNER, proof(receipt()), NOW)
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["payment_evidence"]["net_cash_centavos"], 40000)
        self.assertEqual(result["payment_evidence"]["net_online_centavos"], 30000)

    def test_skimming_scenario_count_exceeds_recorded_receipt(self):
        sec, rec = counts(Side.SECURITY, SEC, adult=5), counts(Side.RECEPTION, REC)
        result = owner_review(sec, rec, OWNER, proof(receipt()), NOW)
        self.assertEqual(result["status"], "difference")
        self.assertEqual(result["security_minus_paid"]["chargeable_adult"], 2)
        self.assertEqual(result["reception_minus_paid"]["chargeable_adult"], 0)
        self.assertEqual(result["count_difference"]["chargeable_adult"], 2)
        self.assertNotIn("estimated_missing_money", result)

    def test_independence_rejects_same_canonical_employee_with_two_local_ids(self):
        sec = counts(Side.SECURITY, SEC)
        rec = counts(Side.RECEPTION, Actor("another-login", SEC.staff_id, Side.RECEPTION))
        result = owner_review(sec, rec, OWNER, proof(receipt()), NOW)
        self.assertFalse(result["independent"])
        self.assertEqual(result["status"], "review_required")
        self.assertIsNone(result["security_minus_paid"])

    def test_stale_account_and_scope(self):
        ledger = Ledger(WINDOW, Side.SECURITY)
        command = Command(uuid4(), 0, SEC.account_id, "change", Category.ADULT, 1)
        with self.assertRaises(RuleError):
            apply(ledger, REC, command, START)
        with self.assertRaises(RuleError):
            apply(ledger, Actor("new-account", "505", Side.SECURITY), command, START)
        self.assertEqual(ledger.revision, 0)

    def test_idempotent_retry_changed_request_and_stale_revision(self):
        ledger = Ledger(WINDOW, Side.SECURITY)
        command = Command(uuid4(), 0, SEC.account_id, "change", Category.ADULT, 1)
        changed = apply(ledger, SEC, command, START)
        self.assertIs(apply(changed, SEC, command, START + timedelta(minutes=1)), changed)
        with self.assertRaises(RuleError):
            apply(changed, SEC, replace(command, delta=2), START)
        with self.assertRaises(RuleError):
            apply(changed, SEC, replace(command, request_id=uuid4()), START)
        closed = close(changed, SEC)
        self.assertIs(apply(closed, SEC, command, NOW), closed)
        self.assertEqual(closed.totals()[Category.ADULT], 1)

    def test_tally_submission_and_owner_correction_is_append_only(self):
        ledger = counts(Side.SECURITY, SEC)
        old = staff_view(ledger, SEC)
        adjustment = Command(uuid4(), ledger.revision, OWNER.account_id, "owner_correction",
                             Category.ADULT, -1, "Verified duplicate tally")
        fixed = apply(ledger, OWNER, adjustment, NOW)
        self.assertEqual(fixed.totals()[Category.ADULT], 3)
        self.assertEqual(fixed.totals(corrected=True)[Category.ADULT], 2)
        self.assertEqual(staff_view(fixed, SEC), old)
        self.assertIs(apply(fixed, OWNER, adjustment, NOW), fixed)
        second = replace(adjustment, request_id=uuid4(), expected_revision=fixed.revision, delta=1)
        self.assertEqual(apply(fixed, OWNER, second, NOW).totals(corrected=True)[Category.ADULT], 3)
        with self.assertRaises(RuleError):
            change(fixed, SEC, Category.ADULT, 1, NOW)
        with self.assertRaises(RuleError):
            apply(ledger, SEC, replace(adjustment, expected_account=SEC.account_id), NOW)

    def test_owner_cannot_review_own_original_submission(self):
        sec, rec = counts(Side.SECURITY, SEC), counts(Side.RECEPTION, REC)
        with self.assertRaises(RuleError):
            owner_review(sec, rec, Actor("other-owner", SEC.staff_id, None, True), proof(receipt()), NOW)

    def test_manual_refunds_after_entry_do_not_reduce_guest_count(self):
        sec, rec = counts(Side.SECURITY, SEC), counts(Side.RECEPTION, REC)
        paid = replace(receipt(), cash_refunded=5000)
        result = owner_review(sec, rec, OWNER, proof(paid), NOW)
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["payment_evidence"]["net_cash_centavos"], 35000)
        self.assertEqual(result["payment_evidence"]["quantities"]["chargeable_adult"], 3)
        self.assertEqual(result["payment_evidence"]["unused_refunded_quantities"]["chargeable_adult"], 0)

    def test_unused_refund_and_void_have_distinct_effects(self):
        sec, rec = counts(Side.SECURITY, SEC), counts(Side.RECEPTION, REC)
        refunded = PoolReceipt("fiction-2", (AdmissionLine("1", Category.ADULT, 1, 1),),
                               1000, 0, 1000, 0, 1000, 0)
        voided = PoolReceipt("fiction-3", (AdmissionLine("1", Category.CHILD, 4),),
                             1000, 0, 0, 0, status="void_before_entry")
        result = owner_review(sec, rec, OWNER, proof(receipt(), refunded, voided), NOW)
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["payment_evidence"]["unused_refunded_quantities"]["chargeable_adult"], 1)
        self.assertEqual(result["payment_evidence"]["net_cash_centavos"], 40000)

    def test_no_exact_qty_from_amount_or_note(self):
        with self.assertRaises(RuleError):
            AdmissionLine("bad", Category.ADULT, 1.5)
        with self.assertRaises(RuleError):
            AdmissionLine("bad", Category.ADULT, True)
        with self.assertRaises(RuleError):
            AdmissionLine("bad", Category.INCLUDED_GUEST, 1)
        with self.assertRaises(RuleError):
            replace(receipt(), cash_received=2)
        with self.assertRaises(RuleError):
            PoolReceipt("mixed", (AdmissionLine("1", Category.ADULT, 1),), 1000, 0, 3000, 0)
        with self.assertRaises(RuleError):
            replace(receipt(), lines=(AdmissionLine("1", Category.ADULT, 3),
                                     AdmissionLine("1", Category.CHILD, 2)))
        with self.assertRaises(RuleError):
            replace(receipt(), lines=(AdmissionLine("1", Category.ADULT, 3, 1),))

    def test_missing_stale_incomplete_ambiguous_or_duplicate_source_not_zero(self):
        sec, rec = counts(Side.SECURITY, SEC), counts(Side.RECEPTION, REC)
        verified = proof(receipt())
        for snapshot in (None, replace(verified, complete=False), replace(verified, mapping_revision=""),
                         replace(verified, fetched_at=END - timedelta(seconds=1)),
                         replace(verified, fetched_at=NOW + timedelta(seconds=1)),
                         replace(verified, starts_at=START - timedelta(minutes=1)),
                         replace(verified, source="drawer_total"),
                         proof(receipt(), receipt()), proof(replace(receipt(), status="unresolved"))):
            result = owner_review(sec, rec, OWNER, snapshot, NOW)
            self.assertEqual(result["status"], "review_required")
            self.assertIsNone(result["payment_evidence"])
            self.assertIsNone(result["security_minus_paid"])

    def test_unknown_entry_and_unsubmitted_counts_hold_comparison(self):
        sec, rec = counts(Side.SECURITY, SEC, unknown=1), counts(Side.RECEPTION, REC)
        self.assertEqual(owner_review(sec, rec, OWNER, proof(receipt()), NOW)["status"], "review_required")
        self.assertEqual(owner_review(Ledger(WINDOW, Side.SECURITY), rec, OWNER,
                                      proof(receipt()), NOW)["status"], "review_required")

    def test_verified_no_receipts_is_distinct_from_no_source(self):
        # Counts both explicitly submitted as zero; complete verified source
        # then and only then permits an actual zero payment observation.
        sec = close(Ledger(WINDOW, Side.SECURITY), SEC)
        rec = close(Ledger(WINDOW, Side.RECEPTION), REC)
        self.assertEqual(owner_review(sec, rec, OWNER, proof(), NOW)["status"], "matched")
        self.assertEqual(owner_review(sec, rec, OWNER, None, NOW)["status"], "review_required")

    def test_business_date_window_and_midnight(self):
        night_start = datetime(2026, 12, 28, 15, tzinfo=timezone.utc)
        night_end = night_start + timedelta(hours=4)
        night = Window("fictional-night", date(2026, 12, 28), night_start,
                       night_end, night_end + timedelta(hours=1))
        ledger = Ledger(night, Side.SECURITY)
        ledger = change(ledger, SEC, Category.ADULT, 1, night_start + timedelta(hours=2))
        self.assertEqual(staff_view(ledger, SEC)["business_date"], "2026-12-28")
        with self.assertRaises(RuleError):
            change(ledger, SEC, Category.ADULT, 1, night_end)
        with self.assertRaises(RuleError):
            apply(ledger, SEC, Command(uuid4(), ledger.revision, SEC.account_id, "submit"),
                  night_start)
        with self.assertRaises(RuleError):
            Window("invalid", date(2026, 12, 29), night_start, night_end, night_end)
        with self.assertRaises(RuleError):
            owner_review(ledger, Ledger(WINDOW, Side.RECEPTION), OWNER, None, NOW)

    def test_correction_requires_reason_and_nonnegative_count(self):
        ledger = Ledger(WINDOW, Side.RECEPTION)
        with self.assertRaises(RuleError):
            change(ledger, REC, Category.ADULT, -1)
        with self.assertRaises(RuleError):
            change(ledger, REC, Category.ADULT, -1, reason="mistap")


if __name__ == "__main__":
    unittest.main()
