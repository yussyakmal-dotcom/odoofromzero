"""Staged production reporting reader under native actor ACL; SQL read-only."""
import socket
assert socket.gethostname().split(".")[0]=="odoo19c"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO"
env.cr.rollback()
env.invalidate_all(flush=False)
env.cr.execute("SET TRANSACTION READ ONLY")
try:
    operator=env["res.users"].sudo().browse(2).exists()
    assert operator and operator.active and operator.with_user(operator).has_group("ya_store_ro.group_ya_packing_admin")
    company=operator.company_id
    actor=env["stock.picking"].with_user(operator).with_context(allowed_company_ids=[company.id]).with_company(company).sudo(False).env
    assert not actor.su
    rows,counts=read_production_rows(actor)
    print("STAGED_PRODUCTION_COUNTS:",counts)
    assert rows and len(rows)==counts["rows"]==len({r["mo_id"] for r in rows})
    assert all(r["company_id"]==company.id and r["qty_plan"]>0 for r in rows)
    for r in rows:
        if r["actual_known"]:
            assert r["delta_yield"]==r["qty_actual"]-r["qty_plan"]
        else:
            assert r["qty_actual"]==r["delta_yield"]==0
        if r["net_known"]:
            assert r["actual_known"] and r["qty_net"]==r["qty_actual"]-r["qty_scrap"]
        else:
            assert r["qty_net"]==r["qty_scrap"]==0
        if r["receipt_known"]:
            assert r["net_known"] and r["qty_received"]==r["qty_net"]
        else:
            assert r["qty_received"]==0
    print("PRODUCTION_PLAN_YIELD_SCRAP_RECEIPT_PASS")
    samples={
        "PST/MO/00054":(80,85,5,0,85,85,True),
        "ASN/MO/00124":(250,250,0,1,249,0,False),
        "ASN/MO/00122":(250,250,0,1,249,249,True),
        "PST/MO/00050":(40,40,0,0,40,40,True),
    }
    for name,expected in samples.items():
        matches=[r for r in rows if actor["mrp.production"].browse(r["mo_id"]).name==name]
        assert len(matches)==1,(name,matches)
        r=matches[0]
        assert tuple(r[k] for k in ("qty_plan","qty_actual","delta_yield","qty_scrap","qty_net","qty_received","receipt_known"))==expected,(name,r)
        print("ACTUAL_PRODUCTION_SAMPLE_PASS:",name,expected)
    assert any(r["stage"]=="mo2" for r in rows)
    print("STAGED_PRODUCTION_ACTOR_READONLY_PASS")
finally:
    env.cr.rollback()
    print("BUSINESS_DATA_WRITES: NONE")
