"""Native file export and an in-app WebView2 PDF print window."""
import base64
import re
import uuid
import shutil
from pathlib import Path


def decode_pdf(value):
    if not isinstance(value, str) or len(value) > 180_000_000:
        raise ValueError('Die PDF-Datei ist zu groß oder ungültig.')
    data = base64.b64decode(value, validate=True)
    if not data.startswith(b'%PDF-'):
        raise ValueError('Keine gültige PDF-Datei.')
    return data


def save_files(folder, files):
    """Use exclusive creation: never overwrite another document."""
    destination = Path(folder).resolve()
    saved = []
    try:
        for entry in files:
            name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', str(entry['name'])).strip(' .')
            if not name.lower().endswith('.pdf') or len(name) > 180:
                raise ValueError('Ungültiger PDF-Dateiname.')
            if name.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}:
                name = '_' + name
            data = decode_pdf(entry['data'])
            count = 1
            while True:
                target = destination / (name if count == 1 else f'{name[:-4]} ({count}).pdf')
                try:
                    with target.open('xb') as output:
                        saved.append(target)
                        output.write(data)
                    break
                except FileExistsError:
                    count += 1
        return [path.name for path in saved]
    except Exception:
        for path in saved:
            path.unlink(missing_ok=True)
        raise


class PdfActions:
    def __init__(self, data, owner):
        self.cache = Path(data).resolve() / 'print-cache'
        self.owner = owner
        self.windows = []

    def save_pdf_files(self, files):
        import webview
        try:
            if not isinstance(files, list) or not 1 <= len(files) <= 500:
                raise ValueError('Ungültige Belegauswahl.')
            folder = self.owner().create_file_dialog(webview.FileDialog.FOLDER)
            if not folder:
                return {'cancelled': True}
            names = save_files(folder[0], files)
            return {'saved': len(names), 'names': names}
        except Exception as error:
            return {'error': str(error)}

    def print_pdf(self, encoded):
        import webview
        work = None
        try:
            data = decode_pdf(encoded)
            self.cache.mkdir(parents=True, exist_ok=True)
            work = self.cache / uuid.uuid4().hex
            work.mkdir()
            path = work / 'Sammeldruck.pdf'
            path.write_bytes(data)
            # WebView2's ShowPrintUI cannot print its embedded PDF plugin.
            # Convert the cached final pages to vector SVG, preserving page size,
            # glyph outlines and the already-expanded copies without recalculation.
            import pymupdf
            sheets, rules = [], []
            with pymupdf.open(path) as document:
                for index, page in enumerate(document):
                    width, height = page.rect.width * 25.4 / 72, page.rect.height * 25.4 / 72
                    image = f'page-{index}.svg'
                    (work / image).write_text(page.get_svg_image(text_as_path=True), encoding='utf-8')
                    rules.append(f'@page page{index}{{size:{width}mm {height}mm;margin:0}} .page{index}{{page:page{index};width:{width}mm;height:{height}mm}}')
                    sheets.append(f'<section class="sheet page{index}"><img src="{image}"></section>')
            markup = '<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Sammeldruck</title><style>' + ''.join(rules) + 'html,body{margin:0;padding:0;background:#383838}.sheet{box-sizing:border-box;background:white;margin:16px auto;break-after:page}.sheet:last-child{break-after:auto}.sheet img{display:block;width:100%;height:100%}@media print{html,body{background:white}.sheet{margin:0;overflow:hidden}}</style></head><body>' + ''.join(sheets) + '</body></html>'
            source = work / 'Druckvorschau.html'
            source.write_text(markup, encoding='utf-8')
            preview = webview.create_window('MyOffice · Sammeldruck', source.as_uri(), width=1100, height=850)
            self.windows.append(preview)

            def ready():
                try:
                    from System import Action
                    from Microsoft.Web.WebView2.Core import CoreWebView2PrintDialogKind
                    def show():
                        preview.native.webview.CoreWebView2.ShowPrintUI(CoreWebView2PrintDialogKind.Browser)
                    preview.native.Invoke(Action(show))
                except Exception:
                    # The embedded PDF viewer keeps its own print command available.
                    import logging
                    logging.exception('Automatischer PDF-Druckdialog konnte nicht geöffnet werden')

            def cleanup():
                if preview in self.windows:
                    self.windows.remove(preview)
                shutil.rmtree(work, ignore_errors=True)
            preview.events.loaded += ready
            preview.events.closed += cleanup
            return {'opened': True}
        except Exception as error:
            if work is not None:
                shutil.rmtree(work, ignore_errors=True)
            return {'error': str(error)}
