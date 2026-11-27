#!/usr/bin/env python3
"""Build the welcome text and section summaries for the Moodle course from manifest.json."""
import hashlib, json, re, sys
from pathlib import Path

out = Path(sys.argv[1])
m = json.loads((out / "manifest.json").read_text())
w = (out / "welcome" / "welcome.html").read_text()
w = re.sub(r'<h2 id="jump-in-content">.*?(?=<h2 id="learning-outcomes">)', "", w, flags=re.S)
w = w.replace('<h2 class="unnumbered" id="presentation">Presentation</h2>\n', "")
w = re.sub(r"<img[^>]*>", "", w).replace("<p></p>\n", "")
intro = (
    '<div class="mh-callout mh-callout-tip"><p class="mh-callout-title">How this course works</p><ul>'
    "<li><strong>Open track:</strong> read every chapter and watch every clip without an account.</li>"
    "<li><strong>Certified track:</strong> create a free account to take the pre-test and post-test and earn your certificate (assessments coming soon).</li>"
    "<li>Each part opens with its learning objectives, followed by a book of chapters. Clips play in a loop; use the controls to pause.</li>"
    "</ul></div>\n"
    '<p class="mh-note">Author: Pierre Catoire, MD, MSc (Mehad). Source textbook: '
    '<a href="https://www.open-med.org/learning/pocus-care/textbook/" target="_blank" rel="noopener">POCUS-CARE Textbook</a>.</p>\n'
)
payload = {"welcome": intro + w,
           "sections": [{"name": p["part"], "summary": re.sub(r' id="[^"]*"', "", p["objectives_html"])} for p in m["parts"]]}
s = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
(out / "payload.json").write_text(s)
print(len(s), hashlib.sha1(s.encode()).hexdigest()[:10])
