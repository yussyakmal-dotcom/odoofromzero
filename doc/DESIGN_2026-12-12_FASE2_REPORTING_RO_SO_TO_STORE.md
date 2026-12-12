# DESIGN — FASE 2 REPORTING RO/SO SAMPAI PENERIMAAN TOKO
Tanggal: 2026-12-12 WIB
Status: owner menyetujui pusat Reporting dan arah pengembangan bertahap; detail laporan berikutnya masih usulan. Belum implementasi/deployment report.
Referensi: doc/CHECKPOINT_2026-12-11_FASE2_MO_YIELD_DEV_DEPLOY_HANDOVER.md, doc/CHECKPOINT_2026-11-25_FASE2_TIGA_KONSOLIDASI_SO_FIRST_FREEZE.md.

## 1. Menu
Source addons/ya_workflow_navigation/views/workflow_navigation_menus.xml: parent ya_production_planning.menu_ya_capacity_root dengan SEBELUM PRODUKSI (10), PROSES PRODUKSI (20), SESUDAH PRODUKSI (30).
Tambahkan REPORTING sebagai sibling sequence 40, bukan di bawah native Manufacturing Reporting. Tidak pindahkan/ubah menu transaksi. Disarankan implementasi Fase2 reporting terpisah, tanpa perubahan addon Fase1.
Menu pertama: Selisih Pengiriman dan Penerimaan Toko.
Roadmap usulan (tidak mengaktifkan menu kosong): Pemenuhan RO Toko, Pemenuhan SO, Pemenuhan RO Paket, Yield & Scrap, Surplus, Ketepatan Waktu Pengiriman. Definisi detail tiap laporan harus disepakati saat dikembangkan.

## 2. Prinsip
Read-only dari dokumen sumber native dan snapshot yang sah; tanpa input ulang Qty, tanpa mengubah alokasi, stock move, quant, closing, atau histori.
Bedakan RO confirmed frozen (permintaan), alokasi, Qty Kirim aktual Done, Qty Terima aktual Done. RO-Kirim = kekurangan pemenuhan pengiriman; Kirim-Terima = selisih distribusi; RO-Terima = kekurangan akhir. Contoh simulasi 40/35/33 -> 5/2/7, bukan data perusahaan.
UoM dinormalisasi pada SKU yang sama. Jangan menjumlahkan kuantitas dengan satuan tidak sebanding; jangan menggandakan RO/SO Paket melalui komponen.
MO1/MO2 dapat dikerjakan paralel sesudah SO Closing dan PP2 final. Reporting bukan bagian yang mengubah flow.
Filter tanggal kirim batch, slot, toko, SKU, nomor DO/receipt. Tanggal aktual validasi kirim/terima terpisah dari tanggal kirim rencana. Drill-down sumber sesuai ACL, ekspor list/pivot bila didukung view. Role awal yang diusulkan: Packing Admin/manager sesuai akses native dan company; final role visibility perlu verifikasi.

## 3. Prioritas pertama: selisih pengiriman vs penerimaan toko
Source inspected: addons/ya_packing_store_delivery/models/store_delivery.py. Native stock.picking:
- ya_store_batch_id, ya_store_warehouse_id, ya_store_stage (dispatch/receipt), ya_source_dispatch_id. Unique batch/store/stage.
- Dispatch Done -> receipt native dibuat otomatis dari Qty actual Done, bukan demand/alokasi; receipt link melalui ya_source_dispatch_id.
- Receipt validation melarang Qty negatif, melebihi receipt Demand/actual dispatch atau transit; seluruh Qty zero tidak diizinkan saat ini. Partial receipt cancel_backorder; sisa fisik dapat tinggal di transit. Jangan mengubah kebijakan ini melalui laporan.
- Fase2 approved dispatch scope tersedia melalui ya.final.packing.distribution.dispatch_ids (delivery_navigation.py). Verify membership, company, batch/store and source route before reporting; no cross-company or customer DO conflation.
- Grain: one row per linked dispatch/receipt/SKU, aggregate genuine Done route stock moves only, base product UoM. Exclude Scrap/other route moves from shipped/received totals, flag anomalous links rather than silently classify. Missing/cancelled/non-Done receipt is pending/exception, not confirmed quantity shortage. Final mismatch only when both linked dispatch and receipt Done. Missing receipt line for shipped SKU can be zero after valid partial receipt. Do not use receipt demand or stock quant as actual receipt.
- Columns proposed: tanggal kirim batch, slot, toko, SKU/produk, UoM, Qty Kirim, Qty Terima, Selisih (Kirim-Terima), DO, Receipt, tanggal/jam Done; actor only if reliable validation evidence exists, not blindly write_uid.
- Default list only confirmed differences; exact matches excluded; negative mismatch anomalous (existing validation blocks excess). Separate pending receipt tracking later. No automatic Scrap/adjustment or transit resolution.
- Test read-only source, equal/partial/zero-line/multiple moves per SKU, pending/cancelled/foreign company, route and UoM, duplicate prevention, no business writes, no changes to passed transaction flow. Use real DEV evidence where available, no invented operational data. Implement first report only before expanding scope.

## 4. Subsequent reports
RO confirmed frozen vs store receipt must include requested SKU never dispatched (not obtainable by starting from Done dispatch alone); distinguish pending vs closed shortages. RO Paket use native package SKU/approved assembly/distribution evidence, not component double count. SO fulfillment from confirmed demand snapshot and customer Done delivery; not store receipt. Each additional report requires source/definition verification. No allocation policies or surplus decisions changed.

## 5. Entry gate — Post Produksi surplus verification PASS (2026-12-12)
DEV batch74 Packing 2026-Dec-16 S2, SKU12379 product2361, PST/MO/00054 plan80 actual85, PST/INT/00025 native receipt85, linked PCK loss0. Audit script/audit_fase2_tuna_surplus_post_produksi_readonly.py at c2e4d97 uses existing Packing Admin, native slot fence in rollback-only transaction (not SQL read-only), verifies fence rollback independently. Actual PCK physical181 reserved27 free154, slot supply upper bound85. Confirmed SO20, original RO50, no RO Paket for SKU. Existing pure auto_allocate preview SO20, RO65 (surplus15 vs original demand), total85 balance0. No saved review/release, no actual DO for this batch claimed. Earlier staged end-to-end tests on label patch588956c8 already proved approved allocation, native dispatch/receipt stock deltas249 without scrap and248 with scrap, rollback PASS; do not repeat. TUNA_POST_PRODUKSI_ROLLBACK_AUDIT_PASS, BUSINESS_DATA_WRITES NONE COMMITTED. Existing prorata surplus is preserved, not redesigned. Cross-slot lot attribution remains outside scope; owner defers physical batch tracking in stores to a later phase. Existing date+slot is logical batch identity only, no new field/lot tracking now. Delivery label DEV deployed PASS, GUI pending during normal new transactions. Proceed to first Reporting read-only source audit, no changes to passed transaction logic. 420 unclassified BoMs remain separate review, not silently mapped.

## 6. Owner clarification — product identification
Reporting must show both SKU code and product name, not SKU code alone. Use the existing native product reference/display_name in one Produk column, e.g. [12379] Tuna Pastry. Support search by internal reference and product name; retain product_id as the actual identity for grouping and UoM reconciliation. No new product master fields or changes to transaction forms. Existing source audit remains valid; this is a reporting presentation requirement.
