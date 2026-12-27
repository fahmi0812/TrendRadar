# Produce 9:16 shorts

`python -m trendradar produce` turns the latest opportunity plus a Bedah formula into a 15–20s vertical MP4. No camera footage is required.

## Command

```bash
pip install -r requirements.txt
pip install -r requirements-produce.txt   # optional edge-tts voices
sudo apt-get install -y ffmpeg

python -m trendradar produce
python -m trendradar produce --country ID --formula F04 --lang id
python -m trendradar produce --topic "kopi susu" --lang id --dry-run
python -m trendradar produce --formula auto --lang en --broll-dir ./assets/broll --output-dir ./out/demo
```

| Flag | Default | Purpose |
| --- | --- | --- |
| `--country` | `ID` | Opportunity market. Falls back to `WW` when that country has no rows. |
| `--topic` | top opportunity | Override the selected topic. |
| `--formula` | `F04` | Formula id from `public/data/formulas.json`. Use `auto` for best-fit. |
| `--lang` | `id` | `id` or `en` narration and captions. |
| `--broll-dir` | `assets/broll/` | Local raw video bank. |
| `--output-dir` | `data/produce/<stamp>-<topic>/` | Run folder. |
| `--dry-run` | off | Write `script.json` and `manifest.json` only. |

Each full run writes `video.mp4`, `script.json`, `manifest.json`, `captions.ass`, and `captions.srt`.

## What gets encoded

The assembler follows the repo's own Bedah findings:

- 1080x1920, 30 fps, H.264 + AAC, `yuv420p`, `+faststart`
- Push-in / zoom starting inside the first 3 seconds (`K04`)
- Cuts about every 1.5–2.5 seconds
- Short captions in the 9:16 safe zone, with no wall of text in the hook
- Sparse synthesized `bell_chime` on the hook or reveal (`K02`)

Default formula `F04` is the 16.8s hands-only visual hack. `--formula auto` scores 9:16 formulas whose target duration sits near 15–20s and whose markets match the country.

## Voice, B-roll, and fallbacks

Narration uses free `edge-tts` when it is installed and online (`id-ID-ArdiNeural`, `en-US-AndrewNeural`). If TTS is missing or offline, produce writes a silent timed track and still renders.

B-roll priority per scene:

1. Pexels Video API when `PEXELS_API_KEY` is set (`orientation=portrait`)
2. Pixabay Video API when `PIXABAY_API_KEY` is set
3. Local clips in `--broll-dir` or `assets/broll/`, matching folder or file tags when possible
4. Procedural FFmpeg gradient clips so a zero-key machine still outputs a valid MP4

Downloaded stock clips are cached under `.cache/broll/`.

Drop your own vertical or landscape MP4/MOV files into `assets/broll/`. Subfolders named after tags (`hands/`, `food/`, `city/`) help the matcher. Clips are not repeated back-to-back when the bank has more than one file.

## Optional environment variables

| Name | Purpose |
| --- | --- |
| `PEXELS_API_KEY` | Portrait stock video search. |
| `PIXABAY_API_KEY` | Second stock video source. |
| `OPENAI_API_KEY` | LLM shotlist. Without it, a deterministic template writes the script. |
| `OPENAI_BASE_URL` | Optional OpenAI-compatible base URL. Default `https://api.openai.com/v1`. |
| `OPENAI_MODEL` | Optional chat model. Default `gpt-4o-mini`. |

The hosted dashboard does not need these keys or `requirements-produce.txt`.
