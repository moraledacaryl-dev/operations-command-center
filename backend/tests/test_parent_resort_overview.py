from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.services.parent_resort_overview import overview_projection, parent_overview_allowed


NOW = datetime(2026, 12, 28, 9, 45, tzinfo=timezone.utc)
ENV = {"PARENT_RESORT_OVERVIEW_ENABLED": "true", "PARENT_RESORT_OVERVIEW_USER_IDS": "21,22"}


def source(coverage, **fields):
    return {"coverage": coverage, "property_id": "253718", "business_date": "2026-12-28",
            "observed_at": NOW.isoformat(), **fields}


def test_parent_grant_is_exact_role_id_and_active_default_off():
    viewer = SimpleNamespace(id=21, role="resort_viewer", is_active=True)
    assert not parent_overview_allowed(viewer, env={})
    assert parent_overview_allowed(viewer, env=ENV)
    for user in (SimpleNamespace(id=23, role="resort_viewer", is_active=True),
                 SimpleNamespace(id=21, role="staff", is_active=True),
                 SimpleNamespace(id=21, role="owner", is_active=True),
                 SimpleNamespace(id=21, role="resort_viewer", is_active=False)):
        assert not parent_overview_allowed(user, env=ENV)
    assert not parent_overview_allowed(viewer, env={**ENV, "PARENT_RESORT_OVERVIEW_USER_IDS": "21,x"})


def test_missing_and_partial_sources_never_invent_zero_or_occupancy():
    result = overview_projection(now=NOW, mirror={"coverage": "partial_booking_mirror",
        "complete_manifest_verified": False, "business_date": "2026-12-28",
        "fetched_at": NOW.isoformat(), "rows": [{"schedule": "arrival", "guest_name": "PRIVATE"}]})
    assert result["rooms"]["reported_arrivals"]["value"] == 1
    assert result["rooms"]["reported_arrivals"]["state"] == "reported"
    assert result["rooms"]["reported_departures"]["value"] is None
    assert result["rooms"]["occupied"]["value"] is None
    assert result["pool"]["payments"]["cash"]["verified"]["value"] is None
    assert "PRIVATE" not in str(result)


def test_verified_zero_and_exact_separate_sales():
    result = overview_projection(
        now=NOW,
        pool_count=source("complete_security_admissions", security_admissions=12),
        pool_payment=source("complete_pool_receipt_evidence", currency="PHP", cash_submitted_centavos=250000, cash_verified_centavos=240000,
                            pending_receipt_count=1, account_number="PRIVATE"),
        chiller=source("complete_chiller_sales", currency="PHP", confirmed_sales_centavos=0, pending_sale_count=0),
        ice_cream=source("complete_ice_cream_sales", currency="PHP", confirmed_sales_centavos=10925, pending_sale_count=2),
    )
    assert result["pool"]["admissions"]["value"] == 12
    assert result["pool"]["payments"]["cash"]["verified"]["value"] == 240000
    assert result["chiller"]["sales"]["value"] == 0
    assert result["ice_cream"]["sales"]["value"] == 10925
    assert result["ice_cream"]["pending"]["value"] == 2
    assert "PRIVATE" not in str(result)


def test_source_scope_stale_future_wrong_currency_and_wrong_category_rejected():
    stale = source("complete_security_admissions", security_admissions=17,
                   observed_at=(NOW - timedelta(minutes=3)).isoformat())
    wrong_category = source("complete_chiller_sales", currency="PHP", confirmed_sales_centavos=300)
    wrong_property = source("complete_chiller_sales", currency="PHP", confirmed_sales_centavos=300, property_id="1")
    result = overview_projection(now=NOW, pool_count=stale,
        pool_payment=source("complete_pool_receipt_evidence", currency="USD", cash_submitted_centavos=123, cash_verified_centavos=123),
        chiller=wrong_property, ice_cream=wrong_category,
        actual_rooms=source("verified_actual_room_state", occupied_room_count=1,
                            observed_at=(NOW + timedelta(seconds=1)).isoformat()))
    assert result["pool"]["admissions"]["state"] == "stale"
    assert result["pool"]["admissions"]["value"] is None
    assert result["pool"]["payments"]["cash"]["verified"]["value"] is None
    assert result["rooms"]["occupied"]["value"] is None
    assert result["chiller"]["sales"]["value"] is None
    assert result["ice_cream"]["sales"]["value"] is None


def test_count_and_amount_require_strict_integer_not_boolean_or_float():
    result = overview_projection(now=NOW,
        pool_count=source("complete_security_admissions", security_admissions=True),
        chiller=source("complete_chiller_sales", currency="PHP", confirmed_sales_centavos=12.5))
    assert result["pool"]["admissions"]["value"] is None
    assert result["chiller"]["sales"]["value"] is None

