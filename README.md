# Sistem Pencatatan Stok Gudang Nusa Tech

Aplikasi pencatatan stok gudang berbasis Flask dengan tiga role: Petugas, Kepala, dan Owner. Role membatasi menu serta tindakan di server. Dashboard setiap role menampilkan empat kartu yang dihitung dari data aplikasi.

## 1. Persyaratan
- Python 3.10 atau lebih baru
- VS Code (disarankan)
- Koneksi internet saat instalasi paket Python

## 2. Buka folder proyek
Ekstrak ZIP, lalu buka folder `nusa_tech_inventory` di VS Code.

## 3. Buat virtual environment
Windows PowerShell:
```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```
Jika PowerShell menolak aktivasi, gunakan Command Prompt:
```bat
py -m venv .venv
.venv\Scripts\activate.bat
```

macOS/Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
```

## 4. Instal paket
```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 5. Siapkan akun Kepala awal
`ADMIN_USERNAME` dan `ADMIN_PASSWORD_HASH` digunakan untuk membuat akun awal dengan role **Kepala** saat `init-db`. Buat hash secara lokal; kata sandi tidak ditampilkan:
```powershell
py -c "from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass('Kata sandi admin: ')))"
```
Simpan hash, bukan kata sandi mentah. Di PowerShell, atur variabel untuk terminal yang sama:
```powershell
$env:ADMIN_USERNAME = "admin"
$env:ADMIN_PASSWORD_HASH = "<hash-yang-dibuat-di-atas>"
$env:SECRET_KEY = (py -c "import secrets; print(secrets.token_hex(32))")
```
Untuk akun Owner awal, opsional atur `OWNER_USERNAME` dan `OWNER_PASSWORD_HASH` dengan cara yang sama. Jangan masukkan nilai asli ke Git; `.env.example` hanya dokumentasi dan tidak dimuat otomatis.

## 6. Buat database
Jalankan dari folder yang berisi `app.py`:
```bash
flask --app app init-db
```
Perintah ini membuat/memperbarui tabel tanpa menghapus data lama, membuat akun awal dari variabel yang diatur, dan menyiapkan dua kategori:
- Perangkat Elektronik
- Aksesori Komputer

Jika database sudah pernah dibuat, jalankan kembali `init-db` sebelum menjalankan aplikasi agar kolom role, batas minimum stok, dan pembatalan nota ditambahkan secara aman.

Jika perintah `flask` tidak dikenali, coba:
```bash
python -m flask --app app init-db
```

## 7. Jalankan aplikasi
```bash
flask --app app run --debug
```
Atau:
```bash
python app.py
```
Buka browser ke `http://127.0.0.1:5000`.

## 8. Deploy ke Render
1. Pastikan commit terbaru sudah di-push ke GitHub.
2. Login ke [Render](https://render.com/) dan hubungkan GitHub jika diminta.
3. Pilih **New + → Blueprint**, lalu pilih repository proyek ini.
4. Saat diminta, isi `ADMIN_USERNAME` dan hash `ADMIN_PASSWORD_HASH` yang dibuat secara lokal. Ini menjadi akun Kepala awal. Jangan mengisi kata sandi mentah atau menambahkannya ke file proyek. `OWNER_USERNAME`/`OWNER_PASSWORD_HASH` hanya diperlukan jika ingin membuat akun Owner awal saat deployment pertama.
5. Tinjau layanan dari `render.yaml`, pilih **Apply**, lalu tunggu build dan deploy selesai.
6. Buka URL `onrender.com` dan masuk dengan kredensial Kepala. Kepala dapat membuat akun Petugas; kredensial sementara ditampilkan sekali dan harus diganti saat login pertama. Role Owner dapat dibuat dengan konfigurasi awal atau perintah CLI `create-user`.

Konfigurasi Blueprint memasang dependensi, membuat tabel/kategori awal, menjalankan Gunicorn, dan membuat `SECRET_KEY` otomatis. Rute `/health` dipakai untuk pemeriksaan kesehatan tanpa membuka data persediaan. Paket Free memakai SQLite pada disk sementara; data dapat hilang ketika layanan dibuat ulang atau di-deploy ulang. Gunakan hanya untuk demo, bukan catatan stok penting.

## 9. Role dan dashboard
- **Petugas:** melihat barang, riwayat, stok menipis, dan total stok; mencatat nota masuk/keluar; mengganti kata sandi sendiri.
- **Kepala:** semua akses Petugas, mengelola produk dan akun Petugas, membatalkan nota dengan alasan, melihat log aktivitas, dan mengekspor laporan.
- **Owner:** dashboard baca-saja, riwayat/log baca-saja, ekspor laporan, dan mengganti kata sandi sendiri.
- Setiap dashboard memiliki empat kartu. Nilai stok menipis menggunakan batas minimum produk; barang paling banyak keluar dan tidak bergerak dihitung untuk 30 hari terakhir.
- Akun dibuat melalui **Akun Petugas** oleh Kepala. Untuk membuat akun Owner setelah inisialisasi, jalankan `flask --app app create-user` di terminal yang memiliki akses database lalu pilih role `owner`.
- Untuk mengganti username akun Kepala, jalankan `flask --app app rename-head` di terminal dan ikuti prompt. Perubahan dicatat di log aktivitas; kata sandi tidak berubah.
- Jangan hapus produk/nota yang memiliki riwayat. Produk dinonaktifkan; pembatalan nota mempertahankan jejak audit dan mengoreksi stok.

## 10. Contoh pengujian
- Tambahkan produk Keyboard dengan stok awal 10 unit.
- Catat barang masuk 5 unit. Stok seharusnya menjadi 15.
- Catat barang keluar 6 unit. Stok seharusnya menjadi 9.
- Coba catat barang keluar 20 unit. Sistem harus menolak transaksi tersebut.
- Buka riwayat dan pastikan transaksi muncul dengan tanggal yang benar.
- Jalankan tes role dan migrasi dengan `python -m unittest discover -s tests -v`.

## 11. Struktur tabel
- `users`: username, hash kata sandi, role, status akun
- `categories`: `id` (PK), `name`
- `products`: `id` (PK), `name`, `category_id` (FK), `current_stock`, `minimum_stock`, status aktif
- `stock_transactions`: produk/pengguna, jenis/jumlah/tanggal, catatan, serta alasan dan waktu pembatalan
- `activity_logs`: pengguna, jenis perubahan, detail, dan waktu

Relasi:
- `categories` 1 — N `products`
- `products` 1 — N `stock_transactions`
- `users` 1 — N `stock_transactions` dan `activity_logs`

## Catatan penting
- Semua halaman data membutuhkan akun. Izin diperiksa di server, bukan hanya dengan menyembunyikan menu.
- Login awal Kepala dapat disiapkan lewat environment; akun Petugas wajib mengganti kata sandi sementara saat login pertama.
- `SECRET_KEY` digunakan untuk perlindungan CSRF dan sesi login. Render membuat nilai acak otomatis.
- Paket Free Render memakai SQLite pada disk sementara. Data dapat hilang saat layanan dibuat ulang atau di-deploy ulang; jangan gunakan untuk catatan stok penting tanpa penyimpanan persisten dan backup.
- Stok awal produk yang lebih dari nol dicatat sebagai transaksi masuk.
- Jangan mengedit `current_stock` secara manual di database; gunakan transaksi stok agar riwayat tetap konsisten.
- Untuk penggunaan nyata, tambahkan backup rutin, audit stok fisik, dan pengaturan deployment yang aman.
