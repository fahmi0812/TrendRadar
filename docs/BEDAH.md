# Bedah video pendek (ulang tiap bulan, CPU, $0)

Pipeline supaya agent lain (misalnya Muse7-Agency di VM Linux biasa) bisa mengulang riset formula video pendek tanpa Apify.

## Perintah

```bash
pip install -r requirements.txt
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-bedah.txt
sudo apt-get install -y ffmpeg tesseract-ocr tesseract-ocr-jpn tesseract-ocr-kor tesseract-ocr-ind libsndfile1

# 1. Unduh library (idempotent: file yang sudah ada dilewati)
python -m trendradar videos --out ./library --markets JP,KR,ID,US --top 50 --under 30 --links-csv links.csv

# 2. Layer 1 + sound design / VFX (CPU):
#    ffprobe, scene detect (fps=5, thr 0.30, debounce 0.25s),
#    loudness, OCR 3 detik pertama (conf>=75), whisper small int8 6 detik pertama,
#    Demucs htdemucs, YAMNet SFX, librosa beat-sync ±80ms, heuristic VFX.
#    Stage C menulis library/bedah/audio_vfx/{platform}__{country}__{id}.json
#    Batch 569 video bersifat resumable: JSON yang sudah ada dilewati kecuali --force.
python -m trendradar bedah --library ./library --workers 2

# Opsional
python -m trendradar bedah --library ./library --skip-audio-vfx
python -m trendradar bedah --library ./library --force --workers 1
python -m trendradar bedah --library ./library --skip-separation --skip-song

# 3. Agent LLM menulis formulas.json dari report + sheet (lihat bawah)
python -m trendradar formulas validate ./formulas.json
python -m trendradar formulas publish ./formulas.json
```

`--links-csv` hanya untuk Instagram dan X (plus URL lain yang kamu tempel). Jangan login. Tautan yang tembok login ditandai `login_walled` di `failed.csv`. Douyin tidak diunduh (butuh cookies): hanya `douyin-hot.csv` dari hot list.

TikTok negara = tebakan dari bahasa hashtag; `source_query` memuat `[country_guess_weak]`. Video `under` harus berumur ≥3 hari menurut **tanggal unggah nyata**. Video >180 detik dibuang.

Snapshot riset 25 Des 2026 (tanpa mp4): `data/bedah/2026-12-25/`.

## Stage C — sound design & VFX (CPU, open source)

Aktif secara default di `trendradar bedah`. Tidak butuh GPU atau API berbayar.

| Stage | Tool | Output |
| --- | --- | --- |
| Audio separation | Demucs `htdemucs` 4-stem, CPU | `vocals`, `music` = drums+bass+other, `sfx` = `other` (residual non-vokal) |
| SFX tagging | YAMNet ONNX (`onnxruntime`, CPU) pada stem `sfx` | event per detik: `t_sec`, `label`, `category`, `confidence` |
| Beat vs cut | librosa | `bpm`, `beat_times_sec`, `beat_sync_pct` (cut dalam ±80 ms dari beat) |
| Heuristic VFX | OpenCV + NumPy | `zoom_push_in`, `shake`, `flash_whiteout`, `color_shift`, `speed_ramp` |
| Song recognition | AudD, hanya jika `AUDD_API_TOKEN` ada di environment | artist/title/album/release_date; jika token kosong: `{"enabled": false, "skipped_reason": "AUDD_API_TOKEN not set"}` |

Token AudD dibaca hanya dari `os.environ.get("AUDD_API_TOKEN")`. Jangan taruh token di repo, log, atau JSON.

Skema per video: [`schemas/audio_vfx.schema.json`](../schemas/audio_vfx.schema.json). Cache stem: `library/bedah/stems/{key}/`. Model YAMNet diunduh sekali ke `~/.cache/trendradar/yamnet.onnx`.

Video rusak, bisu, atau tanpa audio tidak menghentikan batch: status `error` / stem dilewati, JSON tetap ditulis, proses lanjut.

Kolom ringkas Stage C juga masuk `metrics.csv` (`sfx_density_per_sec`, `beat_sync_pct`, `vfx_density_per_min`, …) supaya evidence formula bisa dilacak.

## Langkah LLM (wajib)

`formulas.json` **tidak** dihitung otomatis. Agent menulisnya dari:

- `library/bedah/report.json` — median top vs under dan lama (≤2024) vs baru per platform × negara
- `library/bedah/metrics.csv` — angka per video
- `library/bedah/audio_vfx/*.json` — SFX, beat-sync, VFX, lagu (opsional)
- `library/bedah/sheets/*.jpg` — contact sheet (gerak di 0,2s, hook visual)
- `library/bedah/visual_tags.csv` — jika sudah ditag

Bandingkan **top vs under** dan **evergreen ≤2024 vs 2025–26**. Setiap angka di `findings[].evidence` dan `formulas[].evidence` harus bisa dilacak ke `report.json`, `metrics.csv`, atau `audio_vfx/*.json` (jangan mengarang). Teks Indonesia dari laporan tetap ditulis apa adanya.

Skema: [`schemas/formulas.schema.json`](../schemas/formulas.schema.json). 12 formula (F01–F04 `evergreen_upgrade`, F05–F08 `current`, F09–F12 `out_of_box`) dan 5 temuan K01–K05. Field opsional baru: `sfx_per_sec`, `beat_sync_pct`, `vfx_patterns`, `sound_design`. File lama tanpa field itu tetap lolos `formulas validate`.

Web app yang di-host **tidak** butuh `requirements-bedah.txt`.