def test_pool_submitted_verified_subsets_and_no_method_guess():
    result = overview_projection(now=NOW, pool_payment=source(
        "complete_pool_receipt_evidence", currency="PHP",
        cash_submitted_centavos=200, cash_verified_centavos=100,
        gcash_submitted_centavos=100, gcash_verified_centavos=200,
        pending_receipt_count=1))
    assert result["pool"]["payments"]["cash"]["submitted"]["value"] == 200
    assert result["pool"]["payments"]["cash"]["verified"]["value"] == 100
    assert result["pool"]["payments"]["gcash"]["submitted"]["value"] is None
    assert result["pool"]["payments"]["bank"]["submitted"]["value"] is None


def test_tender_age_quantities_only_from_exact_source_and_verified_subsets():
    result = overview_projection(now=NOW, pool_payment=source(
        "complete_pool_receipt_evidence", currency="PHP",
        cash_submitted_centavos=25000, cash_verified_centavos=10000,
        cash_submitted_adults=4, cash_verified_adults=2,
        cash_submitted_kids=3, cash_verified_kids=4,
        gcash_submitted_centavos=8000,
    ))["pool"]["payments"]
    assert result["cash"]["admissions"]["submitted_adults"]["value"] == 4
    assert result["cash"]["admissions"]["verified_adults"]["value"] == 2
    assert result["cash"]["admissions"]["submitted_kids"]["value"] is None
    assert result["cash"]["admissions"]["verified_kids"]["value"] is None
    assert result["gcash"]["admissions"]["submitted_adults"]["value"] is None
    assert result["gcash"]["admissions"]["submitted_kids"]["value"] is None


def test_room_registry_is_exact_scoped_mapped_subset_or_complete_with_no_occupancy():
    evidence = source("verified_mapped_room_subset", catalog_verified_at=(NOW-timedelta(hours=1)).isoformat(),
                      physical_room_count=2, room_names=["Fictional room A","Fictional room B"],
                      guest_name="PRIVATE GUEST", booking_ref="PRIVATE BOOKING")
    result = overview_projection(now=NOW, room_registry=evidence)["rooms"]
    assert result["registry"]["mapped"]["value"] == 2
    assert result["registry"]["complete"] is False
    assert result["registry"]["names"] == ["Fictional room A","Fictional room B"]
    assert result["total"]["value"] is None and result["occupied"]["value"] is None
    assert "PRIVATE" not in str(result)
    complete = overview_projection(now=NOW, room_registry={**evidence,"coverage":"complete_verified_room_registry"})["rooms"]
    assert complete["total"]["value"] == 2 and complete["occupied"]["value"] is None
    stale = overview_projection(now=NOW, room_registry={**evidence,"catalog_verified_at":(NOW-timedelta(hours=24)).isoformat()})["rooms"]
    assert stale["registry"]["mapped"]["state"] == "stale" and stale["registry"]["names"] is None
    wrong = overview_projection(now=NOW, room_registry={**evidence,"property_id":"999"})["rooms"]
    assert wrong["registry"] is None
    duplicate = overview_projection(now=NOW, room_registry={**evidence,"room_names":["A","a"]})["rooms"]
    assert duplicate["registry"] is None


def test_reported_in_house_uses_exact_linked_accounting_status_without_double_count():
    rows = [
        {"schedule":"arrival","accounting_status":"confirmed","accounting_booking_ref":"BOOK-1"},
        {"schedule":"arrival","accounting_status":"checked_in","accounting_booking_ref":"BOOK-2"},
        {"schedule":"arrival","accounting_status":"confirmed","accounting_booking_ref":"BOOK-3"},
        {"schedule":"overnight","accounting_status":"confirmed","accounting_booking_ref":"BOOK-4"},
        {"schedule":"overnight","accounting_status":"checked_in","accounting_booking_ref":"BOOK-5"},
        {"schedule":"checkout","accounting_status":"confirmed","accounting_booking_ref":"BOOK-6"},
        {"schedule":"checkout","accounting_status":"checked_out","accounting_booking_ref":"BOOK-7"},
        {"schedule":"overnight","accounting_status":"checked_out","accounting_booking_ref":"BOOK-8"},
        {"schedule":"arrival","accounting_booking_ref":"BOOK-9","guest_name":"PRIVATE"},
    ]
    mirror = {"coverage":"partial_booking_mirror","complete_manifest_verified":False,"business_date":"2026-12-28",
              "fetched_at":NOW.isoformat(),"rows":rows}
    result = overview_projection(now=NOW, mirror=mirror)["rooms"]
    assert result["reported_in_house"]["value"] == 5
    assert result["reported_in_house"]["state"] == "reported"
    assert result["occupied"]["value"] is None
    assert "BOOK-" not in str(result) and "PRIVATE" not in str(result)
    # Accounting list also includes checked-in records due to leave today,
    # and a checked-in arrival counts once, never in two cohorts.
    checkout = {"schedule":"checkout","accounting_status":"checked_in","accounting_booking_ref":"BOOK-10"}
    result = overview_projection(now=NOW,mirror={**mirror,"rows":[*rows,checkout]})["rooms"]
    assert result["reported_in_house"]["value"] == 6
    duplicate = overview_projection(now=NOW,mirror={**mirror,"rows":[*rows,rows[0]]})["rooms"]
    assert duplicate["reported_in_house"]["value"] is None
    missing = overview_projection(now=NOW,mirror={**mirror,"rows":[rows[-1]]})["rooms"]
    assert missing["reported_in_house"]["value"] is None
    zero = overview_projection(now=NOW,mirror={**mirror,"rows":[rows[5],rows[6]]})["rooms"]
    assert zero["reported_in_house"]["value"] is None


