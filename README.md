# Belege Autopilot für Lexoffice

Automatische Rechnungsverarbeitung mit intelligenter Metadaten-Extraktion und automatischem Transaction Matching in Lexoffice.

## Features

✅ **Intelligente PDF-Analyse**
- Erkennt Lieferanten automatisch (DHL, Google, Amazon, etc.)
- Extrahiert Rechnungsbeträge mit korrekter deutscher Zahlenformatierung
- Liest Rechnungsnummer, Datum, Fälligkeitsdatum
- Findet IBAN für präzises Transaction Matching

✅ **Lexoffice Integration**
- Erstellt automatisch Lieferantenkontakte
- Lädt Belege mit vollständigen Metadaten hoch
- **Automatisches Transaction Matching** durch:
  - Korrekten Bruttobetrag
  - IBAN-Extraktion
  - Präzise Datumsangaben

✅ **Robuste Verarbeitung**
- Duplikatserkennung via MD5-Hashing
- Rate-Limiting für API-Aufrufe
- Ausführliches Logging
- Fehlerbehandlung und Retry-Logik

## Installation

```bash
# Python 3.11+ erforderlich
pip install PyPDF2 requests
```

## Konfiguration

```bash
# Lexoffice API Key setzen
export LEXOFFICE_API_KEY="dein-api-key"
```

## Verwendung

### 1. Gmail-Extraktor (optional)

```bash
cd /pfad/zur/invoice_extractor
python3 gmail_extractor_v11.py
```

Extrahiert Rechnungen aus Gmail und speichert sie in `confirmed_invoices/`.

### 2. Belege zu Lexoffice hochladen

```bash
python3 process_invoicesv15_FIXED.py
```

**Workflow:**
1. PDFs in `drop_here/` Ordner legen
2. Script ausführen
3. Verarbeitete Belege werden nach `processed/` verschoben
4. Check Lexoffice - Transaktionen sollten automatisch zugeordnet sein!

## Deutsche Zahlenformat-Unterstützung

Das System parst korrekt:
- `34,50 €` → `34.50` ✅
- `2.286,36 €` → `2286.36` ✅
- `1.234.567,89 €` → `1234567.89` ✅

## Extrahierte Metadaten

Für optimales Transaction Matching extrahiert das System:

- **Betrag**: Priorisiert "Rechnungsbetrag (inklusive Umsatzsteuer)"
- **Datum**: Rechnungsdatum und Fälligkeitsdatum
- **Lieferant**: Automatische Erkennung + Kontakt-Matching/Erstellung
- **IBAN**: Bank-Verbindung für präzises Matching
- **Rechnungsnummer**: Für eindeutige Identifikation

## Unterstützte Lieferanten

Das System erkennt automatisch:
- DHL / Deutsche Post
- Google (Ads, Cloud, Workspace)
- Amazon / AWS
- Shopify
- PayPal
- Microsoft
- Apple
- ...und mehr

## Sicherheit

⚠️ **Niemals committen:**
- API Keys
- Credentials-Dateien
- Tatsächliche PDF-Rechnungen
- tracking.json (enthält Datei-Hashes)

Die `.gitignore` ist bereits konfiguriert, um sensible Daten zu schützen.

## Projektstruktur

```
invoice_automation/
├── drop_here/              # Hier PDFs ablegen
├── processed/              # Verarbeitete PDFs (git-ignored)
├── gmail_extractor_v11.py  # Gmail-Integration
├── process_invoicesv15_FIXED.py  # Haupt-Upload-Script
├── tracking.json           # Duplikats-Tracking (git-ignored)
└── README.md
```

## Fehlerbehebung

### "Rate limit exceeded"
Das Script wartet automatisch 1 Sekunde zwischen Uploads. Bei großen Batches kann es zu 429-Fehlern kommen - einfach später erneut versuchen.

### "No voucher ID returned"
Check API-Response in Logs. Meist fehlen Pflichtfelder oder der API Key ist ungültig.

### Transaction matching funktioniert nicht
Prüfe:
1. ✅ Betrag korrekt? (Brutto, nicht Netto)
2. ✅ IBAN extrahiert? (steht in "Bemerkung")
3. ✅ Datum korrekt?

## Technische Details

### Betragserkennung

Regex-Patterns priorisiert nach Genauigkeit:

1. `Rechnungsbetrag (inklusive Umsatzsteuer)` ← Beste Option
2. `Rechnungsbetrag` ← Fallback
3. `Gesamtsumme in EUR`
4. Generische Betrags-Patterns

### IBAN-Extraktion

Regex: `[A-Z]{2}\d{2}[\s]?[\dA-Z]{4}...`

Findet IBANs in beliebigem Format (mit/ohne Leerzeichen).

### Lieferanten-Matching

1. Suche nach existierendem Kontakt via Name
2. Falls nicht gefunden → automatische Erstellung
3. Verknüpfung mit Beleg

## Entwicklung

**Getestet mit:**
- Python 3.11+
- PyPDF2 3.0+
- Lexoffice API v1

**Bekannte Einschränkungen:**
- Nur PDF-Rechnungen (keine Bilder)
- Deutsche Rechnungsformate optimiert
- Rate Limit: ~1 Upload/Sekunde

## Lizenz

Privates Projekt - Alle Rechte vorbehalten.

## Kontakt

Bei Fragen oder Problemen: Issue auf GitHub erstellen.

---

**Automatisierung, die funktioniert.** 🚀
