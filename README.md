# zerez-mcp

Python-Client und Kommandozeile für **ZEREZ**, das Zentrale Register für Einheiten- und
Komponentenzertifikate (<https://www.zerez.net/units-and-certificates>). Die Bibliothek
ist vom CLI getrennt und soll im nächsten Schritt als Grundlage für einen MCP-Server dienen.

## Backend

Das Frontend von zerez.net ist eine React-App, die ein **GraphQL-Gateway (HotChocolate)**
anspricht:

```
POST https://app-zerez-weeu-gatewaysvc-prod-01.azurewebsites.net/graphql/
Content-Type: application/json
```

* Lesende Abfragen funktionieren **ohne Anmeldung**, Introspection ist offen.
* Die Übersichtstabelle nutzt `unitOverview(skip, take, where, order)` (Typ `UnitOverview`).
* Technische Daten einer Einheit liefert `unit(id: UUID!)` (Typ `Unit`, ca. 90 Felder:
  Leistungen, Ströme, Kurzschlussströme, Flicker- und Schaltfaktoren, Netzeinspeisung …).
* Zertifikate: `certificates(where, …)` mit Normen, Softwareversionen, Dateien, Einheiten.
* Nachweisdokumente: `certificateFileStorageLocation` ist ein **signierter, kurzlebiger** Pfad
  `api/PublicDownload/…` relativ zum Gateway, liefert direkt das PDF.
* Matrix-/Trägheitsparameter (`matrixParameters`, `inertiaParameters`) sind rollenbasiert
  freigegeben und kommen anonym als `null`.
* Das Backend liefert `1900-01-01…` statt `null` für fehlende Datumswerte; der Client
  wandelt das in `None` um.

### ZEREZ-ID

| Format | Bedeutung |
| --- | --- |
| `ZE-XXXX-XXXX-0001` | Einheit (`unitCode`) |
| `ZE-XXXX-XXXX` | Zertifikat (`certificateCode`); die Einheiten hängen `-0001`, `-0002` … an |

Die erste Vierergruppe ist der Code des Zertifizierers bzw. Herstellers (`tenantCode`).

## Installation

```bash
uv tool install zerez-client      # CLI global, von PyPI (nach dem ersten Release)
uvx --from zerez-client zerez …   # oder ohne Installation
uv add zerez-client               # als Bibliothek in einem uv-Projekt

# Entwicklung aus dem Repo:
uv sync                           # legt .venv an, inkl. dev-Gruppe
uv run zerez --help
```

Das PyPI-Paket heißt `zerez-client`, das Python-Modul `zerez`, der Befehl `zerez`.

## CLI

```bash
zerez search "SUN-5K"                                  # Freitext
zerez search -m SMA --category INVERTER --norm 4105 --take 50
zerez search --energy PV_WITH_STORAGE --min-power 3 --max-power 10
zerez unit ZE-KAXY-Z16S-0001                           # Übersicht + technische Daten
zerez unit ZE-KAXY-Z16S-0001 --all --json
zerez cert ZE-KAXY-Z16S --chain                        # Zertifikat inkl. Revisionskette
zerez download ZE-KAXY-Z16S -o ./pdf                   # PDF-Nachweise laden
zerez norms
zerez schema UnitOverviewFilterInput                   # Schema erkunden
zerez query '{ unitOverview(take: 1) { totalCount } }' # Rohe GraphQL-Abfrage
```

`--json` funktioniert bei allen Befehlen.

## Bibliothek

```python
from zerez import ZerezClient

with ZerezClient() as z:
    page = z.search_units(manufacturer="Deye", take=10)
    unit = z.get_unit("ZE-KAXY-Z16S-0001")      # {"overview": …, "technical": …}
    certs = z.get_certificates("ZE-KAXY-Z16S")
```

## Tests

```bash
uv run pytest            # Unit-Tests mit gemocktem Backend
uv run pytest -m live    # gegen das echte Backend
```

## Release auf PyPI

Veröffentlicht wird per GitHub Actions mit PyPI *Trusted Publishing*
(`.github/workflows/pypi.yml`, `uv build` + `uv publish`), ohne API-Token im Repo:

1. Einmalig auf <https://pypi.org/manage/account/publishing/> einen *pending publisher*
   anlegen: Projekt `zerez-client`, Owner `the78mole`, Repo `zerez-mcp`,
   Workflow `pypi.yml`, Environment `pypi`.
2. Version setzen: `uv version X.Y.Z` und `__version__` in `src/zerez/__init__.py`.
3. Auf GitHub ein Release mit Tag `vX.Y.Z` veröffentlichen, der Workflow lädt dann hoch.

## Nächster Schritt: MCP-Server

Die Methoden von `ZerezClient` (`search_units`, `get_unit`, `get_certificates`,
`get_certificate_chain`, `list_norms`) lassen sich 1:1 als MCP-Tools registrieren.
