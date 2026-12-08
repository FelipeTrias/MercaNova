"""Arma el PDF de la entrega a partir de documento_tecnico.md.

Uso (desde la raíz del repo):  python docs/entrega/build_pdf.py

- Renderiza el Markdown con marked.js y los diagramas ```mermaid``` con mermaid.js (CDN), e imprime en tamaño carta (formato de informe ORT) con
  Edge o Chrome en modo headless. Necesita conexión a internet para bajar las dos librerías.
- `[[CAPTURA: id | Pie]]` se reemplaza por `capturas/<id>.png` si existe; si no, por un recuadro marcado.
- `[[PENDIENTE: texto]]` se resalta en amarillo para que no se escape al PDF final.
"""

import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "documento_tecnico.md"
CAPTURES = HERE / "capturas"
HTML_OUT = HERE / "documento_tecnico.html"
PDF_OUT = HERE / "MercaNova_Documento_Tecnico.pdf"
RENDER_BUDGET_MS = 30000

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "msedge", "google-chrome", "chromium", "chrome",
]

CAPTURE_RE = re.compile(r"^\[\[CAPTURA:\s*([\w-]+)\s*\|\s*(.+?)\]\]\s*$", re.MULTILINE)
PENDING_RE = re.compile(r"\[\[PENDIENTE:\s*(.+?)\]\]")

