"""Pause and kill switch. These flags never liquidate a position."""

from __future__ import annotations

from sqlalchemy.orm import Session

from database.models import Account, RiskControl
from services.util import utcnow


def get_control(session: Session, account_id: int) -> RiskControl:
    row = session.query(RiskControl).filter_by(account_id=account_id).one_or_none()
    if row is None:
        row = RiskControl(
            account_id=account_id,
            paused=False,
            kill_switch=False,
            halt_new_entries=False,
            updated_at=utcnow(),
            note="",
        )
        session.add(row)
        session.flush()
    return row


def blocks_new_entries(control: RiskControl) -> bool:
    return bool(control.kill_switch or control.paused or control.halt_new_entries)


def set_paused(session: Session, account: Account, paused: bool) -> RiskControl:
    row = get_control(session, account.id)
    row.paused = paused
    row.updated_at = utcnow()
    row.note = "New entries paused." if paused else "Pause cleared."
    session.flush()
    return row


def set_kill_switch(session: Session, account: Account, enabled: bool) -> RiskControl:
    row = get_control(session, account.id)
    row.kill_switch = enabled
    row.halt_new_entries = enabled or row.paused or row.halt_new_entries
    if not enabled and not row.paused:
        row.halt_new_entries = False
    row.updated_at = utcnow()
    row.note = (
        "Kill switch on. New entries halted. Positions were not liquidated."
        if enabled
        else "Kill switch cleared. No liquidation was sent."
    )
    session.flush()
    return row
