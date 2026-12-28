(() => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'Auf Updates prüfen';
    const panel = document.createElement('details');
    panel.style.cssText = 'position:fixed;right:12px;bottom:12px;z-index:1000;padding:8px;background:Canvas;color:CanvasText;border:1px solid GrayText;border-radius:6px';
    const summary = document.createElement('summary');
    summary.textContent = 'Updates';
    const status = document.createElement('p');
    status.setAttribute('role', 'status');
    panel.append(summary, button, status);
    document.body.append(panel);
    let version = null;
    window.addEventListener('pywebviewready', async () => {
        try {
            const result = await window.pywebview.api.check_release();
            if (result.version) {
                version = result.version;
                summary.textContent = 'Update verfügbar';
                status.textContent = 'Version ' + version + ' verfügbar.';
                button.textContent = 'Herunterladen und neu starten';
            }
        } catch {
            // The manual check shows connection or authentication errors.
        }
    }, {once: true});
    button.addEventListener('click', async () => {
        button.disabled = true;
        try {
            const api = window.pywebview.api;
            if (version) {
                status.textContent = 'Update wird heruntergeladen …';
                await api.download_release();
                await window.MyOfficeDesktop.installUpdate();
            } else {
                const result = await api.check_release();
                version = result.version;
                status.textContent = version ? 'Version ' + version + ' verfügbar.' : result.message;
                if (version) button.textContent = 'Herunterladen und neu starten';
            }
        } catch (error) {
            status.textContent = error.message || String(error);
        } finally {
            button.disabled = false;
        }
    });
})();
