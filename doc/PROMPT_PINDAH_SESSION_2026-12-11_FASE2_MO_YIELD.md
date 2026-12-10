# PROMPT PINDAH SESSION — ODOO FROM ZERO / FASE 2 / MO1 MO2 YIELD
Salin seluruh teks setelah garis pemisah ke sesi baru.

---

Lanjutkan proyek **ODOO FROM ZERO**, Odoo 19 Community YA Bakery, langsung dari checkpoint resmi terbaru:
`doc/CHECKPOINT_2026-12-11_FASE2_MO_YIELD_DEV_DEPLOY_HANDOVER.md`
di repository GitHub **`yussyakmal-dotcom/odoofromzero`, branch `main`**.

**WAJIB buka dan baca sendiri dokumen tersebut, lalu ikuti referensi handover Fase 1, tiga konsolidasi Fase 2, checkpoint 25 November, checkpoint desain yield/scrap 9 Desember, dan source yang disebut di dalamnya.** Jangan hanya membaca checkpoint terbaru tanpa memahami big picture PP1→MO1→PP2→MO2→FG Dapur→PCK→Post Produksi→DO→Store Receipt.

**Status nyata saat pindah:**
- Perbaikan minimal MO1/MO2 untuk hasil produksi **kurang / lebih** sudah di-merge ke `main` via PR #3, squash commit `f639034d2e6255deed6baef897efd486e36947cb`. Hanya 4 file kode Fase 2. PR #2 eksperimen scrap+yield sudah ditutup tanpa merge; JANGAN DIPAKAI. Scrap belum implementasi di main.
- Feri pernah menjalankan pure test: `PURE_MO2_YIELD_VARIANCE_PASS` dan `STATIC_FASE2_MO1_MO2_PCK_INTEGRITY_PASS`. GitHub Actions source PASS. **Belum ada bukti native E2E PASS.**
- Feri telah `git pull` berhasil tetapi script deploy lama berhenti: `STOP: Repo or existing deployed addon not found`, karena hardcoded path. **Tidak ada live file yang diubah oleh percobaan itu.**
- Script deployment `script/deploy_fase2_mo_yield_minimal_dev.sh` telah diperbaiki di **main** pada commit `214ace31996d14a604b05120a0b2be1bae6a7640`: sekarang deteksi lokasi addon dari `addons_path` Odoo. **Belum ada output Feri atas versi baru.**
- Server development `odoo19c`; user `feri`; repo `~/odoofromzero`; service `odoo19`; config `/etc/odoo19.conf`; Python `/opt/odoo19/venv/bin/python3`; bin `/opt/odoo19/odoo/odoo-bin`; database `erp-yussyakmal-mrp-test-RO_SO`.
- Langkah Feri **yang sudah diberikan dan sedang menunggu hasil**:
  ```bash
  cd ~/odoofromzero && git pull --ff-only && bash script/deploy_fase2_mo_yield_minimal_dev.sh --apply
  ```
  Target output `DEPLOY_MAIN_MO_YIELD_DEV_PASS`. Bila STOP, diagnosis hanya masalah itu berdasar output path addon. **Jangan mengulang source audit/pure test yang sudah PASS atau membuat branch lagi.**
- Setelah deploy PASS, lanjut dengan `script/test_fase2_mo_yield_native_rollback.py` dari GitHub main melalui Odoo shell pada DB development saja; script fail-closed, rollback, harus memiliki batch eligible. Jangan klaim native PASS bila belum dijalankan.
- Aturan bisnis: planned PP1/PP2 immutable, actual native finished move bisa 29/30 atau 32/30, jangan membuat stok palsu; prioritas final PCK **SO full → RO Paket → RO toko partial/0**, surplus tidak otomatis dialokasikan.

**Cara kerja wajib:** semua script/perbaikan dibuat dahulu di GitHub **main**. Feri hanya jalankan `git pull` + perintah script singkat pada server dan kirim output. Jangan menulis skrip panjang untuk diketik operator, jangan membuat patch bertumpuk, jangan membuka ulang desain yang sudah disetujui, jangan mempertanyakan server/config/path yang sudah tercatat. Jangan mengutak-atik bagian proyek di luar scope aktif. Setiap kali benar-benar perlu mengubah kode: satu akar masalah, perubahan minimal, bukti PASS, lanjut.

**Sekarang:** tunggu/analisis output deploy Feri berikutnya dan selesaikan sampai native MO1/MO2→PCK PASS. Jawab ringkas dan konkret.
