"""FASE2: rollback-only native handoff test of an existing under/over-yield MO.

Run in Odoo 19 shell on the approved development clone *after* deploying the
minimal source patch. This script NEVER commits. It calls the real one-click
MO1/MO2 -> PCK action, verifies native Done stock receipts and final supply,
then deliberately rolls the whole savepoint back.

Requires:
  YA_ROLLBACK_MO_YIELD_TEST=YES
Optional (to choose a batch rather than demand unique auto-match):
  YA_MO_YIELD_BATCH_ID=<integer>

No artificial output creation, no silent MO Done edits, no stock.quant writes.
It cannot certify the under/overproduction behavior of Odoo's Produce screen;
it tests the native transfer of already-DONE MO records only.
"""
import inspect
import os
from collections import defaultdict

from odoo.exceptions import UserError

EXPECTED_DB = "erp-yussyakmal-mrp-test-RO_SO"
print("MODE: ROLLBACK_ONLY_NATIVE_FG_YIELD")
print("DATABASE:", env.cr.dbname)
if env.cr.dbname != EXPECTED_DB or os.getenv("YA_ROLLBACK_MO_YIELD_TEST") != "YES":
    raise RuntimeError("STOP: wrong DB or missing YA_ROLLBACK_MO_YIELD_TEST=YES")

# An old installed addon can defeat the test despite a new repo branch.
method = type(env["ya.packing.batch"]).action_ya_fg_move_to_packing
source = inspect.getsource(method)
if "abs(actual-round(actual))" not in source or "abs(actual-qty)>1e-7" in source:
    raise RuntimeError("STOP: minimal yield patch is not loaded in active Odoo worker")

Batch = env["ya.packing.batch"]
Final = env["ya.sale.mo2.finalization"]
requested_id = os.getenv("YA_MO_YIELD_BATCH_ID", "").strip()
candidates = []
if requested_id:
    if not requested_id.isdecimal():
        raise RuntimeError("STOP: YA_MO_YIELD_BATCH_ID must be an integer")
    batches = Batch.browse(int(requested_id)).exists()
else:
    batches = Batch.search([
        ("state", "=", "production_ok"),
        ("ya_pp1_design_b_snapshot", "!=", False),
    ])
for batch in batches:
    if not batch.ya_pp1_design_b_snapshot:
        continue
    final = Final.search([("batch_id", "=", batch.id)])
    if len(final) != 1 or not final.ya_pp2_design_b_snapshot:
        continue
    if (batch.ya_fg_transfer_ids or final.line_ids.ya_mo2_fg_picking_ids
            or batch.ya_store_delivery_ids or batch.ya_package_assembly_mo_ids
            or batch.allocation_ids):
        continue
    mos = batch.line_ids.mapped("mo_id") | final.line_ids.mapped("mo_id")
    if not mos or any(m.state != "done" for m in mos):
        continue
    variances = []
    invalid = False
    for mo in mos:
        expected = mo.product_uom_id._compute_quantity(
            mo.product_qty, mo.product_id.uom_id, round=False)
        finished = mo.move_finished_ids.filtered(
            lambda m: m.product_id == mo.product_id)
        if not finished or any(m.state != "done" or
                               m.location_dest_id != mo.location_dest_id
                               for m in finished):
            invalid = True
            break
        actual = sum(m.product_uom._compute_quantity(
            m.quantity, mo.product_id.uom_id, round=False) for m in finished)
        if actual <= 0 or abs(actual - round(actual)) > 1e-7:
            invalid = True
            break
        if abs(expected - actual) > 1e-7:
            variances.append((mo.name, expected, actual))
    if not invalid and variances:
        candidates.append((batch, final, variances))

print("ELIGIBLE_VARIANCE_BATCHES:", [
    {"batch_id": b.id, "date": str(b.delivery_date), "slot": b.slot,
     "difference_count": len(v)} for b, f, v in candidates
])
if len(candidates) != 1:
    raise RuntimeError(
        "STOP: require exactly one finished/untransferred batch with variance; "
        "set YA_MO_YIELD_BATCH_ID if multiple. No native action executed.")

batch, final, variances = candidates[0]
print("SELECTED_BATCH:", batch.id, str(batch.delivery_date), batch.slot)
for name, plan, actual in variances[:12]:
    print("NATIVE_MO_VARIANCE:", name, "PLAN:", plan, "DONE:", actual)

class IntentionalRollback(Exception):
    pass

verified = False
try:
    with env.cr.savepoint():
        batch.action_ya_fg_move_to_packing()
        env.invalidate_all()
        p1 = batch.ya_fg_transfer_ids
        p2 = final.line_ids.ya_mo2_fg_picking_ids
        assert p1 and all(p.state == "done" for p in p1), (
            "MO1 picking not fully Done")
        assert all(p.state == "done" for p in p2), (
            "MO2 picking not fully Done")
        done_moves = (p1 | p2).move_ids
        assert all(m.state == "done" for m in done_moves), (
            "Native PCK receipt stock moves incomplete")

        # All native receipts should be precisely equal to DONE finished
        # output for that kitchen/wave. Final supply also checks frozen plan,
        # company, slot, link and receipt consistency for both waves.
        expected = defaultdict(float)
        for mo in batch.line_ids.mapped("mo_id") | final.line_ids.mapped("mo_id"):
            for m in mo.move_finished_ids.filtered(
                    lambda move: move.state == "done"
                    and move.product_id == mo.product_id):
                expected[mo.product_id.id] += m.product_uom._compute_quantity(
                    m.quantity, mo.product_id.uom_id, round=False)
        actual = defaultdict(float)
        for move in done_moves:
            actual[move.product_id.id] += move.product_uom._compute_quantity(
                move.quantity, move.product_id.uom_id, round=False)
        assert set(expected) == set(actual) and all(
            abs(expected[k] - actual[k]) < 1e-7 for k in expected
        ), "Native receipt differs from finished MO Done quantities"
        from odoo.addons.ya_sale_production_capacity.models.final_packing_supply import (
            read_final_packing_kitchen_supply,
        )
        supply = read_final_packing_kitchen_supply(batch)
        assert supply["receipt_proofs"], "Final PCK receipt provenance absent"
        print("NATIVE_RECEIPT_PRODUCTS:", len(actual))
        print("NATIVE_RECEIPT_UNITS:", sum(actual.values()))
        print("MO1_PICKINGS_DONE:", len(p1))
        print("MO2_PICKINGS_DONE:", len(p2))
        print("RECEIPT_PROOFS:", len(supply["receipt_proofs"]))
        verified = True
        # Always roll the savepoint back, even on successful validation.
        raise IntentionalRollback()
except IntentionalRollback:
    pass
finally:
    env.cr.rollback()

assert verified, "Native rollback test did not reach validated output"
print("NATIVE_MO1_MO2_FG_VARIANCE_ROLLBACK_PASS")
print("DB_MUTATIONS: ROLLED_BACK")
