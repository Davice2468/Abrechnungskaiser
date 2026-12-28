"""Native close interception shared by independently running applications."""
import logging
import threading


def bind_close(window, bridge):
    def closing():
        if bridge.allowed:
            return True
        with bridge.lock:
            if bridge.pending:
                return False
            bridge.pending = True

        def check():
            try:
                if not window.evaluate_js('Boolean(window.MyOfficeDesktop?.requestClose)'):
                    raise RuntimeError('Die Schließprüfung der Oberfläche ist nicht erreichbar.')
                window.evaluate_js('void window.MyOfficeDesktop.requestClose()')
            except Exception:
                logging.exception('Schließprüfung fehlgeschlagen')
                bridge.cancel_close()
                # A broken web view must still offer an explicit, native way out.
                import ctypes
                result = ctypes.windll.user32.MessageBoxW(
                    None, 'Die Oberfläche reagiert nicht. Ohne Speichern schließen?\n'
                    'Noch nicht gespeicherte Änderungen können verloren gehen.',
                    'MyOffice schließen', 0x00000004 | 0x00000030 | 0x00000100)
                if result == 6:
                    bridge.approve_close()

        threading.Thread(target=check, daemon=True).start()
        return False

    window.events.closing += closing


def startup_error(program):
    import sys
    if '--smoke-test' in sys.argv:
        import json
        from pathlib import Path
        if '--result' in sys.argv:
            Path(sys.argv[sys.argv.index('--result') + 1]).write_text(
                json.dumps(dict(program=program, ok=False, error=str(sys.exception()))), 'utf-8')
        raise SystemExit(1)
    import ctypes
    logging.exception('%s konnte nicht gestartet werden', program)
    ctypes.windll.user32.MessageBoxW(None,
        f'{program} konnte nicht gestartet werden. Details stehen im Programmprotokoll.', program, 16)
