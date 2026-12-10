# SOURCE-ONLY IMPLEMENTATION — MO1 / MO2 ACTUAL YIELD & FG SCRAP

**Tanggal:** 2026-12-11 WIB  
**Branch:** `fix/fase2-mo1-mo2-yield-scrap-20261211`  
**Status:** **SOURCE MODIFIED, PURE TESTS AUTHORED BUT NOT YET EXECUTED ON DEVELOPMENT, NATIVE ROLLBACK TEST NOT YET PASS, NOT READY TO MERGE OR DEPLOY.**

## Keputusan owner yang dijaga

- Rencana PP1 / PP2 dan native MO planned Qty **tidak ditulis ulang** hanya untuk menyamakan hasil produksi.
- MO1 dan MO2 menerima Done actual kurang atau lebih dari rencana.
- Scrap barang jadi dari dapur memakai native `stock.scrap` yang terhubung ke MO, dicatat sekali; hasil layak transfer = Done actual – native Done scrap barang jadi dari dapur itu.
- Produk cacat **sebelum pernah menjadi stok barang jadi** tidak dibuatkan `stock.scrap` barang jadi fiktif. Catat native finished Done aktual lebih kecil dan proses loss dicatat terpisah.
- Scrap **setelah transfer ke Packing** tidak mengubah receipt yang sudah Done; efeknya sudah berada dalam free stock Packing. Jangan mengurangi dua kali.
- Perbedaan hasil normal, meski melebihi 1% pada satu MO kecil, bukan hard stop. Pelanggaran stock/free/reservation, rute, snapshot, atau bukti native tetap hard stop.
- SO → RO Paket → RO Toko tetap hak alokasi final; kelebihan hasil cetakan **tidak otomatis membuat jatah baru**.

## Perubahan source pada branch

1. `production_yield_native.py` membaca native `mrp.production.scrap_ids` → `stock.scrap.production_id` dan bukti `stock.move` Done dengan source dapur yang benar. Tidak menerima scrap material mentah, PCK, draft, atau MO lain.
2. `production_fg_scrap.py` + `production_fg_scrap_views.xml`: satu tombol **Scrap Produk Jadi** pada MO1/MO2 Done, membuka wizard yang hanya meminta Qty Rusak + alasan. Produk/MO/lokasi dipilih dari identitas native, bukan operator. Cek group, batch, frozen PP1, PP2 final, belum transfer, WIP exclusion, tracking, exact free quants. Native `stock.scrap.action_validate()` menurunkan stok; chatter menyimpan alasan.
3. `finished_packing_display.py`: tampilan Plan / Actual / Scrap / Layak Transfer / Terkirim. Varians valid tidak otomatis menjadi status `review`. Status tetap `review` pada mismatch native receipt/stock.
4. `ya_finished_packing_transfer/models/finished_packing.py`: **hanya extension hook, default Fase1 tak berubah**; Fase2 override menghitung MO1 eligible = native Done – verified native kitchen scrap.
5. `mo2_finished_goods_rules.py` + `mo2_finished_goods_wave.py`: MO2 eligible dihitung dari output Done kurang scrap, allow overproduction; verifikasi lokasi fisik dan reservasi tetap wajib.
6. `finished_packing_integration.py`: cek planned MO sama dengan snapshot, cek evidence Done + scrap valid, transfer atomik semua MO; tak ada fake stock.
7. `final_packing_supply.py`: receipt ke PCK harus sama net Done minus scrap kitchen; Packing free tetap pembatas; review/release dan DO tetap mempertahankan gate.
8. Manifest, model import, dan ACL wizard terdaftar. Perubahan source terbatas pada extension `ya_sale_production_capacity` dan satu benign Fase1 hook (perilaku default tak berubah).

## Contoh untuk pengujian

| Skenario | Frozen plan | Native finished Done | Native scrap di dapur | Dapur→PCK Done |
|---|---:|---:|---:|---:|
| Normal | 30 | 30 | 0 | 30 |
| Kurang, belum pernah masuk FG | 30 | 29 | 0 | 29 |
| Hasil penuh kemudian pecah | 30 | 30 | 1 | 29 |
| Hasil cetakan lebih | 30 | 32 | 0 | 32 |
| Hasil lebih kemudian rusak 1 | 30 | 32 | 1 | 31 |
| Rusak 1 setelah PCK receipt | 30 | 30 | 0 (kitchen) | 30; PCK free menjadi 29 |

