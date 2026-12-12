"""Run after the pinned candidate integrated_ro_source.py via stdin.
SQL read-only; existing report stays live. Compare new rows to old discrepancy report.
"""
import socket
from collections import Counter
from odoo.addons.ya_capacity_reporting.models.store_receipt_report import _actual
from odoo.exceptions import AccessError
assert socket.gethostname().split(".")[0]=="odoo19c"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO"
env.cr.rollback()
env.invalidate_all(flush=False)
env.cr.execute("SET TRANSACTION READ ONLY")
try:
    operator=env["res.users"].sudo().browse(2).exists()
    assert operator and operator.active and operator.with_user(operator).has_group("ya_store_ro.group_ya_packing_admin")
    company=operator.company_id
    Report=env["ya.store.receipt.difference"].with_user(operator).with_context(
        allowed_company_ids=[company.id]).with_company(company).sudo(False)
    assert not Report.env.su
    Report._check_report_access()
    rows,counts=read_integrated_rows(Report.env,_actual)
    print("STAGED_INTEGRATED_RO_COUNTS:",counts)
    keys=[(r["delivery_date"],r["slot"],r["store_id"],r["product_id"]) for r in rows]
    assert len(keys)==len(set(keys))
    assert rows and all(r["company_id"]==company.id and r["qty_ro"]>0 for r in rows)
    status=Counter(r["report_status"] for r in rows)
    print("STAGED_STATUS_COUNTS:",dict(status))
    for r in rows:
        assert not r["received_known"] or r["sent_known"]
        assert r["sent_known"] or r["delta_ro"]==0
        assert r["received_known"] or r["delta_distribution"]==0
        if r["sent_known"]:
            assert r["delta_ro"]==r["qty_sent"]-r["qty_ro"]
        if r["received_known"]:
            assert r["delta_distribution"]==r["qty_received"]-r["qty_sent"]
        if r["report_status"]=="TIDAK_DIALOKASIKAN":
            assert r["allocation_known"] and r["qty_allocated"]==r["qty_sent"]==r["qty_received"]==0
            assert r["sent_known"] and r["received_known"] and r["delta_ro"]==-r["qty_ro"]
            assert not r["dispatch_id"] and not r["receipt_id"]
        if r["report_status"]=="BELUM_ALOKASI":
            assert not r["allocation_known"] and not r["sent_known"] and not r["received_known"]
        if r["report_status"]=="BELUM_TERIMA":
            assert r["sent_known"] and not r["received_known"]
    assert all(status[x]>0 for x in ("TIDAK_DIALOKASIKAN","BELUM_ALOKASI","BELUM_KIRIM","BELUM_TERIMA","SELESAI"))
    print("UNKNOWN_VS_ZERO_AND_NO_ALLOCATION_PASS")
    def key(r):
        return (r["dispatch_id"],r["receipt_id"],r["product_id"],r["qty_sent"],r["qty_received"],r["qty_difference"])
    old,_=Report._read_source_rows()
    new=[r for r in rows if r["received_known"] and r["sent_known"] and r["delta_distribution"]<0]
    assert {key(r) for r in old}=={key(r) for r in new},(old,new)
    print("EXISTING_RECEIPT_DIFFERENCE_PROJECTION_PASS:",len(new))
    for sku,expected in (("12379",(10,40,30,30,-10)),("10040",(10,249,249,239,0))):
        sample=[r for r in rows if r["dispatch_id"] and
            Report.env["stock.picking"].browse(r["dispatch_id"]).name=="PCK/OUT/00064"
            and Report.env["product.product"].browse(r["product_id"]).default_code==sku]
        assert len(sample)==1,sample
        r=sample[0]
        assert (r["qty_ro"],r["qty_sent"],r["qty_received"],r["delta_ro"],r["delta_distribution"])==expected,r
        print("ACTUAL_KEDATON_RO_TO_RECEIPT_PASS:",sku,expected)
    print("STAGED_INTEGRATED_RO_READONLY_PASS")
finally:
    env.cr.rollback()
    print("BUSINESS_DATA_WRITES: NONE")
