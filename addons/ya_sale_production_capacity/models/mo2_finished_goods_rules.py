"""Pure source rules for MO2 finished-goods handoff (no Odoo writes).

All quantities are native finished PRODUCT BASE UoM whole units. Planned MO2
quantity remains immutable; it is NOT a ceiling for physically evidenced
finished production. DONE kitchen finished-good scrap is separate evidence.
Kitchen free stock and native reserved stock remain hard conservation gates.
"""
import math


class Mo2FinishedGoodsError(ValueError):
    pass


def _units(value, name, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Mo2FinishedGoodsError("%s must be numeric base UoM" % name)
    if not math.isfinite(value):
        raise Mo2FinishedGoodsError("%s must be finite" % name)
    integer = round(value)
    if abs(value - integer) > 1e-7:
        raise Mo2FinishedGoodsError("%s must be whole finished units" % name)
    if integer < 0 or (positive and integer == 0):
        raise Mo2FinishedGoodsError("%s cannot be negative or zero" % name)
    return int(integer)


def plan_mo2_finished_goods_handoff(
        planned_mo2_qty, finished_move_quantities,
        exact_kitchen_stock, exact_kitchen_reserved,
        done_kitchen_finished_scrap_qty=0):
    """Bound ONE MO2 by its own native output, its scrap and source free stock.

    Caller must verify native scrap production_id, product, company, DONE
    move, exact kitchen source location, and time before this handoff.
    This is only a calculated cap; native stock.picking reservation is
    mandatory and cross-slot entitlements are NOT granted by this function.
    """
    plan = _units(planned_mo2_qty, "MO2 frozen released Qty", positive=True)
    if not isinstance(finished_move_quantities, (list, tuple)):
        raise Mo2FinishedGoodsError("Finished move quantities need a list")
    done_qty = sum(_units(item, "Native Done finished move Qty")
                   for item in finished_move_quantities)
    scrap_qty = _units(done_kitchen_finished_scrap_qty,
                       "Native Done kitchen FG scrap Qty")
    physical = _units(exact_kitchen_stock, "Kitchen stock")
    reserved = _units(exact_kitchen_reserved, "Kitchen reserved stock")
    if done_qty == 0:
        raise Mo2FinishedGoodsError("MO2 has no actual Done finished output")
    if scrap_qty > done_qty:
        raise Mo2FinishedGoodsError("Native FG scrap exceeds MO2 finished output")
    transfer = done_qty - scrap_qty
    if not transfer:
        raise Mo2FinishedGoodsError(
            "MO2 finished output fully scrapped: no native FG transfer to create")
    if reserved > physical:
        raise Mo2FinishedGoodsError("Kitchen reserved exceeds physical stock")
    free = physical - reserved
    if transfer > free:
        raise Mo2FinishedGoodsError("Kitchen free stock insufficient")
    return {
        "planned_mo2_qty": plan,
        "actual_mo2_done_qty": done_qty,
        "native_kitchen_finished_scrap_qty": scrap_qty,
        "yield_variance_qty": done_qty - plan,
        "net_finished_qty": transfer,
        "physical_source_qty": physical,
        "source_reserved_qty": reserved,
        "free_source_qty_before_handoff": free,
        "transfer_qty": transfer,
        "free_source_qty_after_handoff": free - transfer,
    }
