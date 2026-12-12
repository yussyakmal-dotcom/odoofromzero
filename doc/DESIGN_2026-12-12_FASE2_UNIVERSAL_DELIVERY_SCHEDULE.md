# Fase 2 — Universal Delivery Schedule Fields
Date: 2026-12-12. Owner-approved direction; implementation pending DEV audit.
## Decision
Every linked YA workflow document must expose delivery date and slot, automatically, in consistent operator-facing labels. Do not force date/slot into Source Document. Keep native origin, Scheduled Date, Deadline, Date Done and all source identifiers intact. Shared identity is company + delivery date + slot; no new master schedule unless actual linkage audit establishes need.
Use existing fields where possible. Proposed normalized names on native models: ya_delivery_date (Date), ya_slot (Selection S1/S2/S3), ya_delivery_schedule_label (computed display). Existing SO already has ya_delivery_date/ya_slot; existing custom planning/RO/batch/finalization use delivery_date/slot. Use those directly in views/reporting; do not create writable duplicates. Label YYYY-Mon-DD Sx using existing format_ymondd.
## Source map
- Planning, RO Toko, RO Paket and SO: existing dates/slots.
- PP1 batch, PP2 finalization, MR register: existing fields.
- MR1 picking: ya_mr_batch_id. MR2 picking: ya_mr2_finalization_id.batch_id; older individual link requires review.
- MO1: ya_packing_batch_line_id.batch_id. MO2: ya.sale.mo2.release.line.mo_id -> finalization_id.batch_id. Paket assembly MO: ya_package_assembly_batch_id.
- Scrap: linked production_id or linked picking_id. When both exist, verify agreement; unrelated inventory scrap is not forced into YA schedule.
- FG transfer: ya_fg_batch_id or ya_mo2_fg_release_line_id.finalization_id.batch_id.
- Post Produksi review/release/distribution: batch_id / release_id.batch_id.
- Store DO/receipt: ya_store_batch_id; receipt must agree with ya_source_dispatch_id.
- Customer DO: approved final distribution customer_ids -> release_id.batch_id; verify original SO sale_line_id.order_id schedule.
## Design boundaries
Fields on native linked documents read-only, searchable and groupable; no operator re-entry. For historical documents derive only from proven links. Conflict/missing linkage goes to review, not guessed from timestamps or free text. Unrelated native transfers/MOs remain unaffected; special Big Order or unlinked supplemental movements require explicit source review. Do not create required global constraints. Candidate storage strategy (stored computed/related or controlled snapshot) to follow dependency and historic-data audit; ensure immutable released documents and indexed search fields, no redundant editable data. Views show Tanggal Kirim and Slot, with combined label only where useful. Preserve existing menu, quantities, route, reservations, allocation, scrap guard, posting and permissions.
## Current repository state
Previous five-file Source Document suffix candidate 0439998 reverted from main by c24417c; retained in Git history, not approved for deployment. Do not run old delivery origin candidate/preflight scripts. Scrap-specific origin default candidate 25e879f is separate; DEV deployment not confirmed. Do not deploy it now; audit detects whether live. If already live, retain historic values and decide future default separately after audit.
## Next execution
script/audit_fase2_universal_delivery_schedule_readonly.py (503df84): DEV host odoo19c, DB erp-yussyakmal-mrp-test-RO_SO, SQL read-only, fields/view IDs, MO/picking/scrap source coverage and conflicts, live Scrap origin status. No install/upgrade/restart/write. Review full output before isolated addon implementation. Then test new fields on linked MO1/MO2/Paket, MR1/MR2, Scrap, FG transfers, store/customer DO and receipt; unrelated records unaffected; search/group-by; repeat actions no duplicate; native transactions and rollback unaffected. GUI check and historical coverage before closing. Reporting remains held until earlier surplus proof and this standard are verified.
