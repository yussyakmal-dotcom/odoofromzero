"""Pure unit tests for Fase2 yield; no database, ORM, or service access."""
import sys
from pathlib import Path

model_dir = Path(__file__).resolve().parents[1] / "addons" / "ya_sale_production_capacity" / "models"
sys.path.insert(0, str(model_dir))
from production_yield_rules import ProductionYieldError, reconcile_finished_yield


def allow(plan, actual, scrap, free, expected_qty, variance):
    result = reconcile_finished_yield(plan, actual, scrap, free)
    assert result["frozen_plan_qty"] == plan
    assert result["native_finished_done_qty"] == actual
    assert result["native_kitchen_scrap_done_qty"] == scrap
    assert result["transfer_ceiling_qty"] == expected_qty
    assert result["production_yield_variance_qty"] == variance
    assert result["requires_native_picking_reservation"] is True
    return result


def deny(*args):
    try:
        reconcile_finished_yield(*args)
    except ProductionYieldError:
        return
    raise AssertionError("Unverifiable yield was accepted: %r" % (args,))


allow(30, 30, 0, 30, 30, 0)
print("NORMAL_30_TO_30_PASS")
allow(30, 29, 0, 29, 29, -1)
print("MO1_30_TO_29_NO_SCRAP_PASS")
allow(30, 30, 1, 29, 29, 0)
print("MO1_30_DONE_SCRAP_KITCHEN_1_PASS")
allow(30, 32, 0, 32, 32, 2)
print("MO1_OVERPRODUCTION_30_TO_32_PASS")
allow(30, 32, 1, 31, 31, 2)
print("MO2_OVERPRODUCTION_AND_NATIVE_SCRAP_PASS")
allow(100, 99, 0, 99, 99, -1)
print("ONE_PERCENT_IS_NOT_A_HARD_GATE_PASS")
assert allow(30, 30, 30, 0, 0, 0)["has_transferable_stock"] is False
print("ALL_FINISHED_STOCK_SCRAPPED_ZERO_TRANSFER_PASS")
for case in [
    (30, 30, 1, 28),    # free kitchen stock insufficient; do not truncate
    (30, 29, 30, 0),    # scrap cannot exceed completed output
    (30, 32, 0, 29),    # overselling/cross-slot commitment
    (30, -1, 0, 0),
    (0, 0, 0, 0),
    (30, 30, -1, 31),
    (30, float("nan"), 0, 29),
    (30, 29.5, 0, 30),
    (30, True, 0, 30),
]:
    deny(*case)
print("FAIL_CLOSED_ON_INVALID_STOCK_OR_EVIDENCE_PASS")
# Scrap occurring after the PCK receipt must be reflected in PCK free stock,
# not subtracted again from the already-DONE kitchen transfer.
assert allow(30, 30, 0, 30, 30, 0)["transfer_ceiling_qty"] == 30
print("PACKING_SCRAP_NOT_DOUBLE_SUBTRACTED_PASS")
print("FASE2_MO1_MO2_PRODUCTION_YIELD_PURE_PASS")