def test_reported_booked_physical_subset_never_implies_available_or_occupied():
    evidence=source("complete_verified_room_registry",catalog_verified_at=(NOW-timedelta(hours=1)).isoformat(),
                    physical_room_count=3,room_names=["Fictional A","Fictional B","Fictional C"],
                    booked_rooms={"coverage":"reported_booked_physical_subset","count":2,
                                  "names":["Fictional B","Fictional C"],
                                  "oldest_mirrored_at":(NOW-timedelta(hours=2)).isoformat(),
                                  "guest_name":"PRIVATE"})
    rooms=overview_projection(now=NOW,room_registry=evidence)["rooms"]
    assert rooms["total"]["value"]==3
    assert rooms["registry"]["booked"]["value"]==2
    assert rooms["registry"]["booked"]["state"]=="reported"
    assert rooms["registry"]["booked_names"]==["Fictional B","Fictional C"]
    assert rooms["available"]["value"] is None and rooms["occupied"]["value"] is None
    assert "PRIVATE" not in str(rooms)
    for update in ({"count":4},{"count":0},{"names":["Fictional B","Private guest"]},
                   {"names":["Fictional B","Fictional B"]},
                   {"oldest_mirrored_at":(NOW-timedelta(hours=24)).isoformat()}):
        rooms=overview_projection(now=NOW,room_registry={**evidence,"booked_rooms":{**evidence["booked_rooms"],**update}})["rooms"]
        assert rooms["registry"]["booked"]["value"] is None
        assert rooms["registry"]["booked_names"] is None

def test_authoritative_booked_room_proof_complete_zero_stale_and_legacy_isolation():
    names=[f"Fictional {n}" for n in "ABCDEFGH"]
    booked={"coverage":"verified_booked_physical_rooms","state":"verified","count":6,
            "names":names[:6],"verified_at":(NOW-timedelta(minutes=3)).isoformat(),
            "guest_name":"PRIVATE"}
    evidence=source("complete_verified_room_registry",catalog_verified_at=(NOW-timedelta(hours=1)).isoformat(),
                    physical_room_count=8,room_names=names,booked_rooms=booked)
    def read(changes=None,root=None):
        r={**evidence,**(root or {}),"booked_rooms":{**booked,**(changes or {})}}
        return overview_projection(now=NOW,room_registry=r)["rooms"]
    rooms=read()
    assert rooms["registry"]["booked"]["state"]=="verified"
    assert rooms["registry"]["booked"]["value"]==6
    assert rooms["registry"]["booked_names"]==names[:6]
    assert rooms["available"]["value"] is None and rooms["occupied"]["value"] is None
    assert "PRIVATE" not in str(rooms)
    zero=read({"count":0,"names":[]})
    assert zero["registry"]["booked"]["value"]==0 and zero["registry"]["booked_names"]==[]
    for changes in ({"state":"stale"}, {"verified_at":(NOW-timedelta(minutes=10)).isoformat()}):
        r=read(changes)["registry"]
        assert r["booked"]["state"]=="stale" and r["booked"]["value"] is None and r["booked_names"] is None
    for changes in ({"count":9}, {"count":0}, {"state":"reported"}, {"names":names[:5]+["Unknown"]},
                    {"names":names[:5]+[names[0]]}, {"verified_at":(NOW+timedelta(seconds=1)).isoformat()}):
        assert read(changes)["registry"]["booked"]["value"] is None
    assert read(root={"coverage":"verified_mapped_room_subset"})["registry"]["booked"]["value"] is None