TEMPLATE = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>MercaNova — Documento técnico</title>
<style>
@page { size: letter; margin: 0.7in 0.8in 0.65in 0.8in;
        @bottom-right { content: counter(page); font-family: Arial, sans-serif; font-size: 9pt; color: #444; } }
@page :first { @bottom-right { content: none; } }
body { font-family: Arial, sans-serif; font-size: 11pt; line-height: 1.4; color: #000; }
.cover { text-align: center; font-family: "Times New Roman", Times, serif; font-weight: bold; break-after: page; }
.cover-logo { width: 10.5cm; margin: 0 auto 6px; display: block; }
.cover-big { font-size: 26pt; margin: 0 0 18px; line-height: 1.2; }
.cover-req { font-size: 20pt; margin: 30px 0 0; line-height: 1.25; }
.cover-sub { font-size: 18pt; margin: 28px 0 36px; line-height: 1.25; }
.cover-names { font-size: 18pt; line-height: 1.5; margin: 0 0 40px; }
.cover-tutor { font-size: 14pt; font-weight: normal; margin: -24px 0 36px; }
.cover-meta { font-size: 12pt; font-weight: normal; line-height: 1.5; margin: 0; }
h1 { font-size: 20pt; color: #000; margin-top: 24px; }
h2 { font-size: 16pt; color: #000; margin-top: 22px; break-after: avoid; }
h3 { font-size: 12pt; color: #000; margin-top: 16px; break-after: avoid; }
p, li { orphans: 3; widows: 3; }
table { border-collapse: collapse; width: 100%; margin: 10px 0; font-size: 9pt; break-inside: auto; }
th { background: #e6e6e6; color: #000; text-align: left; padding: 5px 6px; }
td { border-bottom: 1px solid #d5dae3; padding: 4px 6px; vertical-align: top; }
tr { break-inside: avoid; }
code { font-family: Consolas, monospace; font-size: 9pt; background: #f1f3f7; padding: 0 3px; border-radius: 3px; }
pre { background: #f1f3f7; padding: 8px 10px; border-radius: 4px; font-size: 8.5pt; white-space: pre-wrap;
      break-inside: avoid; }
pre code { background: none; padding: 0; }
blockquote { border-left: 3px solid #8aa1c9; margin: 10px 0; padding: 2px 12px; color: #3c4a66; background: #f6f8fb; }
.mermaid { text-align: center; margin: 12px 0; break-inside: avoid; }
.mermaid svg { max-width: 100%; height: auto; }
@page wide { size: letter landscape; margin: 12mm; }
.mermaid.wide { page: wide; }
.mermaid.wide svg { max-height: 175mm; }
figure { margin: 14px 0; text-align: center; break-inside: avoid; }
figure img { max-width: 100%; max-height: 120mm; border: 1px solid #d5dae3; }
figcaption { font-size: 9pt; color: #333; font-style: italic; margin-top: 4px; }
.missing { border: 2px dashed #c0392b; color: #c0392b; padding: 28px; font-weight: 600; }
.pending { background: #fff3a3; color: #7a5b00; padding: 0 4px; font-weight: 600; }
</style></head>
<body><main id="doc"></main>
<script id="source" type="application/json">__SOURCE__</script>
<script src="https://cdn.jsdelivr.net/npm/marked@12/marked.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
<script>
const markdown = JSON.parse(document.getElementById("source").textContent);
const renderer = new marked.Renderer();
const baseCode = renderer.code.bind(renderer);
renderer.code = (code, lang) => {
  if (lang !== "mermaid") return baseCode(code, lang);
  const wide = code.trimStart().startsWith("%% wide");  // diagrama ancho: va en una página apaisada propia
  return `<div class="mermaid${wide ? " wide" : ""}">${code}</div>`;
};
document.getElementById("doc").innerHTML = marked.parse(markdown, { renderer, gfm: true });
// IDs cortos ("RF-01", "D-12") en una sola línea; una celda larga sí puede partirse, si no la tabla se pasa de la hoja.
document.querySelectorAll("td:first-child").forEach(td => { if (td.textContent.trim().length <= 8) td.style.whiteSpace = "nowrap"; });
mermaid.initialize({ startOnLoad: false, theme: "neutral", securityLevel: "strict", flowchart: { useMaxWidth: true } });
mermaid.run({ querySelector: ".mermaid" });
</script></body></html>
"""


def _capture(match: re.Match[str]) -> str:
    capture_id, caption = match.group(1), html.escape(match.group(2).strip())
    image = CAPTURES / f"{capture_id}.png"
    if image.exists():
        body = f'<img src="capturas/{capture_id}.png" alt="{caption}">'
    else:
        body = f'<div class="missing">FALTA LA CAPTURA: capturas/{capture_id}.png</div>'
    # Líneas en blanco alrededor: si no, marked sigue el bloque HTML y deja "###" o "---" siguientes como texto.
    return f"\n<figure>{body}<figcaption>{caption}</figcaption></figure>\n\n"


# "~8 GB" no es tachado: en GFM dos "~" en la misma línea tachan lo del medio. Se escapan fuera del código.
def _escape_tildes(text: str) -> str:
    parts = re.split(r"(```.*?```|`[^`\n]*`)", text, flags=re.DOTALL)
    return "".join(part if part.startswith("`") else part.replace("~", "\\~") for part in parts)


def build_html() -> list[str]:
    """Escribe el HTML y devuelve las capturas que faltan."""
    text = SOURCE.read_text(encoding="utf-8")
    missing = [m.group(1) for m in CAPTURE_RE.finditer(text) if not (CAPTURES / f"{m.group(1)}.png").exists()]
    text = CAPTURE_RE.sub(_capture, _escape_tildes(text))
    text = PENDING_RE.sub(lambda m: f'<span class="pending">PENDIENTE: {html.escape(m.group(1))}</span>', text)
    payload = json.dumps(text, ensure_ascii=False).replace("</", "<\\/")
    HTML_OUT.write_text(TEMPLATE.replace("__SOURCE__", payload), encoding="utf-8")
    return missing


def find_browser() -> str:
    for candidate in BROWSERS:
        found = shutil.which(candidate) or (candidate if Path(candidate).exists() else None)
        if found:
            return found
    sys.exit("No encontré Edge ni Chrome para imprimir el PDF.")


def print_pdf(browser: str) -> None:
    subprocess.run(
        [browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
         f"--virtual-time-budget={RENDER_BUDGET_MS}", f"--print-to-pdf={PDF_OUT}", HTML_OUT.as_uri()],
        check=True, timeout=180, capture_output=True,
    )


if __name__ == "__main__":
    missing_captures = build_html()
    print_pdf(find_browser())
    pending = len(PENDING_RE.findall(SOURCE.read_text(encoding="utf-8")))
    print(f"PDF: {PDF_OUT}")
    print(f"Capturas que faltan ({len(missing_captures)}): {', '.join(missing_captures) or 'ninguna'}")
    print(f"Pendientes marcados: {pending}")
