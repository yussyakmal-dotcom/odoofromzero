# CHECKPOINT — FASE 2: MO1/MO2 YIELD VARIANCE, DEPLOYMENT DEVELOPMENT
**Tanggal:** 2026-12-11 WIB  
**Proyek:** ODOO FROM ZERO / YA Bakery / Odoo 19 Community  
**Repository resmi:** https://github.com/yussyakmal-dotcom/odoofromzero — **main**  
**Status:** **SOURCE/PURE PASS; DEVELOPMENT DEPLOY PASS; NATIVE PRODUCE MO1/MO2 → PCK ROLLBACK PASS. SCRAP + YIELD + OPERATOR + MO2-FIRST STAGED ROLLBACK PASS; SCRAP LIVE DEV DEPLOY PASS; GUI PENDING.**  
**Instruksi owner:** lanjut bekerja seperti biasa: baca dokumentasi + source GitHub, buat script di GitHub **main**, Feri hanya menjalankan di server; jangan memindahkan pekerjaan ke branch baru, jangan menumpuk patch, jangan meminta audit/tes ulang yang sudah PASS. Jangan mengganti kebijakan bisnis demi algoritma.

## 1. BIG PICTURE — JANGAN DIHILANGKAN
Published Planning & Max → RO toko/RO Paket dan confirmed SO → PP1 (RO dan confirmed SO awal sesuai Design B) → release rencana MO1/MR1 → SO Closing + PP2 (incremental SO-only MO2 bila shortage)/MR2 → pelaksanaan MO1 dan MO2 paralel sesuai material masing-masing → Kitchen FG Done → Internal Transfer native Dapur→PCK → Post Produksi/Final Packing → DO → Store Receipt.  
**Prioritas Packing final:** SO customer direct & komponen SO Paket (wajib full/exception) → RO Paket toko → RO toko biasa (boleh parsial atau 0); surplus tidak auto-dialokasikan. Frozen PP1/PP2 tetap historis, tidak ditulis ulang supaya cocok dengan hasil. Source stock harus native Done, exact location/free/reservasi, bukan qty rencana atau quant fiktif. Fase 1 jangan berubah. Tidak membuat perubahan di luar scope pengembangan saat ini.

## 2. PERBAIKAN YANG SUDAH DIKERJAKAN
Masalah: validasi lama menolak Done finished actual jika tidak sama dengan planned (contoh frozen 30, Done 29 atau 32). Owner menyetujui hasil kurang/lebih sah, tanpa hard stop persentase 1%.

**PR #2 (branch eksperimen gabungan yield + scrap) DITUTUP, TIDAK di-merge; JANGAN DIPAKAI.**  
**PR #3 — minimal yield-only — SUDAH di-merge/squash ke main** pada commit `f639034d2e6255deed6baef897efd486e36947cb`. Empat file kode Fase 2 yang berubah (hanya ini):
1. `addons/ya_sale_production_capacity/models/finished_packing_integration.py`: preflight native Done actual tidak wajib = frozen planned; rencana tetap wajib match snapshot; validasi transfer atomik dan reserve tetap.
2. `addons/ya_sale_production_capacity/models/finished_packing_display.py`: varians sah tidak otomatis status `review`; bukti receipt masih diperiksa.
3. `addons/ya_sale_production_capacity/models/final_packing_supply.py`: expected receipt berdasarkan actual Done, bukan planned; frozen native MO plan tetap diaudit.
4. `addons/ya_sale_production_capacity/models/mo2_finished_goods_rules.py`: MO2 over-yield native boleh bila fisik/free dapur cukup; jangan memakai planned sebagai ceiling.

Tidak ada perubahan kode addon Fase 1, tidak ada perubahan model/ACL/view/manifest, tidak perlu `-u` untuk patch Python ini. **Scrap dikerjakan terpisah dari PR #3; perkembangan kandidat Scrap tercatat di bagian 7.**  
Skenario yield-only: plan30 → Done29 → transfer29; plan30→Done30→transfer30; plan30→Done32→transfer32 (semua wajib stok dan reservasi valid). Ini skenario ilustratif; bukti native aktual pada bagian 4–5 memakai 250→249/252/250.

## 3. BUKTI TES SEJAUH INI
Feri pernah menjalankan di worktree PR #3:
```
PURE_MO2_YIELD_VARIANCE_PASS
STATIC_FASE2_MO1_MO2_PCK_INTEGRITY_PASS
```
GitHub Actions compile/pure regression juga PASS (contoh run 48645680713 dan pemeriksaan sesudahnya). **PASS tersebut hanya source/pure, BUKAN native Odoo/GUI/deployment. Jangan diulang tanpa ada perubahan yang relevan.**

