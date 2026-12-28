"""MyOffice document printing from the original editor preview; no alternate layout.

Existing immutable PDF originals remain readable via pdf_for_record. Documents
without an original must be rendered from the editor HTML using pdf_from_preview.
"""
from __future__ import annotations
import json

import io
from pypdf import PdfReader, PdfWriter


def pdf_for_record(con, kind: str, record_id: int) -> bytes:
    """Return a stored, unmodified PDF; never fabricate a substitute."""
    if kind != 'document':
        raise ValueError('Keine gespeicherte PDF. Die originale Belegvorschau wird benötigt.')
    row = con.execute('SELECT id FROM documents WHERE id=? AND archived=0',(record_id,)).fetchone()
    if row is None:
        raise ValueError('Beleg nicht gefunden.')
    saved = con.execute("SELECT content FROM document_outputs WHERE document_id=? AND output_type='PDF'",(record_id,)).fetchone()
    if saved and bytes(saved['content']).lstrip().startswith(b'%PDF-'):
        return bytes(saved['content'])
    raise ValueError('Keine gespeicherte PDF. Die originale Belegvorschau wird benötigt.')


def bundle_pdfs(pdf_documents: list[tuple[bytes,int]]) -> bytes:
    writer = PdfWriter()
    for data, copies in pdf_documents:
        src = PdfReader(io.BytesIO(data))
        for _ in range(copies):
            for page in src.pages: writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()

# Printing always consumes the exact rendered preview DOM from the editor.
# No surrogate financial calculations, footer templates or address layout exist here.
def pdf_from_preview(html: str) -> bytes:
    """Render the existing preview markup using MyOffice's original stylesheet."""
    import os
    import re
    import shutil
    import subprocess
    import tempfile
    from pathlib import Path
    
    if not isinstance(html, str) or not 100 < len(html) < 2_000_000:
        raise ValueError('Die PDF-Vorschau ist leer oder zu groß.')
    if not re.match(r'^\s*<div\s+class="[^"]*document-pdf-preview-paper', html):
        raise ValueError('Keine gültige Belegvorschau übermittelt.')
    # Only data-URI images are allowed. This prevents accessing internal URLs or
    # local files through injected HTML in the renderer.
    forbidden = r'<\s*(?:script|iframe|object|embed|link|meta|style|svg|foreignObject|form|input)\b|\bon\w+\s*=|\b(?:src|href)\s*=\s*[\"\'](?!data:image/)|url\s*\('
    # The logo is encoded as base64 and needs no network access.
    if re.search(forbidden, html, re.I):
        raise ValueError('Die Belegvorschau enthält nicht erlaubte externe Inhalte.')
    stylesheet = Path(__file__).resolve().parent / 'static' / 'web_app.css'
    if not stylesheet.is_file():
        raise RuntimeError('MyOffice-Druckstylesheet fehlt.')
    css = stylesheet.read_text(encoding='utf-8')
    # Embed locally installed document fonts in the trusted renderer wrapper.
    from html import unescape
    families={name.strip(' \"\'') for name in re.findall(r'font-family:\s*([^;]+)',unescape(html),re.I)}
    try:
        from myoffice.documents import font_manager
        for face in font_manager.faces():
            if face['family'] in families:
                css+='@font-face{font-family:'+json.dumps(face['family'])+';font-style:'+face.get('style','normal')+';font-weight:'+str(face.get('weight',400))+';src:url('+face['data']+');}'
    except ImportError:pass

    # Print CSS already exists for precisely this preview, including A4 geometry.
    wrapper = ('<!doctype html><html lang="de"><head><meta charset="utf-8">'
               '<style>' + css + '''
               @page {size:A4; margin:0}
               html,body{margin:0!important;padding:0!important;background:#fff!important}
               body.print-document-preview .document-pdf-preview-paper {
                 width:210mm!important;max-width:210mm!important;min-height:297mm!important;
                 margin:0!important;padding:14mm 16mm 16mm!important;
                 border:0!important;border-radius:0!important;box-shadow:none!important;
                 box-sizing:border-box!important;background:white!important;color:#111827
               }
               </style></head><body class="print-document-preview">'''
               + html + '</body></html>')
    paginator = Path(__file__).resolve().parents[1] / 'desktop' / 'web' / 'document-pages.js'
    if paginator.is_file():
        wrapper = wrapper.replace('</body>', '<script>'+paginator.read_text(encoding='utf-8')+'\nwindow.addEventListener(\"load\",()=>window.MyOfficePages.all());</script></body>')
    # Chromium is opt-in because headless startup can hang on Synology NAS.
    # WeasyPrint is the reliable cross-platform default.
    chrome_path = os.environ.get('MELIBILL_CHROMIUM_PATH') or next(
        (path for name in ('chromium', 'chromium-browser', 'google-chrome', 'google-chrome-stable')
         if (path := shutil.which(name))), None
    )
    if not chrome_path and os.name == 'nt':
        # The desktop already depends on Edge/WebView2. Use installed Edge for
        # faithful PDF rendering without requiring a separate server renderer.
        chrome_path = next((str(path) for base in ('PROGRAMFILES(X86)','PROGRAMFILES','LOCALAPPDATA')
                            if (path := Path(os.environ.get(base,'')) / 'Microsoft/Edge/Application/msedge.exe').is_file()), None)
    if chrome_path:
        with tempfile.TemporaryDirectory(prefix='melibill_print_') as workdir:
            source = Path(workdir) / 'beleg.html'
            target = Path(workdir) / 'beleg.pdf'
            source.write_text(wrapper, encoding='utf-8')
            args = [chrome_path, '--headless', '--no-sandbox', '--disable-gpu',
                    '--user-data-dir=' + str(Path(workdir) / 'profile'), '--no-first-run',
                    '--disable-dev-shm-usage', '--no-pdf-header-footer',
                    '--print-to-pdf=' + str(target), source.as_uri()]
            result = subprocess.run(args, capture_output=True, timeout=40)
            if result.returncode or not target.is_file():
                raise RuntimeError('Chromium konnte die Belegvorschau nicht als PDF rendern: '
                                   + result.stderr.decode('utf-8','replace')[-400:])
            data = target.read_bytes()
    else:
        try:
            from weasyprint import HTML
        except (ImportError, OSError) as exc:
            raise RuntimeError('Für originalgetreuen PDF-Druck wird Chromium oder WeasyPrint '
                               'auf dem ERP-Server benötigt. Bitte Chromium installieren '
                               'oder WeasyPrint mit den Systembibliotheken einrichten.') from exc
        # Deny all URL loads in WeasyPrint, except inline data images.
        from weasyprint import default_url_fetcher
        def safe_fetch(url, *args, **kwargs):
            if not url.startswith('data:image/'):
                raise ValueError('Externe Ressourcen in der Belegvorschau sind gesperrt.')
            return default_url_fetcher(url, *args, **kwargs)
        data = HTML(string=wrapper, url_fetcher=safe_fetch).write_pdf()
    if not data.startswith(b'%PDF-'):
        raise RuntimeError('PDF-Renderer hat kein gültiges PDF erzeugt.')
    return data
