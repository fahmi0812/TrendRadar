"""Build public/data/formulas.json from the Bedah page + bedah-metrics.csv."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METRICS = ROOT / "public" / "data" / "bedah-metrics.csv"
OUT = ROOT / "public" / "data" / "formulas.json"
SOURCE_PAGE = (
    "https://cursor.com/canvas/store-86c440cc-1c7b-4bdd-9d16-c83fca200e50/"
    "286d14ea-4d71-4976-8d57-62c9168e9bd9"
)


def _int(value):
    text = (value or "").strip()
    if not text:
        return None
    return int(float(text))


def _float(value):
    text = (value or "").strip()
    if not text:
        return None
    return float(text)


def load_metrics() -> dict[str, dict]:
    by_url = {}
    with METRICS.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            by_url[row["url"]] = row
    return by_url


def examples(metrics: dict[str, dict], urls: list[str]) -> list[dict]:
    rows = []
    for url in urls:
        row = metrics.get(url)
        if not row:
            raise SystemExit(f"missing metrics row for {url}")
        rows.append({"url": url, "views": _int(row.get("views")), "likes": _int(row.get("likes"))})
    return rows


def duration_stats(metrics: dict[str, dict], urls: list[str], target: float) -> dict:
    durs = []
    for url in urls:
        value = _float(metrics[url].get("duration_s"))
        if value is None:
            raise SystemExit(f"missing duration for {url}")
        durs.append(value)
    return {"target": target, "min": min(durs), "max": max(durs)}


def main() -> None:
    metrics = load_metrics()
    payload = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_page": SOURCE_PAGE,
        "sample": {"videos": 569, "visual_tagged": 110},
        "findings": [
            {
                "id": "K01",
                "text": "gerak di detik 0 itu harga mati: 100% (40/40) sampel visual YT Top punya gerak di 0,2s, dibanding cuma 40% (8/20) di YT Under. di JP+KR Under (n=10), 0/10 bergerak — semuanya slideshow AI / template Canva statis yang mati di 1–87 views.",
                "evidence": [
                    {"metric": "gerak di 0,2s YT Top visual sample", "value": "100% (40/40)", "n": 40},
                    {"metric": "gerak di 0,2s YT Under visual sample", "value": "40% (8/20)", "n": 20},
                    {"metric": "gerak di 0,2s JP+KR Under visual sample", "value": "0% (0/10)", "n": 10},
                ],
            },
            {
                "id": "K02",
                "text": "pacing 2025–2026 makin rapat di pasar JP & KR: dibanding video evergreen <=2024 (n=30), YT JP+KR Top 2025–26 (n=70) memangkas cut pertama dari 3,40s jadi 2,17s, menaikkan shot dari 5 jadi 7, dan % cut <=3s melonjak 33,3% -> 47,1%.",
                "evidence": [
                    {"metric": "cut pertama YT JP+KR Top lama (<=2024)", "value": "3,40s", "n": 30},
                    {"metric": "cut pertama YT JP+KR Top baru (2025–26)", "value": "2,17s", "n": 70},
                    {"metric": "median shot YT JP+KR Top lama vs baru", "value": "5 -> 7", "n": 70},
                    {"metric": "cut <=3s YT JP+KR Top lama vs baru", "value": "33,3% -> 47,1%", "n": 70},
                ],
            },
            {
                "id": "K03",
                "text": "visual + musik/SFX menang lintas bahasa, narasi panjang justru numpuk di Under: di YT 4 negara, audio musik/SFX tanpa narasi jauh lebih tinggi di Top (36,0% vs 21,7% Under), sementara Under didominasi suara narasi (73,3% vs 57,0% Top; ID Under tembus 93,3%). di IG Reels (n=96), 65,6% pakai musik/SFX tanpa suara dan 64% (16/25) Top 25 nol teks.",
                "evidence": [
                    {"metric": "musik/SFX tanpa narasi YT 4 negara Top", "value": "36,0%", "n": 200},
                    {"metric": "musik/SFX tanpa narasi YT 4 negara Under", "value": "21,7%", "n": 120},
                    {"metric": "narasi suara YT 4 negara Top vs Under", "value": "57,0% vs 73,3%", "n": 200},
                    {"metric": "narasi suara ID Under", "value": "93,3%", "n": 30},
                    {"metric": "musik/SFX tanpa suara IG Reels", "value": "65,6%", "n": 96},
                    {"metric": "IG Top 25 nol teks", "value": "64% (16/25)", "n": 25},
                ],
            },
            {
                "id": "K04",
                "text": "durasi optimal beda pasar: JP & KR lebih sabar untuk cerita/skit (median Top 36,2s & 31,1s), sedangkan ID & US jauh lebih padat (17,5s & 18,1s), dan IG swipe file paling ringkas (15,0s).",
                "evidence": [
                    {"metric": "median durasi YT JP Top", "value": "36,2s", "n": 50},
                    {"metric": "median durasi YT KR Top", "value": "31,1s", "n": 50},
                    {"metric": "median durasi YT ID Top", "value": "17,5s", "n": 50},
                    {"metric": "median durasi YT US Top", "value": "18,1s", "n": 50},
                    {"metric": "median durasi IG Reels swipe file", "value": "15,0s", "n": 96},
                ],
            },
            {
                "id": "K05",
                "text": "teks di 3 detik pertama bukan soal banyak-banyakan: OCR menunjukkan YT Under justru lebih sering penuh teks di 3s pertama (37,5% vs 28,5% Top). di Top JP/KR, teks yang menang cuma 1 baris banner atas / emoji progress bar, bukan wall-of-text.",
                "evidence": [
                    {"metric": "OCR teks di 3s pertama YT 4 negara Top", "value": "28,5%", "n": 200},
                    {"metric": "OCR teks di 3s pertama YT 4 negara Under", "value": "37,5%", "n": 120},
                ],
            },
        ],
        "formulas": [],
        "anti_patterns": [
            "slideshow AI / template Canva statis tanpa gerak di detik 0: 10 dari 10 sampel JP+KR Under (1–87 views) jatuh di pola ini ('3 hal yang harus dicek', '5 tren 2026', clipart statis).",
            "storytime Reddit kepanjangan di atas background slime/masak: di US Under, 3 dari 5 video terbawah berdurasi 107–176 detik (3,4k–5,0k views) — format yang sudah jenuh total di akhir 2026.",
            "narasi suara nonstop tanpa cut cepat: ID Under 93,3% suara narasi dengan durasi median 36,6s (2x lebih panjang dari ID Top 17,5s).",
            "wall-of-text penuh layar di 3 detik pertama: OCR 3s pertama lebih tinggi di Under (37,5% vs 28,5% Top) — penonton skip duluan sebelum baca paragraf.",
            "opening tanpa payoff jelas: chat LINE ngetik pelan baru muncul animasi di detik 19,6s (JP Under) atau shot bahan masakan diam 3 detik penuh (ID Under).",
        ],
        "limits": [
            "TikTok (n=71) tidak dipakai untuk perbandingan Top vs Under: negara hanya ditebak dari bahasa hashtag, dan kelompok berlabel 'under' di manifest masih jutaan views (median 3,8M views vs Top 144,8M). semua perbandingan Top vs Under yang valid memakai YouTube Shorts (n=320).",
            "Douyin CN (n=48): tidak ada file video karena login wall (HTTP 403), jadi hanya dipakai untuk sinyal topik dari judul hot list.",
            "Instagram Reels (n=96): metadata tidak menyediakan angka views, hanya likes (median 79.036 likes), dan seluruhnya adalah sampel viral swipe file tanpa kelompok kontrol under.",
            "X lomba #AIWINTERMAGIC (n=62): konteks khusus kompetisi dengan juri, bukan feed algoritma biasa. ekstraksi Layer 1 memakai scene detect seragam (fps=5, threshold 0,30, debounce 0,25s) sehingga jumlah shot sedikit lebih konservatif dibanding full-fps di contest-bedah sebelumnya.",
            "metodologi $0: seluruh 569/569 video lolos ekstraksi lokal (ffprobe, ffmpeg scene detect & volumedetect, Tesseract OCR eng/jpn/kor/ind dengan filter confidence >=75, faster-whisper small int8 pada 6 detik awal).",
        ],
    }

    f01 = [
        "https://www.tiktok.com/@momokyaraben/video/7103425804599577858",
        "https://www.youtube.com/shorts/os85IVy_DxY",
        "https://www.tiktok.com/@s4r4h43/video/7335572867855306016",
    ]
    f02 = [
        "https://www.youtube.com/shorts/V7Q7AvkbIn4",
        "https://www.youtube.com/shorts/XlX89z6J-40",
        "https://www.youtube.com/shorts/odPXcj2id8k",
    ]
    f03 = [
        "https://www.youtube.com/shorts/YEgjhzfM0lc",
        "https://www.youtube.com/shorts/499IrkYJCmQ",
        "https://www.youtube.com/shorts/Ynkzqmy7-zU",
    ]
    f04 = [
        "https://www.youtube.com/shorts/yl-etp8DJEk",
        "https://www.youtube.com/shorts/_RBp5DAZBrc",
        "https://www.instagram.com/p/DeiCQDyvArH/",
    ]
    f05 = [
        "https://www.youtube.com/shorts/V9fNA72-mBA",
        "https://www.youtube.com/shorts/GYZJsM7sOKU",
        "https://www.youtube.com/shorts/E4sxmoEYhqg",
    ]
    f06 = ["https://www.youtube.com/shorts/V0ALvVPHz-8"]
    f07 = ["https://www.youtube.com/shorts/3bYx9XKbmQk"]
    f08 = [
        "https://www.youtube.com/shorts/nGQyPzkEy2s",
        "https://www.youtube.com/shorts/RsrfXjTe7xY",
        "https://www.instagram.com/p/DfaM11YhglN/",
    ]
    f09 = ["https://www.instagram.com/p/DhA02SMy9LE/"]
    f10 = [
        "https://www.instagram.com/p/DdtGtx_yzf3/",
        "https://www.instagram.com/p/De1Z1KbgtBI/",
    ]
    f11 = [
        "https://www.instagram.com/p/DbJrtBnywf2/",
        "https://www.instagram.com/p/DfW_rZRBEU4/",
        "https://www.instagram.com/p/Dc08QwakhvY/",
    ]
    f12 = [
        "https://www.instagram.com/p/DfexUaIINYV/",
        "https://www.instagram.com/p/DfTVLSrpZB8/",
        "https://www.instagram.com/p/Dgr-aE1RAf7/",
    ]

    payload["formulas"] = [
        {
            "id": "F01",
            "name": "Result-First Reverse Craft",
            "type": "evergreen_upgrade",
            "markets": ["JP"],
            "platforms": ["tiktok", "youtube"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f01, 30.3),
            "first_cut_s": 1.0,
            "shots": 8,
            "motion_by_0_2s": True,
            "hook_0_3s": "detik 0,2s langsung tunjukin hasil akhir yang paling bikin melongo (atau bahan ekstrem langsung ke kamera), lalu di 1,0s cut keras ke kondisi kosong / nol.",
            "structure": [
                "0–1s hasil akhir",
                "1–25s proses rakit cepat tiap 1,5–2s/shot",
                "25–30s reveal final + reaksi/makan.",
            ],
            "audio": "music_sfx",
            "narration": False,
            "on_screen_text": "teks maksimal 1 banner pendek di atas/kotak merah, gak perlu paragraf.",
            "evidence": [
                {"metric": "views Minion Bento Timelapse JP 2022", "value": "48,4M", "n": 1},
                {"metric": "durasi / shot / cut pertama bento", "value": "30,3s / 8 shot / 1,0s", "n": 1},
                {"metric": "views resep ekstrem JP 2022", "value": "70,7M", "n": 1},
                {"metric": "durasi / shot / cut pertama resep ekstrem", "value": "58s / 29 shot / 1,69s", "n": 1},
            ],
            "examples": examples(metrics, f01),
            "ai_production": "upgrade ke AI hyper-craft: mulai dari render hasil akhir (diorama miniatur, makanan fantasi, atau produk mustahil), cut ke bahan mentah, lalu 6–8 clip image-to-video proses perakitan dengan foley ASMR.",
        },
        {
            "id": "F02",
            "name": "Animal Expectation-vs-Reality & Micro-Loop",
            "type": "evergreen_upgrade",
            "markets": ["JP", "ID", "US"],
            "platforms": ["youtube"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f02, 16.24),
            "first_cut_s": 1.58,
            "shots": 2,
            "motion_by_0_2s": True,
            "hook_0_3s": "0–1,5s kasih ekspektasi klasik yang semua orang kenal (kucing kaget lihat 1 timun), lalu cut keras di 1,6s ke realita kebalikannya (kucing santai rebahan dikelilingi 10 timun).",
            "structure": [
                "versi kontras: 1,5s setup -> 14s payoff diam tanpa banyak cut.",
                "versi micro-loop: 4–6s satu aksi lucu/suara yang ujungnya nyambung mulus ke detik 0 biar auto-replay.",
            ],
            "audio": "music_sfx",
            "narration": False,
            "on_screen_text": "nol teks di layar (17/40 YT Top & 16/25 IG Top 25 tanpa teks).",
            "evidence": [
                {"metric": "views kucing & 10 timun JP 2023", "value": "34,5M", "n": 1},
                {"metric": "durasi / shot / cut pertama kucing-timun", "value": "16,2s / 2 shot / 1,58s", "n": 1},
                {"metric": "views suara kucing loop ID 2022", "value": "274,5M", "n": 1},
                {"metric": "views kitten meow loop US 2025", "value": "306,1M", "n": 1},
                {"metric": "YT Top visual sample tanpa teks", "value": "17/40", "n": 40},
            ],
            "examples": examples(metrics, f02),
            "ai_production": "upgrade pakai AI video: bikin 2 shot kontras ekstrem (ekspresi panik vs deadpan) dengan karakter kucing/hewan konsisten. jaga durasi 8–14s biar completion rate >100%.",
        },
        {
            "id": "F03",
            "name": "Emoji Progress-Bar Macro ASMR",
            "type": "evergreen_upgrade",
            "markets": ["KR"],
            "platforms": ["youtube"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f03, 31.92),
            "first_cut_s": None,
            "shots": 1,
            "motion_by_0_2s": True,
            "hook_0_3s": "frame 0,2s langsung extreme macro objek warna kontras tinggi (jelly/cokelat mengilap) + barisan 6–8 emoji di bawah/atas layar sebagai progress bar.",
            "structure": [
                "tiap 3–5 detik selesaikan 1 item sesuai urutan emoji",
                "penonton otomatis nunggu item terakhir (biasanya paling aneh/ekstrem).",
            ],
            "audio": "music_sfx",
            "narration": False,
            "on_screen_text": "teks hanya deretan emoji.",
            "evidence": [
                {"metric": "bagian YT KR Top yang pakai format ini", "value": "3/10", "n": 10},
                {"metric": "views emoji food challenge jelly KR 2023", "value": "107,3M", "n": 1},
                {"metric": "views sea food jelly ASMR KR 2023", "value": "19,1M", "n": 1},
                {"metric": "views chocolate ASMR KR 2024", "value": "17,5M", "n": 1},
            ],
            "examples": examples(metrics, f03),
            "ai_production": "upgrade ke 2026: jangan cuma makanan biasa — pakai checklist emoji untuk objek surreal AI (misal 6 planet mini dimakan/dipotong, atau 6 bahan aneh dihancurkan press hidrolik AI).",
        },
        {
            "id": "F04",
            "name": "'99% Gak Tau' Hands-Only Visual Hack",
            "type": "evergreen_upgrade",
            "markets": ["KR", "JP"],
            "platforms": ["youtube", "instagram"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f04, 16.8),
            "first_cut_s": 2.2,
            "shots": 6,
            "motion_by_0_2s": True,
            "hook_0_3s": "0,2s tangan langsung mempraktikkan aksi aneh/pintar (buka kemasan, taruh panci di meja marmer kosong, atau ubah foto hijau jadi bersih) + 1 baris banner atas kontras tinggi.",
            "structure": [
                "0–3s masalah & aksi langsung",
                "3–12s demo 2–3 langkah tanpa basa-basi",
                "12–18s hasil akhir yang memuaskan.",
            ],
            "audio": "mixed",
            "narration": True,
            "on_screen_text": "di KR/JP pakai bar hitam atas dengan 1 kata warna kuning + subtitle pendek di bawah. hindari slideshow Canva statis (KR Under 0/5 gerak = mati di 1–87 views).",
            "evidence": [
                {"metric": "views life hack buka kemasan KR 2024", "value": "15,0M", "n": 1},
                {"metric": "views kompor induksi tersembunyi KR 2025", "value": "16,4M", "n": 1},
                {"metric": "shot / cut pertama kompor induksi", "value": "6 shot / 2,2s", "n": 1},
                {"metric": "likes IG Hypic color-fix 2026", "value": "1,32M", "n": 1},
            ],
            "examples": examples(metrics, f04),
            "ai_production": "cocok buat konten tech/AI dev Fahmi: demo 15 detik 'trik AI/UI yang 99% orang lewatkan' dengan screen recording cepat + before-after instan di detik ke-1, bukan talking head panjang.",
        },
        {
            "id": "F05",
            "name": "3D AI Animal Slapstick (9–13 Detik)",
            "type": "current",
            "markets": ["ID", "US", "GLOBAL"],
            "platforms": ["youtube"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f05, 12.86),
            "first_cut_s": 1.8,
            "shots": 6,
            "motion_by_0_2s": True,
            "hook_0_3s": "detik 0,2s langsung konflik fisik konyol karakter 3D AI berkarakter kuat (kucing oyen gendut dorong buaya di stroller / bawa tongkat depan ayam).",
            "structure": [
                "4–6 shot super rapat (~2s/shot)",
                "0–2s masalah",
                "2–5s eskalasi",
                "5–9s plot twist komedi (misal naik motor / panggang ayam)",
                "cut habis pas punchline.",
            ],
            "audio": "music_sfx",
            "narration": False,
            "on_screen_text": "0 teks layar",
            "evidence": [
                {"metric": "bagian 5 video terbesar YT ID 2025 yang format ini", "value": "3/5", "n": 5},
                {"metric": "views AI cat & crocodile stroller", "value": "296,5M", "n": 1},
                {"metric": "durasi / shot / cut stroller", "value": "12,9s / 6 shot / 1,8s", "n": 1},
                {"metric": "views AI cat & duck plot twist", "value": "256,1M", "n": 1},
                {"metric": "views AI cat vs rooster", "value": "219,8M", "n": 1},
            ],
            "examples": examples(metrics, f05),
            "ai_production": "langsung masuk jalur utama Fahmi: kunci karakter 3D konsisten (reference sheet), bikin storyboard 4–5 shot x 2 detik, render AI video, isi SFX slapstick kencang (-15 dB).",
        },
        {
            "id": "F06",
            "name": "AI Miniature Metaphor Explainer",
            "type": "current",
            "markets": ["ID", "JP", "KR", "CN"],
            "platforms": ["youtube"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f06, 30.02),
            "first_cut_s": None,
            "shots": 1,
            "motion_by_0_2s": True,
            "hook_0_3s": "0,2s langsung tampilkan dunia mikro/metafora 3D yang aneh tapi langsung paham: buldoser mini membersihkan plak kuning di dalam pembuluh darah bermata kartun.",
            "structure": [
                "1 scene kontinu / 5 beat visual berurutan dalam 30 detik",
                "tiap 5 detik masuk 1 'pekerja mini' baru (oatmeal = buldoser, almond = tukang sapu, olive oil = siram bersih).",
            ],
            "audio": "music_sfx",
            "narration": False,
            "on_screen_text": "teks super minimalis (1 label bahan di bawah + judul kecil di atas)",
            "evidence": [
                {"metric": "views 5 Foods for Your Arteries ID Top Okt 2026", "value": "131,2M", "n": 1},
                {"metric": "durasi", "value": "30,0s", "n": 1},
            ],
            "examples": examples(metrics, f06),
            "ai_production": "emas murni untuk AI video berkelas (selaras selera JP/KR/CN): terapkan ke topik kesehatan, cara kerja teknologi/server, keuangan, atau sejarah — ubah konsep abstrak jadi kru miniatur 3D.",
        },
        {
            "id": "F07",
            "name": "AI Impossible-Material ASMR",
            "type": "current",
            "markets": ["US", "JP", "KR", "GLOBAL"],
            "platforms": ["youtube"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f07, 28.3),
            "first_cut_s": 5.2,
            "shots": 5,
            "motion_by_0_2s": True,
            "hook_0_3s": "0,2s manusia langsung melompat ke kasur yang ternyata terbuat dari pasir lembut dan meledak jadi debu — otak penonton langsung berhenti scroll karena fisika tak masuk akal.",
            "structure": [
                "5 material berbeda x ~5 detik per shot (kasur pasir -> kasur mie -> kasur keju leleh -> dst).",
                "ritme tetap, tanpa intro atau outro.",
            ],
            "audio": "music_sfx",
            "narration": False,
            "on_screen_text": "0 teks, 0 suara orang.",
            "evidence": [
                {"metric": "views AI ASMR vs Traditional ASMR US Top Sep 2025", "value": "176,7M", "n": 1},
                {"metric": "durasi / shot", "value": "28,3s / 5 shot", "n": 1},
            ],
            "examples": examples(metrics, f07),
            "ai_production": "eksekusi sangat efisien: 1 prompt template konsisten (aksi sama, lokasi sama, ganti material di tiap shot) + layer foley SFX berlapis. cocok buat pasar global & JP/KR aesthetic.",
        },
        {
            "id": "F08",
            "name": "2D Short Anime / Manga Twist + Banner Atas",
            "type": "current",
            "markets": ["JP"],
            "platforms": ["youtube", "instagram"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f08, 15.56),
            "first_cut_s": 1.53,
            "shots": 6,
            "motion_by_0_2s": True,
            "hook_0_3s": "bar merah/hitam permanen di atas berisi premis konflik 5 kata ('cewek penghancur rival di kencan') + animasi 2D sederhana sudah bergerak di 0,2s.",
            "structure": [
                "0–10s bangun situasi normal/relatable",
                "10–15s ekspresi wajah manga ekstrem / plot twist absurd sebagai punchline.",
            ],
            "audio": "music_sfx",
            "narration": False,
            "on_screen_text": "bar merah/hitam permanen di atas + teks efek suara besar saat punchline.",
            "evidence": [
                {"metric": "views short anime skit JP 2026", "value": "47,9M", "n": 1},
                {"metric": "views manga rollercoaster JP 2025", "value": "24,8M", "n": 1},
                {"metric": "durasi / shot / cut manga rollercoaster", "value": "13,9s / 6 shot / 1,53s", "n": 1},
                {"metric": "likes IG hamster 2D loop 2026", "value": "339k", "n": 1},
                {"metric": "cut pertama / median shot YT JP Top baru", "value": "2,17s / 7 shot", "n": 70},
            ],
            "examples": examples(metrics, f08),
            "ai_production": "gambar 4–6 keyframe gaya manga/anime konsisten (flat color atau cel-shaded), animasikan lip-sync & kamera shake/zoom tajam, tambah banner judul atas 1 baris.",
        },
        {
            "id": "F09",
            "name": "AI Parody News Desk / Fake Commercial",
            "type": "out_of_box",
            "markets": ["GLOBAL"],
            "platforms": ["instagram"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f09, 33.18),
            "first_cut_s": None,
            "shots": 1,
            "motion_by_0_2s": True,
            "hook_0_3s": "0,2s langsung tampilan layar TV berita lengkap dengan lower-third 'BARKING NEWS' + anchor hewan berjas bicara serius (kontras serius vs absurd).",
            "structure": [
                "0–15s laporan berita fiktif yang masuk akal secara nada",
                "15–28s sisipkan pesan/produk/twist secara deadpan",
                "28–33s CTA ala breaking news.",
            ],
            "audio": "mixed",
            "narration": True,
            "on_screen_text": "teks bergaya ticker TV.",
            "evidence": [
                {"metric": "likes IG BARKING NEWS Des 2026", "value": "945k", "n": 1},
                {"metric": "durasi", "value": "33,2s", "n": 1},
            ],
            "examples": examples(metrics, f09),
            "ai_production": "campuran pola lama (siaran berita TV 90an) + AI talking animal lip-sync 2026. berlian buat konten brand/freelance atau cerita satir lokal tanpa tampil wajah.",
        },
        {
            "id": "F10",
            "name": "AI Pet x Nostalgia Anime Transformation",
            "type": "out_of_box",
            "markets": ["JP", "KR", "CN"],
            "platforms": ["instagram", "douyin"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f10, 29.05),
            "first_cut_s": None,
            "shots": 6,
            "motion_by_0_2s": True,
            "hook_0_3s": "0,2s hewan peliharaan/objek sehari-hari mendadak melayang di latar galaksi berkilau seperti opening anime 90an.",
            "structure": [
                "6 shot transformasi bertahap (siluet -> simbol dada menyala -> pita/sepatu -> close-up wajah serius dengan tiara) dalam 20–30 detik",
            ],
            "audio": "music_sfx",
            "narration": False,
            "on_screen_text": "0 dialog, 0 teks",
            "evidence": [
                {"metric": "likes IG kucing transformasi Sailor Moon Sep 2026", "value": "238k", "n": 1},
                {"metric": "durasi / shot", "value": "29,1s / 6 shot", "n": 1},
                {"metric": "Douyin CN hot value fan-made CG/AI selevel film (#4)", "value": "10,9M", "n": 48},
            ],
            "examples": examples(metrics, f10),
            "ai_production": "gabungkan pola lama (transformasi magical girl / mecha / tokusatsu 90an) + AI image-to-video 2026. juga sangat kuat untuk lomba AI video seperti #AIWINTERMAGIC berikutnya.",
        },
        {
            "id": "F11",
            "name": "Weirdcore 3D Micro-Loop & Fourth-Wall Trap",
            "type": "out_of_box",
            "markets": ["GLOBAL"],
            "platforms": ["instagram"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f11, 13.03),
            "first_cut_s": None,
            "shots": 3,
            "motion_by_0_2s": True,
            "hook_0_3s": "0,2s langsung lempar visual surreal yang bikin penonton mikir 'gue lagi nonton apaan sih?' ATAU langsung menyapa penonton menembus layar ('jangan gerak, lagi aku gambar').",
            "structure": [
                "1–3 shot pendek (6–15s) dengan akhir yang sengaja menggantung atau nyambung mulus ke awal",
            ],
            "audio": "music_sfx",
            "narration": False,
            "on_screen_text": "0 teks (atau 1 kalimat singkat di atas untuk versi fourth-wall).",
            "evidence": [
                {"metric": "likes The Power of Corndogcat IG 2026", "value": "1,17M", "n": 1},
                {"metric": "likes angsa sepatu kulit raksasa IG 2026", "value": "1,05M", "n": 1},
                {"metric": "likes merpati Don't Move IG 2026", "value": "372k", "n": 1},
                {"metric": "IG Top 25 cocok AI video", "value": "84%", "n": 25},
            ],
            "examples": examples(metrics, f11),
            "ai_production": "paling gampang dibedakan dari AI slop biasa: jangan bikin render AI 'cantik standar' — sengaja campur estetika PS2/Frutiger Aero/kolase absurd dengan fisika aneh yang ikonik.",
        },
        {
            "id": "F12",
            "name": "Cinematic A-vs-B / VFX Transition & Bait-and-Switch",
            "type": "out_of_box",
            "markets": ["GLOBAL", "CN"],
            "platforms": ["instagram", "douyin"],
            "aspect": "9:16",
            "duration_s": duration_stats(metrics, f12, 16.28),
            "first_cut_s": 2.0,
            "shots": 1,
            "motion_by_0_2s": True,
            "hook_0_3s": "0–2s tampilkan benda/shot biasa (gunung dari HP, kuas glitter, palu di atas petasan) -> di detik 2,0–3,0s ledakkan transisi VFX/match-cut ke dunia yang sama sekali tak terduga.",
            "structure": [
                "versi A-vs-B: 3s shot biasa -> beat drop -> 12s shot sinematik gila.",
                "versi bait-and-switch: 3s setup tegang -> hard cut di puncak aksi ke payoff imut/lucu.",
            ],
            "audio": "music_sfx",
            "narration": False,
            "on_screen_text": "teks maksimal 2 kata ('iPhone vs Drone').",
            "evidence": [
                {"metric": "likes iPhone vs Drone IG 2026", "value": "4,25M", "n": 1},
                {"metric": "likes glitter puff -> kucing IG 2026", "value": "1,63M", "n": 1},
                {"metric": "likes palu pukul petasan -> kucing IG 2026", "value": "521k", "n": 1},
                {"metric": "Douyin CN hot value efek hitam-putih bertopeng (#24)", "value": "7,7M", "n": 48},
            ],
            "examples": examples(metrics, f12),
            "ai_production": "pakai AI video sebagai mesin transisi: ambil footage kamera HP asli 2 detik (biar terasa nyata), lalu di detik ke-2,5 morph/transisi AI ke dunia sinematik/anime/hitam-putih bertopeng ala Douyin CN.",
        },
    ]

    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT} formulas={len(payload['formulas'])} findings={len(payload['findings'])}")


if __name__ == "__main__":
    main()
