"""Minimal Fase2 MO1/MO2 native-yield regression tests (no Odoo database).

The Fase1 MO1 generator already uses native Done finished moves. This test
checks the MO2 pure handoff gate and verifies the other three source guards
preserve immutable plans while allowing different actual quantities.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "addons" / "ya_sale_production_capacity" / "models"
sys.path.insert(0, str(BASE))
from mo2_finished_goods_rules import (
    Mo2FinishedGoodsError, plan_mo2_finished_goods_handoff,
)


def accept(plan, finished, physical, reserved, expected):
    actual = plan_mo2_finished_goods_handoff(plan, [finished], physical, reserved)
    assert actual["planned_mo2_qty"] == plan
    assert actual["actual_mo2_done_qty"] == finished
    assert actual["transfer_qty"] == expected


def reject(plan, finished, physical, reserved):
    try:
        plan_mo2_finished_goods_handoff(plan, [finished], physical, reserved)
    except Mo2FinishedGoodsError:
        return
    raise AssertionError((plan, finished, physical, reserved))


accept(30, 30, 30, 0, 30)
accept(30, 29, 29, 0, 29)
accept(30, 32, 32, 0, 32)
accept(30, 32, 35, 3, 32)
accept(100, 99, 99, 0, 99)
reject(30, 32, 31, 0)   # Not enough physical stock.
reject(30, 32, 32, 1)   # One reserved; cannot claim it.
reject(30, 29, 28, 0)   # Under-yield is not a stock bypass.
reject(30, 0, 30, 0)    # No finished output.
reject(30, 32, 1, 2)    # Invalid reservation.
reject(30, 32.5, 40, 0)
print("PURE_MO2_YIELD_VARIANCE_PASS")

integration = (BASE / "finished_packing_integration.py").read_text()
supply = (BASE / "final_packing_supply.py").read_text()
display = (BASE / "finished_packing_display.py").read_text()
base_transfer = (ROOT / "addons/ya_finished_packing_transfer/models/finished_packing.py").read_text()

# Snapshot/native MO planned identity remains mandatory.
assert "abs(planned-qty)>1e-7" in integration
assert "Native MO planned quantity changed" in supply
assert "qty=fact[\"preexisting_mo1_qty\"] if wave==\"MO1\" else line.qty_mo2" in integration
# Variance is not the same thing as missing native output.
assert "actual<=0" in integration and "actual<=0" in display
assert "Native MO Done without positive finished output" in supply
assert "abs(actual-qty)>1e-7" not in integration
assert 'require(actual==qty,"Native MO output discrepancy; reconcile")' not in supply
# Fase1 native transfer generator stays unchanged; only module-local guards
# above are changed. Generator must still use native Done finished move.
assert "mo.move_finished_ids.filtered(" in base_transfer
assert "m.state == \"done\"" in base_transfer
assert "groups[kitchen.id][mo.product_id.id] += qty" in base_transfer
assert "self._ya_fg_validate_native_picking(picking,moves)" in base_transfer
# Fase2 still guards reservation and atomic rollback.
assert "picking.action_assign()" in integration
assert "with self.env.cr.savepoint()" in integration
assert "read_final_packing_kitchen_supply(self)" in integration
print("STATIC_FASE2_MO1_MO2_PCK_INTEGRITY_PASS")
