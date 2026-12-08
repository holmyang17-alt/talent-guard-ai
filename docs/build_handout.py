"""Render the speech script to a printable A4 handout (for holding at the poster)."""

from pathlib import Path

import markdown
from weasyprint import HTML

ROOT = Path(__file__).resolve().parent
MD = ROOT / "speech_10min.md"

CSS = """
@page { size: A4; margin: 16mm 15mm 14mm 15mm;
        @bottom-center { content: counter(page) " / " counter(pages);
                         font-size: 8pt; color: #888; } }
body { font-family: "Inter", sans-serif; font-size: 10.2pt; line-height: 1.45;
       color: #16202b; }
h1 { font-size: 17pt; margin: 0 0 2mm 0; letter-spacing: -0.01em; }
h2 { font-size: 11.6pt; margin: 5mm 0 1.6mm 0; color: #c0392b;
     border-bottom: 0.6pt solid #e2c8c2; padding-bottom: 1mm; page-break-after: avoid; }
h3 { font-size: 10.4pt; margin: 3mm 0 1mm 0; }
p { margin: 0 0 2mm 0; }
blockquote { margin: 0 0 2mm 0; padding: 1.6mm 3mm; background: #f4f6f9;
             border-left: 2pt solid #9fb0c2; color: #4a5b6d; font-size: 9pt;
             font-style: italic; page-break-inside: avoid; }
blockquote p { margin: 0; }
ul, ol { margin: 0 0 2mm 0; padding-left: 5mm; }
li { margin-bottom: 1mm; }
code { font-family: "JetBrains Mono", monospace; font-size: 9pt;
       background: #eef2f7; padding: 0 1mm; border-radius: 1mm; }
strong { font-weight: 600; }
hr { border: none; border-top: 0.5pt solid #d5dde6; margin: 4mm 0; }
em { color: #2b3a4a; }
"""

html = markdown.markdown(MD.read_text(), extensions=["extra", "sane_lists"])
out = ROOT / "TalentGuard_speech_10min.pdf"
HTML(string=f"<style>{CSS}</style>{html}").write_pdf(out)
print("wrote", out)
