"""Render the MacBook demo manual to A4 PDF (CJK-safe)."""

from pathlib import Path

import markdown
from weasyprint import HTML

ROOT = Path(__file__).resolve().parent
MD = ROOT / "演示说明书_MacBook.md"

CSS = """
@page {
  size: A4;
  margin: 17mm 16mm 15mm 16mm;
  @bottom-center { content: counter(page) " / " counter(pages);
                   font-family: "Inter", "Noto Sans CJK SC"; font-size: 8pt; color: #98a4b0; }
  @bottom-right { content: "Talent Guard AI · MacBook demo";
                  font-family: "Inter", "Noto Sans CJK SC"; font-size: 7.5pt; color: #c0c8d0; }
}
body { font-family: "Inter", "Noto Sans CJK SC", sans-serif; font-size: 10pt;
       line-height: 1.55; color: #16202b; }
h1 { font-size: 19pt; margin: 0 0 1mm 0; letter-spacing: -0.01em; }
h1 + blockquote { margin-top: 2mm; }
h2 { font-size: 12.4pt; margin: 6mm 0 2mm 0; color: #1b4f72;
     border-bottom: 0.7pt solid #cfdae5; padding-bottom: 1.2mm;
     page-break-after: avoid; }
h3 { font-size: 10.6pt; margin: 4mm 0 1.5mm 0; color: #16202b;
     page-break-after: avoid; }
p { margin: 0 0 2mm 0; }
blockquote { margin: 0 0 3mm 0; padding: 2mm 3mm; background: #f4f7fa;
             border-left: 2.2pt solid #1b4f72; color: #46586a; font-size: 9pt; }
blockquote p { margin: 0; }
ul, ol { margin: 0 0 2mm 0; padding-left: 5.5mm; }
li { margin-bottom: 1mm; }
code { font-family: "JetBrains Mono", "Noto Sans Mono CJK SC", monospace;
       font-size: 8.6pt; background: #eef2f7; padding: 0.3mm 1.2mm;
       border-radius: 1mm; color: #123; }
pre { background: #f6f8fb; border: 0.5pt solid #dde5ee; border-radius: 1.5mm;
      padding: 2.5mm 3mm; margin: 0 0 3mm 0; overflow-x: hidden;
      page-break-inside: avoid; break-before: avoid; }
pre code { background: none; padding: 0; font-size: 8.4pt; line-height: 1.45; }
table { width: 100%; border-collapse: collapse; margin: 0 0 3.5mm 0;
        font-size: 8.9pt; page-break-inside: avoid; }
th { background: #eef3f8; text-align: left; font-weight: 600; color: #1b3a52;
     padding: 1.6mm 2mm; border-bottom: 0.7pt solid #b9c8d6; }
td { padding: 1.5mm 2mm; border-bottom: 0.4pt solid #e3e9f0;
     vertical-align: top; }
tr:last-child td { border-bottom: none; }
strong { font-weight: 600; }
em { color: #2b3a4a; }
li.chk { list-style: none; margin-left: -4mm; }
hr { border: none; border-top: 0.5pt solid #dde4ec; margin: 5mm 0; }
"""


def main() -> None:
    text = MD.read_text()
    # GitHub task lists -> ballot boxes (markdown 'extra' leaves them literal)
    text = text.replace("- [ ] ", "- ☐ ")

    html = markdown.markdown(text, extensions=["extra", "sane_lists", "nl2br"])
    html = html.replace("<li>☐", '<li class="chk">☐')
    # The UI shows coloured circles; the PDF has no emoji font, so map them to
    # coloured bullets that survive WeasyPrint.
    for glyph, colour in (("🟢", "#2e7d32"), ("🔴", "#c0392b"), ("🟠", "#d68910")):
        html = html.replace(glyph, f'<span style="color:{colour}">&#9679;</span>')
    out = ROOT / "演示说明书_MacBook.pdf"
    HTML(string=f"<style>{CSS}</style>{html}").write_pdf(out)
    print("wrote", out)


if __name__ == "__main__":
    main()
