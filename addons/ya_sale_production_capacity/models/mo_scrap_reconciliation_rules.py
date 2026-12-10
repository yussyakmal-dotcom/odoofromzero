"""Pure Fase2 pre-PCK finished-goods scrap reconciliation.

Not imported by the Odoo registry yet. Native adapter must independently
prove MO, frozen plan, product, company, exact locations, DONE stock moves,
scrap identity, timing, and lock. This module never changes inventory.
"""
from math import isfinite


class ScrapReconciliationError(ValueError):
    pass


def units(value, label, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ScrapReconciliationError(label + ": invalid numeric quantity")
    n = round(value)
    if abs(value-n)>1e-7 or n<0 or (positive and n==0):
        raise ScrapReconciliationError(label + ": invalid whole quantity")
    return int(n)


def reconcile_mo(plan, finished, scrap_proofs):
    """Only proven DONE kitchen FG scrap BEFORE the first handoff belongs here.

    scrap_proofs = [(native scrap id, native move id, base UoM quantity)].
    Draft scraps, raw material scraps and PCK scraps are NOT inputs.
    Duplicate native identities are rejected, never counted twice.
    """
    plan = units(plan, "Frozen plan", positive=True)
    finished = units(finished, "Native finished actual", positive=True)
    seen_scraps, seen_moves = set(), set()
    scrapped = 0
    for scrap_id, move_id, qty in scrap_proofs:
        scrap_id = units(scrap_id, "Scrap ID", positive=True)
        move_id = units(move_id, "Scrap move ID", positive=True)
        if scrap_id in seen_scraps or move_id in seen_moves:
            raise ScrapReconciliationError("Duplicate native scrap proof")
        seen_scraps.add(scrap_id)
        seen_moves.add(move_id)
        scrapped += units(qty, "Native scrap Done", positive=True)
    if scrapped>finished:
        raise ScrapReconciliationError("Scrap exceeds actual output of this MO")
    return dict(plan=plan, finished=finished, yield_variance=finished-plan,
                scrapped=scrapped, net_entitlement=finished-scrapped)


def reconcile_kitchen_sku(rows, physical, reserved):
    """Aggregate MO1/MO2 net entitlement ONCE per exact company/kitchen/SKU.

    Caller guarantees distinct MO IDs and globally unique native scrap moves.
    physical is already net of posted scrap. Never subtract scrap from it again.
    Do not silently substitute a partial transfer for insufficient free stock.
    Zero net is an arithmetic result, not authority to issue a zero picking.
    """
    physical = units(physical, "Exact kitchen physical")
    reserved = units(reserved, "Exact kitchen reserved")
    if reserved>physical:
        raise ScrapReconciliationError("Reserved exceeds physical")
    seen = set()
    entitlement = 0
    for mo_id, row in rows:
        mo_id = units(mo_id, "MO ID", positive=True)
        if mo_id in seen:
            raise ScrapReconciliationError("Duplicate MO entitlement")
        seen.add(mo_id)
        entitlement += units(row["net_entitlement"], "MO net entitlement")
    free = physical-reserved
    if entitlement>free:
        raise ScrapReconciliationError("Kitchen free stock insufficient for reconciled MO output")
    return dict(net_entitlement=entitlement, free=free, transfer_qty=entitlement)


def pck_upper_bound(received, physical, reserved):
    """Historical Done receipt stays immutable; current free stock may fall.
    This is NOT an allocation or cross-slot entitlement reconciliation.
    """
    received = units(received, "Native PCK received")
    physical = units(physical, "PCK physical")
    reserved = units(reserved, "PCK reserved")
    if reserved>physical:
        raise ScrapReconciliationError("PCK reserved exceeds physical")
    return min(received,physical-reserved)
