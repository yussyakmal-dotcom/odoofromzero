# PROMPT PINDAH SESSION — ODOO FROM ZERO / FASE 2 / MO1 MO2 YIELD
Salin seluruh teks setelah garis pemisah ke sesi baru.

---

Lanjutkan proyek **ODOO FROM ZERO**, Odoo 19 Community YA Bakery, langsung dari checkpoint resmi terbaru:
`doc/CHECKPOINT_2026-12-11_FASE2_MO_YIELD_DEV_DEPLOY_HANDOVER.md`
di repository GitHub **`yussyakmal-dotcom/odoofromzero`, branch `main`**.

**WAJIB buka dan baca sendiri dokumen tersebut, lalu ikuti referensi handover Fase 1, tiga konsolidasi Fase 2, checkpoint 25 November, checkpoint desain yield/scrap 9 Desember, dan source yang disebut di dalamnya.** Jangan hanya membaca checkpoint terbaru tanpa memahami big picture PP1→MO1→PP2→MO2→FG Dapur→PCK→Post Produksi→DO→Store Receipt.

**Status nyata saat pindah:**
- PR #3 minimal yield-only merged main `f639034d2e6255deed6baef897efd486e36947cb`, empat file Fase 2 saja. PR #2 gabungan scrap+yield ditutup tanpa merge, JANGAN DIPAKAI.
- Pure/source PASS, deployment DEV PASS pada `8124fb3`; server `odoo19c`, service `odoo19`, DB `erp-yussyakmal-mrp-test-RO_SO`, active addon `/opt/odoo19/custom-addons/ya_sale_production_capacity/models`, backup tercatat dalam checkpoint. Tidak ada upgrade/DB write saat deployment.
- Native fixture script `script/test_fase2_mo_yield_fixture_rollback.py` pada `adc1506` telah dijalankan Feri dan PASS: MO1 plan250 actual249, MO2 plan250 actual252, MO2 plan250 actual250; native PCK receipt persis 249/252/250; snapshot tetap, repeat tidak menduplikasi transfer, no premature allocation/DO, rollback stock/reservation dan fixture diverifikasi. Marker `NATIVE_MO1_MO2_FG_VARIANCE_ROLLBACK_PASS`, `DB_MUTATIONS: ROLLED_BACK`. Jangan ulang.
- Batas bukti: DEV native ORM rollback, bukan GUI UAT, bukan deployment UAT/production, bukan pengujian ulang Post Produksi/DO/Store Receipt untuk varians baru. Scrap belum implementasi. 
- Kebijakan tetap: planned PP1/PP2 immutable, actual finished Done menentukan transfer, SO full/exception → RO Paket → RO toko partial/0, surplus tidak otomatis dialokasikan.
- Environment: user feri, repo ~/odoofromzero, config /etc/odoo19.conf, Python /opt/odoo19/venv/bin/python3, bin /opt/odoo19/odoo/odoo-bin. UAT erp-19632 berbeda server; jangan menyentuhnya tanpa scope owner.

**Cara kerja wajib:** semua script/perbaikan dibuat dahulu di GitHub **main**. Feri hanya jalankan `git pull` + perintah script singkat pada server dan kirim output. Jangan menulis skrip panjang untuk diketik operator, jangan membuat patch bertumpuk, jangan membuka ulang desain yang sudah disetujui, jangan mempertanyakan server/config/path yang sudah tercatat. Jangan mengutak-atik bagian proyek di luar scope aktif. Setiap kali benar-benar perlu mengubah kode: satu akar masalah, perubahan minimal, bukti PASS, lanjut.

**Sekarang:** lanjut evaluasi desain Scrap native MO1/MO2 terpisah, baca checkpoint 9 Desember dan source aktif dahulu. Jangan ulang yield yang PASS, jangan gunakan PR#2, jangan mengubah Fase1. Jangan klaim scrap atau UAT PASS. Jawab ringkas dan konkret.
