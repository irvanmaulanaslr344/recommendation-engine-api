```markdown
# Recommendation Engine API

Backend REST API berbasis **Modular Monolith** dengan **FastAPI**, **MySQL 8.4**, **Redis 7**, dan **Item-Based Collaborative Filtering (Cosine Similarity)** menggunakan dataset **MovieLens 100K**.

## Arsitektur & Fitur Utama
- **Authentication & RBAC:** Argon2id password hashing, JWT access token, refresh token rotation dengan deteksi reuse attack, dukungan Bearer + HttpOnly Cookie, dan rate limiting login.
- **Item & Interaction Management:** CRUD film (search, filter genre/tahun, sorting, pagination), rating aktif unik per user-item, histori `VIEW` berulang, transaksi ACID (`SELECT ... FOR UPDATE`), serta proteksi BOLA.
- **Recommendation Engine:** Sparse User-Item Matrix (`SciPy`/`Pandas`), Cosine Similarity Top-K, Bayesian Average popular items, Cold Start fallback (preferensi genre → popularitas), model versioning (`model_v1`, `model_v2`, ...), dan evaluasi `Precision@K`, `Recall@K`, `NDCG@K`.
- **Caching & Reliability:** Redis read-through cache dengan fallback aman ke MySQL, invalidasi cache otomatis, HTTP caching (`ETag`, `304 Not Modified`, `Cache-Control` private/public), serta HTTP security headers.
- **Testing:** Unit, Integration, Security/OWASP, dan Functional E2E tests menggunakan Pytest.

## Tech Stack
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy, Alembic
- **Database & Cache:** MySQL 8.4, Redis 7
- **ML / Data:** Pandas, SciPy
- **Infra & Deployment:** Docker, Docker Compose, Vercel (serverless API ready)

## Struktur Folder Utama
```text
├── alembic/            # Konfigurasi & revisi migrasi database
├── api/index.py        # Entrypoint deployment Vercel
├── app/                # Kode utama (api, core, cache, database, ml, models, repositories, schemas, services)
├── data/datasets/      # Lokasi dataset MovieLens 100K (ml-100k di-ignore di Git)
├── scripts/            # bootstrap.ps1, import_movielens.py, train_model.py, profile_performance.py
├── tests/              # Unit, integration, security, dan functional E2E tests
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
└── vercel.json

```

## Menjalankan Secara Lokal (Docker Compose)

### Opsi 1: Otomatis via Script Bootstrap (Windows / PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\bootstrap.ps1

```

*(Pastikan variabel `JWT_SECRET_KEY` di file `.env` sudah terisi nilai acak sebelum menjalankan aplikasi.)*

### Opsi 2: Langkah Manual

1. Salin file environment dan isi `JWT_SECRET_KEY`:
```bash
cp .env.example .env

```


Generate secret acak:
```powershell
# PowerShell
[Convert]::ToBase64String((1..32 | ForEach-Object { Get-Random -Maximum 256 }))

```


```bash
# Bash / OpenSSL
openssl rand -hex 32

```


2. Jalankan container MySQL 8.4, Redis 7, dan FastAPI:
```bash
docker compose up --build -d

```


3. Cek status container hingga semuanya `healthy`:
```bash
docker compose ps

```


4. Jalankan migrasi database, import dataset MovieLens 100K, dan latih model awal:
```bash
docker compose exec api alembic upgrade head
docker compose exec api python scripts/import_movielens.py
docker compose exec api python scripts/train_model.py --top-k 50

```


5. Akses aplikasi:
* **Health Check:** `http://localhost:8000/health`
* **Swagger UI:** `http://localhost:8000/docs`



> **Catatan Dataset:** Folder `data/datasets/ml-100k/` dan file `ml-100k.zip` tidak disimpan di repository Git. Pastikan script `import_movielens.py` dapat mengakses dataset (atau letakkan manual di `data/datasets/ml-100k/`).

## Profiling & Testing

```bash
docker compose exec api python scripts/profile_performance.py
docker compose exec api pytest -v

```

## Deployment ke Vercel

Vercel bersifat *stateless* sehingga MySQL dan Redis harus disediakan sebagai layanan eksternal.

1. Siapkan **Managed MySQL 8.4** dan **Redis TLS** (`rediss://...`).
2. Import repository GitHub ke Vercel.
3. Isi **Environment Variables** mengacu pada `.env.production.example`:
* `APP_ENV=production`
* `DEBUG=false`
* `COOKIE_SECURE=true`
* `JWT_SECRET_KEY` (secret acak khusus produksi)
* `DATABASE_URL`
* `REDIS_URL`
* `CORS_ORIGINS`


4. Jalankan migrasi, import data, dan training sekali terhadap database produksi dari mesin lokal atau scheduled job/CI terpisah (bukan di dalam request HTTP):
```bash
alembic upgrade head
python scripts/import_movielens.py
python scripts/train_model.py --top-k 50

```


5. Lakukan smoke test pada `/health`, `/api/v1/popular?n=5`, dan `/api/v1/auth/login`.

```

Setelah di-paste dan disimpan ke `README.md`, jalankan:
```powershell
git add README.md
git commit -m "docs: update README"
git push

```