Script native rollback sudah tersedia pada `main`: `script/test_fase2_mo_yield_native_rollback.py`. Harus dijalankan dengan Odoo shell development **sesudah** kode aktif; script menolak DB di luar `erp-yussyakmal-mrp-test-RO_SO`, membutuhkan `YA_ROLLBACK_MO_YIELD_TEST=YES`, mencari batch dengan MO semua Done, PP2 finalized, belum transfer dan ada varians; uji transfer one-click native, PCK receipts, final supply, lalu ROLLBACK. Jika tidak ada tepat 1 batch eligible akan STOP (opsional set `YA_MO_YIELD_BATCH_ID`). Tidak mengarang data/menulis stok permanen.

## 4. DEVELOPMENT — DEPLOY PASS
Server development Feri: `odoo19c`; user `feri`; repo `~/odoofromzero`; service `odoo19`; Odoo bin `/opt/odoo19/odoo/odoo-bin`; Python `/opt/odoo19/venv/bin/python3`; conf `/etc/odoo19.conf`; DB `erp-yussyakmal-mrp-test-RO_SO`. UAT `erp-19632` berbeda server, bukan target pekerjaan ini.

Deployment awal STOP karena cek path dengan hak akses Feri. Perbaikan deploy script `214ace3`, `a3252fc`, `8124fb3` membaca configured addons_path dan melakukan preflight berhak akses tepat, tanpa mengubah aplikasi. Feri sudah menjalankan `bash script/deploy_fase2_mo_yield_minimal_dev.sh --apply` pada main `8124fb3`, menemukan `/opt/odoo19/custom-addons/ya_sale_production_capacity/models`, memverifikasi empat file cocok baseline `5ff20ae`, compile PASS, backup `/home/feri/backup-fase2-mo-yield-pr3.snQeI0gt`, mengganti hanya empat file, restart service aktif.
```
DEPLOY_MAIN_MO_YIELD_DEV_PASS
ONLY_FOUR_FASE2_PYTHON_FILES_CHANGED: YES
ODOO19_SERVICE_ACTIVE: YES
DATABASE_WRITES: NONE
ADDON_UPGRADE: NONE
```

## 5. NATIVE PRODUCE & ONE-CLICK PCK — PASS
Script pemilihan batch existing (diagnostik `925d1ec`) STOP dengan 5 batch: 60 dan 61 sudah punya transfer/DO; 1,2,3 tanpa Design B snapshot. Tidak ada transaksi native dari script tersebut. Jangan mengubah histori agar eligible.
Fixture baru `script/test_fase2_mo_yield_fixture_rollback.py` di main (`b50e4e2`, `9bcb8ae`, `adc1506`), memakai Planning/RO/SO sementara, Simulasi Dampak sebelum Confirm SO, PP1/MR1 full, PP2/MR2 shortage, native Produce dan one-click PCK. Clock closing fixture sementara disimulasikan; bahan asli dari stock native, tidak menulis quant fiktif; peringatan konsumsi hanya dikonfirmasi via wizard resmi Odoo untuk BoM policy warning (bukan strict), tidak mengubah kebijakan. Pilihan pengujian: satu resep dikonsumsi sesuai rencana, hasil fisik berbeda; tidak mengubah Qty planned. Tidak ada commit data fixture.
Output Feri pada main `adc1506`:
```
FIXTURE_SLOT: 2026-12-29 S1 POLICY: Default Cutoff
FIXTURE_SO_IMPACT_AND_CONFIRM_PASS: 10042 1
MR_ISSUED: mr1 full PICKINGS: [266]
FIXTURE_SO_IMPACT_AND_CONFIRM_PASS: 10042 250
FIXTURE_SO_IMPACT_AND_CONFIRM_PASS: 10039 1
MR_ISSUED: mr2 shortage PICKINGS: [267]
NATIVE_MO_VARIANCE: MO1 ASN/MO/00096 PLAN: 250.0 DONE: 249.0
NATIVE_MO_VARIANCE: MO2 ASN/MO/00098 PLAN: 250.0 DONE: 252.0
NATIVE_MO_VARIANCE: MO2 ASN/MO/00097 PLAN: 250.0 DONE: 250.0
NATIVE_YIELD_RECEIPT_PROOFS: [{'wave': 'MO1', 'picking_id': 268, 'product_id': 2123, 'qty': 249}, {'wave': 'MO2', 'picking_id': 269, 'product_id': 2123, 'qty': 252}, {'wave': 'MO2', 'picking_id': 270, 'product_id': 2116, 'qty': 250}]
EXPLICIT_ROLLBACK_EXECUTED
FIXTURE_AND_STOCK_ROLLBACK_VERIFIED
NATIVE_MO1_MO2_FG_VARIANCE_ROLLBACK_PASS
DB_MUTATIONS: ROLLED_BACK
```
Ketiga MO Done, planned tetap 250 masing-masing; actual total 751 vs planned 750; receipts per wave/SKU benar, physical delta kitchen/PCK benar, repeat one-click tidak membuat duplikasi, snapshot PP1/PP2 tetap, tidak ada premature allocation/DO, stok dan reservasi kembali baseline, fixture records yang diperiksa hilang. Nomor dokumen dapat maju karena sequence; ID di atas adalah bukti transaksi sementara, bukan dokumen aktif. Ini native ORM QA di DEV, bukan GUI UAT, bukan sertifikasi Post Produksi/DO/Receipt untuk skenario varians baru. Tidak mengubah Fase1.

