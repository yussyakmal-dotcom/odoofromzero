# CHECKPOINT — FASE 2: MO1/MO2 YIELD VARIANCE, DEPLOYMENT DEVELOPMENT
**Tanggal:** 2026-12-11 WIB  
**Proyek:** ODOO FROM ZERO / YA Bakery / Odoo 19 Community  
**Repository resmi:** https://github.com/yussyakmal-dotcom/odoofromzero — **main**  
**Status:** **SOURCE MINIMAL PASS; main sudah terbarui; DEVELOPMENT BELUM DEPLOY PASS; NATIVE E2E BELUM PASS.**  
**Instruksi owner:** lanjut bekerja seperti biasa: baca dokumentasi + source GitHub, buat script di GitHub **main**, Feri hanya menjalankan di server; jangan memindahkan pekerjaan ke branch baru, jangan menumpuk patch, jangan meminta audit/tes ulang yang sudah PASS. Jangan mengganti kebijakan bisnis demi algoritma.

## 1. BIG PICTURE — JANGAN DIHILANGKAN
Published Planning & Max → RO toko/RO Paket dan confirmed SO → PP1 (RO dan confirmed SO awal sesuai Design B) → native MO1 → PP2 (incremental SO-only MO2 bila shortage) → native MO2 → Kitchen FG Done → Internal Transfer native Dapur→PCK → Post Produksi/Final Packing → DO → Store Receipt.  
**Prioritas Packing final:** SO customer direct & komponen SO Paket (wajib full/exception) → RO Paket toko → RO toko biasa (boleh parsial atau 0); surplus tidak auto-dialokasikan. Frozen PP1/PP2 tetap historis, tidak ditulis ulang supaya cocok dengan hasil. Source stock harus native Done, exact location/free/reservasi, bukan qty rencana atau quant fiktif. Fase 1 jangan berubah. Tidak membuat perubahan di luar scope pengembangan saat ini.

## 2. PERBAIKAN YANG SUDAH DIKERJAKAN
Masalah: validasi lama menolak Done finished actual jika tidak sama dengan planned (contoh frozen 30, Done 29 atau 32). Owner menyetujui hasil kurang/lebih sah, tanpa hard stop persentase 1%.

**PR #2 (branch eksperimen gabungan yield + scrap) DITUTUP, TIDAK di-merge; JANGAN DIPAKAI.**  
**PR #3 — minimal yield-only — SUDAH di-merge/squash ke main** pada commit `f639034d2e6255deed6baef897efd486e36947cb`. Empat file kode Fase 2 yang berubah (hanya ini):
1. `addons/ya_sale_production_capacity/models/finished_packing_integration.py`: preflight native Done actual tidak wajib = frozen planned; rencana tetap wajib match snapshot; validasi transfer atomik dan reserve tetap.
2. `addons/ya_sale_production_capacity/models/finished_packing_display.py`: varians sah tidak otomatis status `review`; bukti receipt masih diperiksa.
3. `addons/ya_sale_production_capacity/models/final_packing_supply.py`: expected receipt berdasarkan actual Done, bukan planned; frozen native MO plan tetap diaudit.
4. `addons/ya_sale_production_capacity/models/mo2_finished_goods_rules.py`: MO2 over-yield native boleh bila fisik/free dapur cukup; jangan memakai planned sebagai ceiling.

Tidak ada perubahan kode addon Fase 1, tidak ada perubahan model/ACL/view/manifest, tidak perlu `-u` untuk patch Python ini. **Scrap native MO1/MO2 belum masuk main; dikerjakan terpisah setelah native yield transfer terbukti.**  
Skenario yield-only: plan30 → Done29 → transfer29; plan30→Done30→transfer30; plan30→Done32→transfer32 (semua wajib stok dan reservasi valid). Ini skenario uji, bukan bukti sudah terjadi.

## 3. BUKTI TES SEJAUH INI
Feri pernah menjalankan di worktree PR #3:
```
PURE_MO2_YIELD_VARIANCE_PASS
STATIC_FASE2_MO1_MO2_PCK_INTEGRITY_PASS
```
GitHub Actions compile/pure regression juga PASS (contoh run 48645680713 dan pemeriksaan sesudahnya). **PASS tersebut hanya source/pure, BUKAN native Odoo/GUI/deployment. Jangan diulang tanpa ada perubahan yang relevan.**

Script native rollback sudah tersedia pada `main`: `script/test_fase2_mo_yield_native_rollback.py`. Harus dijalankan dengan Odoo shell development **sesudah** kode aktif; script menolak DB di luar `erp-yussyakmal-mrp-test-RO_SO`, membutuhkan `YA_ROLLBACK_MO_YIELD_TEST=YES`, mencari batch dengan MO semua Done, PP2 finalized, belum transfer dan ada varians; uji transfer one-click native, PCK receipts, final supply, lalu ROLLBACK. Jika tidak ada tepat 1 batch eligible akan STOP (opsional set `YA_MO_YIELD_BATCH_ID`). Tidak mengarang data/menulis stok permanen.

