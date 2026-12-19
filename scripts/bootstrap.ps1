$ErrorActionPreference = "Stop"

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "File .env dibuat dari .env.example"
}

Write-Host "Menyalakan MySQL, Redis, dan API..."
docker compose up -d --build

Write-Host "Menunggu rec_api berstatus healthy..."
for ($i = 0; $i -lt 30; $i++) {
    $status = docker inspect --format='{{.State.Health.Status}}' rec_api 2>$null
    if ($status -eq "healthy") {
        break
    }
    Start-Sleep -Seconds 2
}

if (-not (Test-Path "alembic")) {
    Write-Host "Inisialisasi Alembic..."
    docker compose exec -T api alembic init alembic
    Write-Host "Catatan: pastikan alembic/env.py sudah mengarah ke app.models dan settings.database_url."
}

Write-Host "Menjalankan migrasi database..."
docker compose exec -T api alembic upgrade head

Write-Host "Mengimpor MovieLens 100K (idempotent)..."
docker compose exec -T api python scripts/import_movielens.py

Write-Host "Melatih model awal Top-K=50..."
docker compose exec -T api python scripts/train_model.py --top-k 50

Write-Host "Selesai. Cek http://localhost:8000/health dan http://localhost:8000/docs"
