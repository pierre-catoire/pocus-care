# POCUS-CARE – Moodle export

This branch holds the POCUS-CARE textbook converted for Moodle (learning.mehad.fr).
It is generated from the Quarto sources on `main` and is not meant to be merged.

- `zips/<part>.zip` – one ZIP per textbook part, for Moodle Book › Import chapter
  ("Each HTML file represents one chapter"). Clips are converted from GIF to looping MP4,
  images to WebP (max 1000 px wide), references formatted in Vancouver style.
- `zips/manifest.json` – parts, chapter titles and learning objectives.
- `tools/convert.py` – the conversion script (needs pandoc, ffmpeg, Python with pyyaml, bs4, Pillow).
- `tools/build_payload.py` – builds the course welcome text and section summaries.

Regenerate after editing the textbook:

    python3 tools/convert.py <path-to>/textbook out
    python3 tools/build_payload.py out

Source commit on main: 83bef95285d1069db8c2d458fa05219d8945eeaa