**NEXT:** lihat bagian 7, jangan ulang yield-only pada baseline yang sudah PASS.

## 6. REFERENSI WAJIB DIBACA BERURUTAN
- `doc/HANDOVER_ODOO_FROM_ZERO_2026-11-23_RO_TO_STORE_PASS.md` — Fase 1 dan kelanjutan DO/Store Receipt.
- `doc/HANDOVER_2026-11-25_FASE2_TIGA_KONSOLIDASI_SO_FIRST.md` — tiga konsolidasi dan prioritas SO.
- `doc/CHECKPOINT_2026-11-25_FASE2_TIGA_KONSOLIDASI_SO_FIRST_FREEZE.md` — frozen policy.
- `doc/CHECKPOINT_2026-11-25_FASE2_RO_SO_CLONE.md` — checkpoint kumulatif.
- `doc/CHECKPOINT_2026-12-09_FASE2_YIELD_VARIANCE_SCRAP_FG_PACKING.md` — keputusan lengkap yield/scrap dan kasus native 30→29 historis.
- `script/deploy_fase2_mo_yield_minimal_dev.sh`, `script/test_fase2_mo_yield_native_rollback.py`, dan `script/test_fase2_mo_yield_fixture_rollback.py` — bukti dan source untuk deployment/testing yang sudah selesai.

**Aturan interaksi:** pengguna ingin hasil konkret dan instruksi sangat singkat. Developer menyiapkan/mengubah file script di GitHub `main`; Feri cukup `git pull` dan menjalankan satu perintah script; minta output untuk tahap yang memang belum terbukti, tidak terus-menerus bercerita/ulang audit. Jangan pertanyakan info lingkungan yang sudah terdokumentasi.

## 7. SCRAP + YIELD — STAGED PASS DAN LIVE DEV DEPLOY PASS (11 Desember 2026)
**Penegasan owner terbaru:** PP1 dan PP2 adalah urutan PERENCANAAN, bukan urutan pengerjaan MO. Setelah SO Closing + PP2 final, MO1 dan MO2 dapat mulai menurut kesiapan material masing-masing, bisa paralel dan tidak wajib MO1 Done dahulu. Scrap setiap MO setelah MO tersebut Done dan sebelum konsolidasi handoff. One-click transfer ke PCK menunggu seluruh MO eligible Done. MO2 incremental tetap dihitung dari planned MO1 frozen, bukan actual MO1. Jangan melonggarkan guard closing. Uji awal `--early-scrap` salah mencoba Produce sebelum PP2, ditolak oleh guard native `PP2 wajib selesai sebelum pelaksanaan produksi MO1.`; rollback PASS; perubahan yang mencoba mengizinkan scrap pre-PP2 dikembalikan pada `f856e06`. Bukan keputusan mengubah flow bisnis.

