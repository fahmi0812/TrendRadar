# Bedah video pendek (ulang tiap bulan, CPU, $0)

Pipeline supaya agent lain (misalnya Muse7-Agency di VM Linux biasa) bisa mengulang riset formula video pendek tanpa Apify.

## Perintah

```bash
pip install -r requirements.txt
pip install -r requirements-bedah.txt
sudo apt-get install -y ffmpeg tesseract-ocr tesseract-ocr-jpn tesseract-ocr-kor tesseract-ocr-ind

# 1. Unduh library (idempotent: file yang sudah ada dilewati)
python -m trendradar videos --out ./library --markets JP,KR,ID,US --top 50 --under 30 --links-csv links.csv

# 2. Layer 1: ffprobe, scene detect (fps=5, thr 0.30, debounce 0.25s),
#    loudness, OCR 3 detik pertama (conf>=75), whisper small int8 6 detik pertama
python -m trendradar bedah --library ./library

# 3. Agent LLM menulis formulas.json dari report + sheet (lihat bawah)
python -m trendradar formulas validate ./formulas.json
python -m trendradar formulas publish ./formulas.json
```

`--links-csv` hanya untuk Instagram dan X (plus URL lain yang kamu tempel). Jangan login. Tautan yang tembok login ditandai `login_walled` di `failed.csv`. Douyin tidak diunduh (butuh cookies): hanya `douyin-hot.csv` dari hot list.

TikTok negara = tebakan dari bahasa hashtag; `source_query` memuat `[country_guess_weak]`. Video `under` harus berumur ≥3 hari menurut **tanggal unggah nyata**. Video >180 detik dibuang.

Snapshot riset 25 Des 2026 (tanpa mp4): `data/bedah/2026-12-25/`.

## Langkah LLM (wajib)

`formulas.json` **tidak** dihitung otomatis. Agent menulisnya dari:

- `library/bedah/report.json` — median top vs under dan lama (≤2024) vs baru per platform × negara
- `library/bedah/metrics.csv` — angka per video
- `library/bedah/sheets/*.jpg` — contact sheet (gerak di 0,2s, hook visual)
- `library/bedah/visual_tags.csv` — jika sudah ditag

Bandingkan **top vs under** dan **evergreen ≤2024 vs 2025–26**. Setiap angka di `findings[].evidence` dan `formulas[].evidence` harus bisa dilacak ke `report.json` atau `metrics.csv` (jangan mengarang). Teks Indonesia dari laporan tetap ditulis apa adanya.

Skema: [`schemas/formulas.schema.json`](../schemas/formulas.schema.json). 12 formula (F01–F04 `evergreen_upgrade`, F05–F08 `current`, F09–F12 `out_of_box`) dan 5 temuan K01–K05.

Web app yang di-host **tidak** butuh `requirements-bedah.txt`.
