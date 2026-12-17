# Sistem Persediaan Toko Nusa Tech

Aplikasi web sederhana tanpa fitur login: kategori, master produk, transaksi stok masuk/keluar, dan riwayat transaksi. Menggunakan Python, Flask, SQLite, SQLAlchemy, dan Flask-WTF.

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

## 5. Atur akses administrator
Aplikasi dilindungi oleh satu akun administrator. Tetapkan `ADMIN_USERNAME` dan `ADMIN_PASSWORD_HASH` sebagai environment variable; tanpa keduanya aplikasi menolak akses ke halaman persediaan. Buat hash kata sandi secara lokal (masukan kata sandi tidak ditampilkan):
```powershell
py -c "from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass('Kata sandi admin: ')))"
```
Simpan hasil hash sebagai `ADMIN_PASSWORD_HASH`, bukan kata sandi aslinya. Untuk menjalankan lokal di PowerShell, tetapkan variabel pada terminal yang sama sebelum menjalankan aplikasi:
```powershell
$env:ADMIN_USERNAME = "admin"
$env:ADMIN_PASSWORD_HASH = "<hash-yang-dibuat-di-atas>"
$env:SECRET_KEY = (py -c "import secrets; print(secrets.token_hex(32))")
```
Jangan menyimpan nilai rahasia ke Git atau membagikannya. `.env.example` hanya contoh nama variabel dan tidak dimuat otomatis.

## 6. Buat database
Jalankan dari folder yang berisi `app.py`:
```bash
flask --app app init-db
```
Perintah ini membuat file SQLite dan tabel, akun internal untuk mencatat transaksi, serta dua kategori awal:
- Perangkat Elektronik
- Aksesori Komputer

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
4. Saat diminta, isi `ADMIN_USERNAME` dan hash `ADMIN_PASSWORD_HASH` yang dibuat secara lokal. Jangan mengisi kata sandi mentah atau menambahkannya ke file proyek.
5. Tinjau layanan dari `render.yaml`, pilih **Apply**, lalu tunggu build dan deploy selesai.
6. Buka URL `onrender.com` dan masuk menggunakan username serta kata sandi yang dipakai untuk membuat hash.

Konfigurasi Blueprint memasang dependensi, membuat tabel/kategori awal, menjalankan Gunicorn, dan membuat `SECRET_KEY` otomatis. Rute `/health` dipakai untuk pemeriksaan kesehatan tanpa membuka data persediaan. Paket Free memakai SQLite pada disk sementara; data dapat hilang ketika layanan dibuat ulang atau di-deploy ulang. Gunakan hanya untuk demo, bukan catatan stok penting.

## 9. Cara menggunakan
1. Buka **Kategori** dan pilih kategori.
2. Klik **Tambah produk**, isi nama, kategori, dan stok awal.
3. Buka **Catat Stok** untuk merekam barang masuk atau keluar.
4. Buka **Riwayat** untuk filter berdasarkan produk, jenis, dan tanggal.
5. Dashboard menampilkan ringkasan produk dan pergerakan stok.

## 10. Contoh pengujian
- Tambahkan produk Keyboard dengan stok awal 10 unit.
- Catat barang masuk 5 unit. Stok seharusnya menjadi 15.
- Catat barang keluar 6 unit. Stok seharusnya menjadi 9.
- Coba catat barang keluar 20 unit. Sistem harus menolak transaksi tersebut.
- Buka riwayat dan pastikan transaksi muncul dengan tanggal yang benar.

## 11. ERD dan struktur tabel
- `users`: akun internal untuk mengaitkan transaksi ke database; bukan fitur login
- `categories`: `id` (PK), `name`
- `products`: `id` (PK), `name`, `category_id` (FK), `current_stock`
- `stock_transactions`: `id` (PK), `product_id` (FK), `user_id` (FK), `type`, `quantity`, `transaction_date`, `notes`, `created_at`

Relasi:
- `categories` 1 — N `products`
- `products` 1 — N `stock_transactions`
- akun internal 1 — N `stock_transactions`

## Catatan penting
- Semua halaman data membutuhkan login administrator. Lindungi kata sandi dan `SECRET_KEY`; atur sebagai environment variable privat pada hosting.
- `SECRET_KEY` digunakan untuk perlindungan CSRF dan sesi login. Render membuat nilai acak otomatis.
- Paket Free Render memakai SQLite pada disk sementara. Data dapat hilang saat layanan dibuat ulang atau di-deploy ulang; jangan gunakan untuk catatan stok penting tanpa penyimpanan persisten dan backup.
- Stok awal produk yang lebih dari nol dicatat sebagai transaksi masuk.
- Jangan mengedit `current_stock` secara manual di database; gunakan transaksi stok agar riwayat tetap konsisten.
- Untuk penggunaan nyata, tambahkan backup rutin, audit stok fisik, dan pengaturan deployment yang aman.
