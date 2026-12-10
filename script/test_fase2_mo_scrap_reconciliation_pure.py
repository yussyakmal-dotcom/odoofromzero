"""No Odoo, no database: prove the scrap arithmetic before runtime integration."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1] /
    "addons/ya_sale_production_capacity/models"))
from mo_scrap_reconciliation_rules import (
    ScrapReconciliationError,reconcile_mo,reconcile_kitchen_sku,pck_upper_bound,
)

def reject(fn,*args):
    try:
        fn(*args)
    except ScrapReconciliationError:
        return
    raise AssertionError(("Unexpected acceptance",fn.__name__,args))

for plan,actual,proofs,net in [
    (30,30,[],30),
    (30,29,[],29),
    (30,30,[(1,11,1)],29),
    (30,32,[],32),
    (30,32,[(1,11,1)],31),
    (30,30,[(1,11,1),(2,12,2)],27),
    (30,30,[(1,11,30)],0),
    (30,29,[(1,11,1)],28),
]:
    row=reconcile_mo(plan,actual,proofs)
    assert row["plan"]==plan and row["finished"]==actual
    assert row["yield_variance"]==actual-plan
    assert row["net_entitlement"]==net
    assert row["scrapped"]==actual-net
    print("MO_RECONCILED:",row)

# Same SKU, same kitchen, two waves; scrap is attributed by MO.
mo1=reconcile_mo(250,250,[(4,4170,1)])
mo2=reconcile_mo(250,250,[(5,4171,2)])
rows=[(100,mo1),(101,mo2)]
assert reconcile_kitchen_sku(rows,497,0)["transfer_qty"]==497
assert reconcile_kitchen_sku(rows,500,3)["transfer_qty"]==497
assert reconcile_kitchen_sku(rows,510,0)["transfer_qty"]==497
reject(reconcile_kitchen_sku,rows,497,1)
reject(reconcile_kitchen_sku,rows,496,0)
reject(reconcile_kitchen_sku,rows,497,498)
reject(reconcile_kitchen_sku,[(100,mo1),(100,mo2)],500,0)
reject(reconcile_mo,30,30,[(1,11,31)])
reject(reconcile_mo,30,30,[(1,11,1),(1,12,1)])
reject(reconcile_mo,30,30,[(1,11,1),(2,11,1)])
reject(reconcile_mo,30,30,[(1,11,-1)])
reject(reconcile_mo,30,30,[(1,11,0.5)])
reject(reconcile_mo,30,0,[])
reject(reconcile_mo,30,29.5,[])
assert pck_upper_bound(30,29,0)==29
assert pck_upper_bound(30,40,0)==30
assert pck_upper_bound(30,30,1)==29
print("PCK_RECEIPT_HISTORY_AND_FREE_UPPER_BOUND_PASS")
print("PURE_FASE2_MO_SCRAP_RECONCILIATION_PASS")
print("NO_DB_NO_RUNTIME_CHANGE")
