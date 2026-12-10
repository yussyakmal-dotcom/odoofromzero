"""Pure MO1/MO2 finished-good yield reconciliation; never changes stock.

Every quantity is a whole finished-product base UoM quantity. Caller supplies
verified native evidence with exact MO/route/source identity:
DONE finished moves, DONE kitchen FG scraps, exact unreserved kitchen stock.

Scrap before finished stock is booked is NOT finished-good scrap; represent
that through smaller DONE output and separate production loss evidence.
Scrap after PCK receipt is NOT kitchen scrap; native PCK free stock already
reflects it. This is not cross-slot entitlement or native picking permission.
"""
from math import isfinite


class ProductionYieldError(ValueError):
    """Native production yield cannot be safely reconciled."""


def _whole(value, field):
    if type(value) not in (int, float) or not isfinite(value):
        raise ProductionYieldError("%s must be finite numeric" % field)
    rounded = round(value)
    if value < 0 or abs(value - rounded) > 1e-7:
        raise ProductionYieldError("%s must be whole nonnegative base units" % field)
    return int(rounded)


def reconcile_finished_yield(
        frozen_plan_qty, native_finished_done_qty,
        native_kitchen_scrap_done_qty, exact_kitchen_free_qty):
    """Return a transfer ceiling; native picking assignment is still required.

    Do not silently truncate to free stock. Missing inventory means an
    unreconciled competing claim/movement, never a reason to make fake stock.
    """
    plan = _whole(frozen_plan_qty, "Frozen plan")
    actual = _whole(native_finished_done_qty, "Native finished Done")
    scrap = _whole(native_kitchen_scrap_done_qty, "Native kitchen FG scrap Done")
    free = _whole(exact_kitchen_free_qty, "Exact kitchen free stock")
    if plan == 0:
        raise ProductionYieldError("Frozen MO plan must be positive")
    if scrap > actual:
        raise ProductionYieldError("Kitchen FG scrap exceeds native finished output")
    eligible = actual - scrap
    if eligible > free:
        raise ProductionYieldError("Kitchen free stock insufficient for proven yield")
    return {
        "frozen_plan_qty": plan,
        "native_finished_done_qty": actual,
        "native_kitchen_scrap_done_qty": scrap,
        "net_finished_yield_qty": eligible,
        "production_yield_variance_qty": actual - plan,
        "net_variance_after_kitchen_scrap_qty": eligible - plan,
        "exact_kitchen_free_qty": free,
        "transfer_ceiling_qty": eligible,
        "has_transferable_stock": eligible > 0,
        "requires_native_picking_reservation": True,
    }
