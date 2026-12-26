"""Shared canonical Staff identity guard for named Reception source reads."""
from ..integration_models import ExternalUserIdentity


def canonical_staff_id(db, user_id: int) -> str | None:
    links = db.query(ExternalUserIdentity.external_user_id).filter_by(
        user_id=user_id, source_app="hidden_oasis_staff_payroll", status="active",
    ).limit(2).all()
    if len(links) != 1 or not isinstance(links[0][0], str):
        return None
    value = links[0][0]
    if not value.isascii() or not value.isdecimal() or len(value) > 19 or not (0 < int(value) < 2**63):
        return None
    return value if value == str(int(value)) else None
