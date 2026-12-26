from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.models import Department, User
from app.services.reception_source_identity import SCOPE_ENV, canonical_staff_id, verified_employee_scope


@pytest.mark.parametrize("raw", [
    None, "", "[]", '{"1":"01"}', '{"01":"1"}', '{"1":1}', '{"1":"2","1":"3"}',
    '{"1":"3","2":"3"}', '{"2147483648":"1"}', '{"1":"9223372036854775808"}',
    '{"1":true}', '{"0":"123"}', '{"1":{"2":"3"}}',
])
def test_invalid_mapping_fails_closed(raw):
    assert verified_employee_scope(raw) == {}


def test_production_requires_explicit_crosswalk_not_legacy_account_id(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv(SCOPE_ENV, raising=False)
    db = Mock()
    db.query.return_value.filter_by.return_value.limit.return_value.all.return_value = [("999",)]
    assert canonical_staff_id(db, 1) is None
    db.query.assert_not_called()
    monkeypatch.setenv(SCOPE_ENV, '{"1":"22","2":"23"}')
    named = SimpleNamespace(is_active=True, email="fictional@example.test", password_hash="configured", department_id=3)
    db.get.side_effect = lambda model, ident: named if model is User and ident == 1 else SimpleNamespace(name="Front Desk") if model is Department and ident == 3 else None
    assert canonical_staff_id(db, 1) == "22"
    assert canonical_staff_id(db, 2) is None
    assert canonical_staff_id(db, 3) is None
    assert canonical_staff_id(db, True) is None
    named.is_active = False
    assert canonical_staff_id(db, 1) is None
    named.is_active = True
    named.email = None
    assert canonical_staff_id(db, 1) is None


def test_configured_scope_requires_current_department(monkeypatch):
    monkeypatch.setenv(SCOPE_ENV, '{"1":"22"}')
    db = Mock()
    named = SimpleNamespace(is_active=True, email="fictional@example.test", password_hash="configured", department_id=3)
    db.get.side_effect = lambda model, ident: named if model is User else SimpleNamespace(name="Cafe")
    db.query.return_value.join.return_value.filter.return_value.first.return_value = None
    assert canonical_staff_id(db, 1) is None
    db.query.return_value.join.return_value.filter.return_value.first.return_value = (1,)
    assert canonical_staff_id(db, 1) == "22"
    monkeypatch.setenv(SCOPE_ENV, '{"1":"22","2":"22"}')
    assert canonical_staff_id(db, 1) is None
