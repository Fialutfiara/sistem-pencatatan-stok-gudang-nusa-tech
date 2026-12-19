# Sistem Pencatatan Stok Gudang Nusa Tech

Aplikasi pencatatan stok gudang berbasis Flask dengan tiga role: Petugas, Kepala, dan Owner. Role membatasi menu serta tindakan di server. Setiap dashboard menampilkan empat KPI dan empat kartu informasi yang dihitung dari data aplikasi.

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

## 8. Deploy ke PythonAnywhere
1. Daftar akun Beginner gratis di [PythonAnywhere](https://www.pythonanywhere.com/registration/register/beginner/) dan verifikasi email.
2. Buka **Consoles → Bash**, lalu clone repository publik dan pasang dependensi:
   ```bash
   git clone https://github.com/Fialutfiara/sistem-pencatatan-stok-gudang-nusa-tech.git
   cd sistem-pencatatan-stok-gudang-nusa-tech
   mkvirtualenv --python=/usr/bin/python3.13 nusa-tech
   pip install -r requirements.txt
   ```
   Jika versi Python tersebut tidak tersedia, pilih versi yang tersedia di PythonAnywhere dan gunakan versi sama saat membuat Web App.
3. Buat Web App lewat **Web → Add a new web app → Manual configuration**. Pilih versi Python yang sama, atur virtualenv ke `~/.virtualenvs/nusa-tech`, dan isi source code serta working directory dengan `/home/<username>/sistem-pencatatan-stok-gudang-nusa-tech`.
4. Di Bash console, buat kunci sesi acak dan catat secara privat:
   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
   Buka tautan WSGI configuration file dari halaman **Web**. Pada bagian Flask, atur path proyek dan variabel rahasia berikut sebelum mengimpor aplikasi:
   ```python
   import os
   import sys

   project_home = "/home/<username>/sistem-pencatatan-stok-gudang-nusa-tech"
   if project_home not in sys.path:
       sys.path.insert(0, project_home)

   os.environ["SECRET_KEY"] = "<kunci-acak-yang-dibuat-di-console>"
   os.environ["SESSION_COOKIE_SECURE"] = "1"

   from app import app as application
   ```
   Ganti `<username>` dengan username PythonAnywhere Anda. File WSGI ini bersifat privat; jangan masukkan kunci ke Git atau bagikan di chat.
5. Inisialisasi database dan buat akun Kepala dari Bash console:
   ```bash
   cd ~/sistem-pencatatan-stok-gudang-nusa-tech
   workon nusa-tech
   python -m flask --app app init-db
   python -m flask --app app create-user
   ```
   Saat diminta role, masukkan `kepala`; kata sandi dimasukkan secara tersembunyi dan minimal 12 karakter.
6. Kembali ke halaman **Web**, tekan **Reload**, lalu buka `https://<username>.pythonanywhere.com`. Periksa `https://<username>.pythonanywhere.com/health`; login memakai akun Kepala yang baru dibuat.

Paket Beginner gratis membatasi resource dan akses internet keluar; sesuai untuk demo, bukan sistem stok penting. Simpan backup database secara rutin. File `render.yaml` tetap tersedia jika nanti memilih Render.

## 9. Role dan dashboard
- **Petugas:** melihat barang, riwayat, stok menipis, dan total stok; mencatat nota masuk/keluar; mengganti kata sandi sendiri.
- **Kepala:** semua akses Petugas, mengelola produk dan akun Petugas, membatalkan nota dengan alasan, melihat log aktivitas, dan mengekspor laporan.
- **Owner:** dashboard baca-saja, riwayat/log baca-saja, ekspor laporan, dan mengganti kata sandi sendiri.
- Setiap dashboard menampilkan empat KPI sesuai peran: Petugas melihat nota dan unit masuk/keluar hari ini serta stok menipis; Kepala melihat jumlah produk aktif, stok menipis, transaksi, dan pergerakan stok hari ini; Owner melihat produk aktif, total persediaan, unit keluar, dan produk tanpa transaksi barang keluar dalam 30 hari.
- Bagian KPI berada di atas empat kartu informasi dashboard. Stok menipis berarti stok saat ini di bawah batas minimum produk; transaksi yang dibatalkan tidak masuk hitungan KPI.
- Periode 30 hari menghitung hari ini dan 29 hari sebelumnya. Produk tanpa stok keluar adalah produk aktif dengan stok positif yang tidak memiliki transaksi keluar pada periode tersebut.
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
- `SECRET_KEY` digunakan untuk perlindungan CSRF dan sesi login. Pada PythonAnywhere, atur nilainya di WSGI file privat; jangan commit atau bagikan nilainya.
- Gunakan `SESSION_COOKIE_SECURE=1` pada hosting HTTPS agar cookie sesi hanya dikirim melalui koneksi aman.
- Database SQLite berada di folder `instance/`; backup rutin tetap diperlukan sebelum update atau perubahan konfigurasi.
- Stok awal produk yang lebih dari nol dicatat sebagai transaksi masuk.
- Jangan mengedit `current_stock` secara manual di database; gunakan transaksi stok agar riwayat tetap konsisten.
- Untuk penggunaan nyata, tambahkan backup rutin, audit stok fisik, dan pengaturan deployment yang aman.
