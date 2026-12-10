"""Pure regression of MO2 FG transfer quantities; no Odoo or DB access."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] /
                       "addons" / "ya_sale_production_capacity" / "models"))
from mo2_finished_goods_rules import (
    Mo2FinishedGoodsError, plan_mo2_finished_goods_handoff,
)

def ok(planned, outputs, physical, reserved, scrap, expected):
    row = plan_mo2_finished_goods_handoff(
        planned, outputs, physical, reserved,
        done_kitchen_finished_scrap_qty=scrap)
    assert row["planned_mo2_qty"] == planned
    assert row["actual_mo2_done_qty"] == sum(outputs)
    assert row["native_kitchen_finished_scrap_qty"] == scrap
    assert row["transfer_qty"] == expected
    assert row["yield_variance_qty"] == sum(outputs) - planned
    assert row["free_source_qty_after_handoff"] == physical - reserved - expected

def fail(*args):
    try:
        plan_mo2_finished_goods_handoff(*args)
    except Mo2FinishedGoodsError:
        return
    raise AssertionError("Failed to reject invalid MO2 FG source: %r" % (args,))

ok(30, [30], 30, 0, 0, 30)
ok(30, [29], 29, 0, 0, 29)
ok(30, [30], 29, 0, 1, 29)
ok(30, [32], 32, 0, 0, 32)
ok(30, [32], 31, 0, 1, 31)
ok(30, [32], 35, 3, 0, 32)
ok(100, [99], 99, 0, 0, 99)
print("MO2_NORMAL_UNDER_OVER_SCRAP_YIELD_PURE_PASS")

fail(30, [30], 28, 0, 1)
fail(30, [32], 32, 1, 0)
fail(30, [32], 31, 32, 1)
fail(30, [29], 0, 0, 30)
fail(30, [30], 0, 0, 30)
fail(30, [0], 1, 0, 0)
fail(30, [30], 30, 0, 31)
fail(30, [30], 0, 0, 30)
fail(30, [30], 30, 0, -1)
fail(30, [30.5], 31, 0, 0)
fail(30, [float("inf")], 100, 0, 0)
fail(30, [30], 30, 0, 30)
print("MO2_INVALID_STOCK_AND_UNVERIFIED_SCRAP_FAIL_CLOSED_PASS")
print("FASE2_MO2_YIELD_PURE_PASS")