Semua angka contoh selain 30→29 historis adalah skenario desain, bukan bukti transaksi database.

## Verifikasi berikut (belum dilakukan)

Dari repository checkout pada branch ini, **source-only tests tanpa Odoo dan tanpa DB**:

```bash
python3 -m compileall -q addons/ya_sale_production_capacity/models addons/ya_finished_packing_transfer/models
python3 script/test_fase2_ya_production_yield_pure.py
python3 script/test_fase2_ya_mo2_yield_variance_pure.py
```

Lalu verifikasi install/view/ACL dan native rollback test dengan kasus kurang/lebih/scrap pada **database pengembangan terisolasi**, tidak menerapkan perubahan ke transaksi aktif sebelum hasil terbukti. Perhatikan reservasi, transfer per dapur, native scrap cost, dan idempotency.

## Batas implementasi yang sengaja fail-closed

- Semua output FG dari suatu MO habis di-scrap (eligible = 0) belum memiliki kontrak native zero-line transfer untuk satu batch/kitchen; sistem **menolak handoff**, tidak membuat picking kosong atau stock fiktif.
- Produk tracked/lot, WIP, dan scrap material sebelum FG tercatat belum dicakup oleh wizard FG ini.
- Scrap saat MO belum Done bukan FG Done scrap. Operator mengisi finished Done aktual, bukan memaksa barang rusak di luar stok menjadi `stock.scrap` produk jadi.
- Jika stock free sudah dipakai/direservasi batch lain, handoff wajib gagal: tidak boleh menganggap produksi aktual sebagai entitlement di lokasi global.
- Waktu dan dampak nilai akuntansi native scrap serta hasil lebih perlu dibuktikan pada test native. Source-only tests tidak membuktikannya.
- Tidak ada klaim native end-to-end PASS pada branch ini.

**Keputusan untuk merge:** tunggu syntax/pure test, view load dan native rollback test kasus nyata. Jangan merge langsung hanya karena kode sudah committed.

## Update implementasi lanjutan — 11 Desember 2026 (source review + CI)

- **MO1 dapat mencatat scrap dapur sesudah MO1 Done meskipun PP2 belum final**. MO2 tetap mensyaratkan relasi native release PP2 valid. Scrap ditutup saat transfer FG batch sudah mulai; jangan membuat scrap dapur setelah perpindahan ke PCK.
- Pembaca `mrp.production.scrap_ids` menggunakan `sudo()` **untuk membaca evidence terikat MO saja**, karena Packing Admin/production user mungkin tidak punya ACL `stock.scrap`. Native scrap posting tetap menggunakan wizard guard dan operator group checks; tidak ada bypass action umum.
- MO1 menerapkan helper `reconcile_finished_yield(...)` dengan **exact kitchen physical minus reserved** (tanpa lot/owner/package), kemudian Fase2 tetap mewajibkan Odoo native assignment/Done pada picking.
- **Odoo 19 upstream source** terverifikasi: `stock.scrap.production_id` adalah relasi native ke `mrp.production`; `stock.scrap.action_validate()` memvalidasi dan memposting stock.move; scrap setelah MO Done default source adalah lokasi tujuan MO. `mrp.production.button_mark_done` dan `_post_inventory` memposting actual finished move, bukan memaksa nilai planned untuk setiap completed move. Risiko wizard backorder saat hasil kurang harus masuk uji operator.
- **GitHub Actions otomatis** pada branch ini: source Python compile, dua pengujian pure (`test_fase2_ya_production_yield_pure.py` dan `test_fase2_ya_mo2_yield_variance_pure.py`), XML well-formed **PASS** untuk push commit `7ee8538a` (run `48643181796`) dan pull request (run `48643197315`). Ini **bukan test native Odoo view-load atau stock posting**.
- **Rencana & actual tetap dipisah**. Jangan otomatis mengubah raw material consumed Qty pada over-yield; kasus kelebihan hasil cetakan berarti konsumsi bahan harus berdasarkan kejadian sebenarnya, bukan otomatis disamakan ke 32 unit.
- **Known pending**: uji wizard native scrap sesungguhnya, ACL/view, biaya, operator workflow 29/30 & 32/30, MO1 sebelum PP2, MO2 setelah PP2, PCK receipt, dan allocation/full SO. Semua masih fail-closed sampai tersedia bukti.