## 4. DEVELOPMENT DAN KEJADIAN TERAKHIR
Server development yang digunakan Feri: `odoo19c`; user `feri`; repo `~/odoofromzero`; service `odoo19`; Odoo bin `/opt/odoo19/odoo/odoo-bin`; Python `/opt/odoo19/venv/bin/python3`; conf `/etc/odoo19.conf`; DB pengembangan fase 2 `erp-yussyakmal-mrp-test-RO_SO`.

Feri menjalankan:
```bash
cd ~/odoofromzero && git pull --ff-only && bash script/deploy_fase2_mo_yield_minimal_dev.sh --apply
```
`git pull --ff-only` **BERHASIL**, hingga main `f639034`, tetapi script deployment versi awal berhenti:
```
STOP: Repo or existing deployed addon not found
```
Sebab script lama **mengasumsikan** `/opt/odoo19/custom-addons/ya_sale_production_capacity/models` ada. **Belum ada file live yang diganti, belum restart dari percobaan itu, tidak ada deployment PASS.**

Perbaikan deploy script sudah langsung committed ke GitHub **main**, commit `214ace31996d14a604b05120a0b2be1bae6a7640`:
- `script/deploy_fase2_mo_yield_minimal_dev.sh` sekarang baca `addons_path` dari `/etc/odoo19.conf` (menggunakan Python Odoo dan sudo), mencari **tepat satu** addon `ya_sale_production_capacity` yang aktif pada configured path; jika 0/lebih dari 1 → STOP.
- Bandingkan hanya empat source file terhadap historical pre-fix baseline `5ff20aefb17eb229073726c09b03615aa7cb1a53` / `origin/main`, fail-closed terhadap local modifications, backup sebelum copy, restart `odoo19` bila --apply sukses, no DB writes/no module upgrade. Restart service bisa memengaruhi database lain yang dilayani service yang sama, ikuti praktik operasional biasa.
- Script hasil revisi **BELUM mendapat output Feri**. Jangan mengasumsikan sukses.

## 5. LANGKAH TUNGGAL BERIKUTNYA — JANGAN MENGULANG TES LAMA
**Tunggu/terima output Feri** untuk perintah yang sudah diberikan, jangan beri perintah berbeda tanpa alasan:
```bash
cd ~/odoofromzero && git pull --ff-only && bash script/deploy_fase2_mo_yield_minimal_dev.sh --apply
```
Target `DEPLOY_MAIN_MO_YIELD_DEV_PASS`. Jika `MATCHING_ACTIVE_ADDON_COUNT: 0` atau STOP lain, gunakan output `CONFIGURED_ADDONS_PATHS` dan `ACTIVE_ADDON_MODELS_PATH` untuk diagnosis **satu masalah itu saja**, jangan menebak path/membuat lokasi addon baru, jangan menulis banyak patch.
Jika DEPLOY PASS, jalankan skrip **yang sudah ada di GitHub main**, bukan kode Python panjang di chat; tes native rollback menggunakan Odoo shell terikat DB yang sudah ditentukan. Nilai hasil sesuai keluaran faktual, perbaiki satu akar masalah bila tes gagal. Jangan klaim native PASS sebelum benar-benar keluar `NATIVE_MO1_MO2_FG_VARIANCE_ROLLBACK_PASS`.

Setelah native yield PASS: barulah evaluasi fitur Scrap native sebagai pekerjaan terpisah, tanpa menggabung dua perubahan sebelum satu PASS.

## 6. REFERENSI WAJIB DIBACA BERURUTAN
- `doc/HANDOVER_ODOO_FROM_ZERO_2026-11-23_RO_TO_STORE_PASS.md` — Fase 1 dan kelanjutan DO/Store Receipt.
- `doc/HANDOVER_2026-11-25_FASE2_TIGA_KONSOLIDASI_SO_FIRST.md` — tiga konsolidasi dan prioritas SO.
- `doc/CHECKPOINT_2026-11-25_FASE2_TIGA_KONSOLIDASI_SO_FIRST_FREEZE.md` — frozen policy.
- `doc/CHECKPOINT_2026-11-25_FASE2_RO_SO_CLONE.md` — checkpoint kumulatif.
- `doc/CHECKPOINT_2026-12-09_FASE2_YIELD_VARIANCE_SCRAP_FG_PACKING.md` — keputusan lengkap yield/scrap dan kasus native 30→29 historis.
- `script/deploy_fase2_mo_yield_minimal_dev.sh` dan `script/test_fase2_mo_yield_native_rollback.py` — single source of truth untuk eksekusi berikutnya.

**Aturan interaksi:** pengguna ingin hasil konkret dan instruksi sangat singkat. Developer menyiapkan/mengubah file script di GitHub `main`; Feri cukup `git pull` dan menjalankan satu perintah script; minta output untuk tahap yang memang belum terbukti, tidak terus-menerus bercerita/ulang audit. Jangan pertanyakan info lingkungan yang sudah terdokumentasi.
