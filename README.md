# Abrechnungskaiser

Eigenständige Windows-Anwendung für Warenwirtschaft und Belege. Der Quellstand enthält die benötigten gemeinsamen Module und UI-Dateien. Der bestehende Datenpfad unter %LOCALAPPDATA%\MyOffice dient der Weiterverwendung der InvoicePy-Daten.

Für den Build unter Windows: Abhängigkeiten installieren und `py build_release.py` ausführen. Das Release-ZIP entpacken und `Install.cmd` starten. Die Installation erfolgt pro Benutzer und richtet einen Startmenü-Eintrag ein. Microsoft Edge WebView2 Runtime wird benötigt.

Die App prüft beim Start das private GitHub-Repository auf neuere Releases. Das Menü Updates erlaubt eine manuelle Prüfung und installiert ein ausgewähltes Update nach dem Download und der Prüfung der von GitHub gemeldeten SHA-256-Prüfsumme. Die private Verteilung verwendet die vorhandene Anmeldung der GitHub CLI. Releases werden als v<VERSION> mit dem vom Build erzeugten Windows-ZIP veröffentlicht.

Für die spätere DocuPy-Anbindung ist ein vollständiger Beleg-Workflow vorgesehen: Vorlage im Dokumenteneditor bearbeiten, strukturierte Rechnungsdaten einsetzen, eine individuelle Fassung erstellen und als PDF ausgeben. Die Belegdaten bleiben in der Warenwirtschaft, die Dokumentbearbeitung erhält eine versionierte Schnittstelle. Rust wird anschließend anhand konkreter Messungen und eines begrenzten Prototyps bewertet.
