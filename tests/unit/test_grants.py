"""Acceptance tests for approval-bound, single-use execution grants."""

import pytest

from skyops.domain.grants import (
    GrantError,
    GrantIssuer,
    GrantStatus,
)
from skyops.domain.ids import new_approval_id, new_grant_id, new_mission_id

pytestmark = pytest.mark.unit


def _issuer() -> GrantIssuer:
    return GrantIssuer()


def _intent_digest(**overrides: str) -> str:
    base = {"route_version": "1", "mission_id": "m-1", "asset_id": "a-1"}
    base.update(overrides)
    return GrantIssuer.digest(base)


def test_issue_requires_approved_approval() -> None:
    issuer = _issuer()
    approval_id = new_approval_id()
    issuer.record_approval(approval_id, status="PENDING", intent_digest=_intent_digest())
    with pytest.raises(GrantError) as exc:
        issuer.issue(new_grant_id(), approval_id=approval_id, mission_id=new_mission_id())
    assert exc.value.code == "APPROVAL_NOT_APPROVED"


def test_issue_binds_intent_and_mission() -> None:
    issuer = _issuer()
    approval_id = new_approval_id()
    digest = _intent_digest()
    issuer.record_approval(approval_id, status="APPROVED", intent_digest=digest)
    grant_id = new_grant_id()
    mission_id = new_mission_id()
    grant = issuer.issue(grant_id, approval_id=approval_id, mission_id=mission_id)
    assert grant.status == GrantStatus.ISSUED
    assert grant.intent_digest == digest
    assert grant.mission_id == mission_id


def test_claim_rejects_when_intent_changed() -> None:
    issuer = _issuer()
    approval_id = new_approval_id()
    issuer.record_approval(approval_id, status="APPROVED", intent_digest=_intent_digest())
    grant_id = issuer.issue(
        new_grant_id(), approval_id=approval_id, mission_id=new_mission_id()
    ).grant_id
    # Operator edits the route after approval: the live intent no longer matches.
    with pytest.raises(GrantError) as exc:
        issuer.claim(grant_id, current_intent_digest=_intent_digest(route_version="2"))
    assert exc.value.code == "INTENT_CHANGED"


def test_claim_is_single_use() -> None:
    issuer = _issuer()
    approval_id = new_approval_id()
    digest = _intent_digest()
    issuer.record_approval(approval_id, status="APPROVED", intent_digest=digest)
    grant_id = issuer.issue(
        new_grant_id(), approval_id=approval_id, mission_id=new_mission_id()
    ).grant_id
    claimed = issuer.claim(grant_id, current_intent_digest=digest)
    assert claimed.status == GrantStatus.CLAIMED
    with pytest.raises(GrantError) as exc:
        issuer.claim(grant_id, current_intent_digest=digest)
    assert exc.value.code == "GRANT_ALREADY_USED"


def test_claim_rejects_when_mission_differs() -> None:
    issuer = _issuer()
    approval_id = new_approval_id()
    digest = _intent_digest()
    issuer.record_approval(approval_id, status="APPROVED", intent_digest=digest)
    grant_id = issuer.issue(new_grant_id(), approval_id=approval_id, mission_id="m-1").grant_id
    with pytest.raises(GrantError) as exc:
        issuer.claim(grant_id, current_intent_digest=digest, mission_id="m-OTHER")
    assert exc.value.code == "MISSION_MISMATCH"


def test_expired_grant_cannot_be_claimed() -> None:
    issuer = GrantIssuer(now=lambda: 1_000.0)
    approval_id = new_approval_id()
    digest = _intent_digest()
    issuer.record_approval(approval_id, status="APPROVED", intent_digest=digest)
    grant_id = issuer.issue(
        new_grant_id(), approval_id=approval_id, mission_id="m-1", ttl_seconds=10
    ).grant_id
    issuer._now = lambda: 2_000.0  # simulate time passing beyond the TTL
    with pytest.raises(GrantError) as exc:
        issuer.claim(grant_id, current_intent_digest=digest, mission_id="m-1")
    assert exc.value.code == "GRANT_EXPIRED"


def test_digest_is_order_independent() -> None:
    a = GrantIssuer.digest({"x": "1", "y": "2"})
    b = GrantIssuer.digest({"y": "2", "x": "1"})
    assert a == b
    assert GrantIssuer.digest({"x": "1", "y": "3"}) != a