- Audit native `74afc98`: dedicated Scrap location 248 (bukan Inventory Adjustment 11), native production_id/scrap_id tersedia, Inventory User create/read/write, 0 transaksi historis. Read-only PASS.
- Native Scrap `ee74669`: MO1 250-1=249, MO2 250-2=248; physical turun sesuai scrap, reserved tetap, rollback PASS. Pure reconciliation `0bf191e` PASS. Source adapter `9e6be36` PASS: SKU10042 net entitlement 497, free dapur 747 (jangan mengambil 250 stok di luar entitlement).
- Kandidat net PCK `038287c`: native transfer 249/248/250; reservation guard, immutability, duplicate transfer guard, late kitchen scrap guard, linked PCK scrap proof dan read-only Post Produksi PASS. SKU10042 historical receipt 497, PCK scrap 1, remaining receipt 496, PCK physical 746, reserved 50, free 696, supply upper bound 496. Tidak mengurangi physical/free dua kali. `NATIVE_MO_SCRAP_NET_PCK_STAGED_ROLLBACK_PASS`; rollback verified. Regression no-scrap yield pada kode kandidat `038287c` PASS (249/252/250; `NATIVE_YIELD_ON_SCRAP_CANDIDATE_REGRESSION_PASS`).
- Kandidat akhir sementara `f856e0607daacdf9182333ad04d1448cdabae583`: perubahan dari kandidat `038287c` adalah default action native MO Scrap, PP2 gate tetap. Run script pada `d5883f3` dengan `--operator-scrap` PASS: `PP2_BEFORE_PRODUCE_GUARD_PRESERVED_PASS`, `NATIVE_MO1_MO2_OPERATOR_SCRAP_PASS`, `NATIVE_MO_SCRAP_OPERATOR_AND_PCK_PASS`, rollback verified. Ordinary temporary MRP User + Inventory User, bukan manager; native Action→Scrap context prefill SKU/lokasi, native Validate. Bukti ORM, bukan GUI UAT. Tidak mengubah ACL/user permanen.
- **MO2-first PASS:** Feri menjalankan `--mo2-first` pada main `8f5663e` (kandidat tetap `f856e06`). MO2 ASN/MO/00120 Done 250 dan Scrap 2 sementara MO1 ASN/MO/00118 masih confirmed; marker `MO2_DONE_AND_SCRAP_WITH_MO1_UNFINISHED_PASS`. Premature PCK ditolak; sesudah kedua MO2 dan MO1 Done, receipt native 249/248/250, linked PCK Scrap 1 tetap menghasilkan historical receipt 497, remaining 496, Post Produksi read-only PASS, rollback verified. `NATIVE_MO2_FIRST_INDEPENDENT_PRODUCTION_SCRAP_PASS`, `DB_MUTATIONS: ROLLED_BACK`, `NO_LIVE_DEPLOY_NO_RESTART_NO_UPGRADE`. Bukti independent completion order, bukan simultaneous multi-transaction concurrency.
- **DEPLOY DEV — PASS:** Feri menjalankan `script/deploy_fase2_mo_scrap_dev.sh --apply` pada main `2fa6d80`, script `3200050`, pinned candidate `f856e0607daacdf9182333ad04d1448cdabae583`. Preflight baseline/compile PASS; delapan file (lima update dan tiga baru) terpasang pada `/opt/odoo19/custom-addons/ya_sale_production_capacity/models`; backup `/home/feri/backup-fase2-mo-scrap.sFsVJLcw`. Runtime methods verified from active addon: batch action, FG display, MO2 transfer, stock.scrap do_scrap, mrp.production button_scrap. Service active. Bukti log:
```
LIVE_SCRAP_REGISTRY_READONLY_PASS
DEPLOY_MAIN_MO_SCRAP_DEV_PASS
ODOO19_SERVICE_ACTIVE: YES
ONLY_EIGHT_FASE2_PYTHON_FILES_IN_SCOPE: YES
BUSINESS_DATA_WRITES: NONE; ADDON_UPGRADE: NONE
GUI_UAT: PENDING
```

## 8. NEXT — GUI DEV OPERATOR, BUKAN UAT SERVER
Gunakan database development `erp-yussyakmal-mrp-test-RO_SO` saja. Tidak ulang deploy/staged rollback yang PASS. Pilih batch TEST baru/eligible yang PP2 finalized, material siap, belum FG transfer/DO. Seluruh fixture rollback sebelumnya hilang; jangan gunakan nomor MO/picking sementara di log atau ubah histori batch 60/61. Belum ada bukti batch baru eligible permanen saat ini. Jika tidak ada, buat skenario test melalui flow normal pada slot baru; jangan inject quant, bypass cutoff, atau mengubah transaksi historis. Perubahan melalui GUI adalah transaksi test sungguhan, bukan rollback shell.
- MO Produksi: pilih satu MO test Done, Action → Scrap. SKU dan lokasi dapur + Scrap default, alasan dan Qty diisi operator, no replenish. Native Scrap Products. Operator ordinary MRP User + Inventory User (akses real user tetap perlu GUI verify). MO2 dapat Done/Scrap dahulu, MO1 tidak wajib Done dahulu.
- Produk Jadi ke Packing: cek Hasil Aktual, Scrap Dapur, Qty Netto, Qty Terkirim. Saat MO lain belum Done, status menunggu; saat semua Done, Pindahkan ke Packing oleh Packing Admin. Lihat Mutasi ke Packing, cek native receipt netto dan tidak ada duplikasi. Post Produksi baca supply/remaining receipt; belum release allocation/DO sampai pengujian disepakati.
- Langkah awal GUI: buka menu MO Produksi dan pilih MO test eligible; screenshot form/action sebelum posting. Jika tidak tersedia, laporkan tampilan daftar/filter; jangan posting pada data historis. Tidak perlu lagi tes staged yang sudah PASS. Semua-zero batch masih memerlukan keputusan terpisah; mandatory reason/approval policy dan PCK scrap posting guard di luar bukti saat ini. Pengujian native membuktikan pembacaan linked PCK scrap dan batas supply, bukan pengamanan posting PCK scrap. Belum UAT server/production atau regresi penuh allocation/DO/store receipt untuk varians; Fase1 tetap.
