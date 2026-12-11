# Familien-Essensplaner

Selbstgehostete Web-App (PWA) für die gemeinsame Abendessen-Planung einer
Familie: Wochenplan für die Folgewoche (Montag bis Sonntag, eine Hauptmahlzeit
ab 16 Uhr für 4 Personen), Wünsche und Abstimmung, Eltern-Veto,
KI-gestützte Zutatenlisten und Übertragung der Einkaufsliste nach **Bring!**.

- **Backend:** Python 3.13, FastAPI, SQLModel, SQLite (`backend/`)
- **Frontend:** React 19, Vite, Tailwind CSS 4, `vite-plugin-pwa` (`frontend/`)
- **Betrieb:** ein Container. FastAPI liefert die API unter `/api` und das
  gebaute Frontend unter `/` aus. Die Daten liegen in `/data/essensplaner.db`.

## Funktionen

| Bereich | Eltern | Kinder |
|---|---|---|
| Wochenplan ansehen, Gerichte vorschlagen, abstimmen (👍 = 1 Punkt, ⭐ = 2 Punkte, ein Favorit pro Tag) | ✅ | ✅ |
| Neuen Essenswunsch eintragen | ✅ (direkt im Pool) | ✅ (als „Wunsch“, nur der Name nötig) |
| Rezept aus Link übernehmen (Chefkoch, Blogs …), auf 4 Personen umgerechnet | ✅ | – |
| Veto einlegen, bei Patt entscheiden, Tag/Woche fixieren | ✅ | – |
| Rezepte verwalten, Wünsche in den Pool übernehmen, archivieren | ✅ | nur eigene Wünsche bearbeiten |
| Preisstufe (€ / €€ / €€€) eines Rezepts festlegen | ✅ | – |
| Einkaufsliste: Vorrat abhaken, ergänzen, **An Bring! senden** | ✅ | nur ansehen |
| Bestelltag anlegen („Bestellen statt kochen“), Anbieterabstimmung schließen, Besteller festlegen | ✅ | – |
| Anbieter vorschlagen und abstimmen, eigene Bestellung eintragen, Sammelübersicht sehen | ✅ | ✅ |
| Anbieter und Speisekarten pflegen (Import aus Link) | ✅ | nur ansehen |
| Familienmitglieder und PINs verwalten | ✅ | eigene PIN ändern |

**Ablauf einer Woche**

1. Alle schlagen für die Tage der Folgewoche Gerichte aus dem Pool vor oder
   tragen neue Wünsche ein. Wer vorschlägt, stimmt automatisch mit 👍 dafür.
2. Alle stimmen ab. Eltern können per Veto einen Vorschlag aus der Wertung
   nehmen. Bei Gleichstand an der Spitze (Patt) entscheidet ein Elternteil.
3. „Tage mit klarer Mehrheit fixieren“ erledigt alle eindeutigen Tage auf
   einmal. Danach „Woche fixieren & Einkaufsliste erstellen“.
4. Das Backend summiert die Zutaten aller 7 Tage (`500 g` + `0,5 kg` Nudeln
   = `1 kg`) und gruppiert sie nach Supermarkt-Bereich.
5. Eltern haken ab, was schon im Vorrat ist, und senden den Rest mit
   Mengenangabe als Spezifikation an die Bring!-Liste.

**Bestelltage (ab 0.4)**

An Tagen ohne Kochen legen Eltern in der Tagesansicht „Bestellen statt kochen“
an. Alle schlagen Anbieter aus der gepflegten Liste vor und stimmen wie bei
Gerichten ab (👍/⭐, Patt-Erkennung). Eltern schließen die Abstimmung und
bestimmen, wer bestellt. Danach trägt jede Person ihre Positionen ein, aus der
Speisekarte des Anbieters oder als Freitext. Die Sammelübersicht summiert gleiche
Positionen, rechnet die Kosten zusammen und lässt sich kopieren. Der Besteller
markiert am Ende „Bestellt“. Bestelltage zählen beim Fixieren der Woche als
fixiert und tragen nichts zur Einkaufsliste bei.

Speisekarten kommen per Link-Import (Eltern, Menü „Anbieter“): Die App liest
schema.org/Menu aus der Seite (z. B. https://pizzeria-beispiel.example/), sonst die KI,
falls konfiguriert. Gerichte lassen sich auch von Hand ergänzen.

**Grenzen für Wünsche (damit es nicht jeden Tag Sushi gibt)**

| Regel | Standard | Wirkung |
|---|---|---|
| Wochenbudget für teure Gerichte | 1 × €€€ | Ist es ausgeschöpft, gewinnt kein weiteres €€€-Gericht per Mehrheit, und Kinder können keines mehr vorschlagen. |
| Abwechslung | 1 × pro Woche | Dasselbe Gericht gewinnt pro Woche nur einmal per Mehrheit. |
| Freigabe | immer | Ein Wunsch gewinnt erst per Mehrheit, wenn die Eltern ihn in den Pool übernommen haben. Dabei setzen sie die Preisstufe. |
| Vorschlags-Kontingent | 7 je Kind und Woche | Wer sein Kontingent aufgebraucht hat, muss erst einen Vorschlag zurückziehen. |

Eltern sind von allen Grenzen ausgenommen: Mit „Nehmen“ wählen sie bewusst
auch ein Gericht über dem Budget, etwa zum Geburtstag. „Per Mehrheit
fixieren“ und „Tage mit klarer Mehrheit fixieren“ lassen solche Tage offen
und zeigen am Vorschlag den Grund an. Neue und bestehende Rezepte haben die
Preisstufe €€, bis die Eltern sie ändern. Ist eine KI konfiguriert, schätzt sie
die Preisstufe bei Wünschen gleich mit (beim Ergänzen der Zutaten im
Hintergrund). Damit greift das Budget schon beim Vorschlagen; die Eltern
prüfen die Schätzung bei der Freigabe. KI-Entwurf und Link-Import füllen die
Preisauswahl im Formular ebenfalls vor.

**Wünsche ohne Zutaten**

Kinder geben für einen Wunsch nur den Namen ein. Ist eine KI konfiguriert,
ergänzt das Backend direkt nach dem Speichern im Hintergrund Zutaten, Zeit und
Kategorie. Ohne KI bleibt der Wunsch leer und ist in der Rezeptliste als
„ohne Zutaten“ markiert. Die Eltern ergänzen ihn dann per KI, per Link oder von
Hand, bevor sie ihn in den Pool übernehmen.

**Rezept aus Link**

Die App liest die strukturierten Rezeptdaten (schema.org/Recipe), die fast
alle Rezeptseiten für Suchmaschinen einbetten. Die Zutatenzeilen zerlegt die
KI, ohne KI ein einfacher Parser. Der Link bleibt als „Quelle“ in der
Beschreibung stehen. Abgerufen werden nur öffentliche Adressen, keine Ziele im
Heimnetz.

## Konfiguration

Alle Einstellungen kommen aus Umgebungsvariablen. Die Vorlage ist
[`env.example`](env.example), alles ist optional:

| Variable | Standard | Bedeutung |
|---|---|---|
| `TZ` | `Europe/Berlin` | Zeitzone für „nächste Woche“ und „heute“ |
| `DATABASE_URL` | `sqlite:////data/essensplaner.db` | SQLAlchemy-URL |
| `COOKIE_SECURE` | `true` | Session-Cookie nur über HTTPS; lokal ohne TLS `false` |
| `SESSION_DAYS` | `90` | Gültigkeit einer Anmeldung |
| `LOGIN_MAX_FAILURES` / `LOGIN_LOCK_MINUTES` | `5` / `10` | Sperre nach falschen PINs |
| `AI_BASE_URL` | `https://api.openai.com/v1` | OpenAI-kompatibler Endpunkt |
| `AI_API_KEY` | leer | ohne Key keine KI, die App arbeitet rein manuell |
| `AI_MODEL` | `gpt-4o-mini` | Modellname |
| `BRING_EMAIL` / `BRING_PASSWORD` | leer | Bring!-Zugang; ohne ist der Export ausgeblendet |
| `BRING_LIST_NAME` | `Zuhause` | Name der Zielliste, wie in der Bring!-App |
| `EXPENSIVE_PER_WEEK` | `1` | teure Gerichte (€€€) pro Woche per Mehrheit |
| `SAME_RECIPE_PER_WEEK` | `1` | wie oft dasselbe Gericht pro Woche per Mehrheit (`0` = beliebig) |
| `CHILD_PROPOSALS_PER_WEEK` | `7` | Vorschläge je Kind und Woche (`0` = unbegrenzt) |

**KI-Endpunkte** (Structured Output per `response_format: json_schema`, bei
älteren Servern automatischer Rückfall auf `json_object`):

| Anbieter | `AI_BASE_URL` | `AI_MODEL` (Beispiel) |
|---|---|---|
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-3.5-flash-lite` |
| Ollama | `http://<host>:11434/v1` (Key beliebig, z. B. `ollama`) | `llama3.1` |
| LM Studio | `http://<host>:1234/v1` (Key beliebig) | geladenes Modell |

> **Bring!:** `bring-api` ist eine inoffizielle Bibliothek. Am besten ein
> eigenes Bring!-Konto für die App anlegen und die Familienliste damit teilen.

## Lokale Entwicklung

Voraussetzungen: [uv](https://docs.astral.sh/uv/) und Node.js 24.

```bash
# Backend (http://127.0.0.1:8000, API-Doku unter /api/docs)
cd backend
cp ../env.example .env          # COOKIE_SECURE=false setzen
echo 'DATABASE_URL=sqlite:///./data/essensplaner.db' >> .env
uv run uvicorn app.main:create_app --factory --reload

# Frontend mit Hot Reload (http://localhost:5173, /api wird an :8000 weitergeleitet)
cd frontend
npm ci
npm run dev
```

Beim ersten Aufruf erscheint die **Ersteinrichtung**. Dort legst du die
Familienmitglieder mit Rolle und 4-stelliger PIN an. Optional entstehen dabei
drei Beispielrezepte.

Tests und Build:

```bash
cd backend && uv run pytest
cd frontend && npm run lint && npm run build
```

App-Icons neu erzeugen (aus `frontend/public/logo.svg`): `npm run icons`.

## Docker

Lokal mit selbst gebautem Image:

```bash
cp env.example .env             # COOKIE_SECURE=false für http://localhost
docker compose -f docker-compose.local.yml up --build
```

Das [`Dockerfile`](Dockerfile) arbeitet mehrstufig:

1. Node baut das Frontend.
2. uv installiert die Python-Abhängigkeiten aus `uv.lock`.
3. Ein schlankes Python-Image läuft als Benutzer `10001` mit Healthcheck auf
   `/api/health`.

Alle Basis-Images sind per Digest gepinnt.

## Deployment im Homelab (`docker.example.com`)

[`docker-compose.yml`](docker-compose.yml) folgt diesen Regeln (siehe auch [`AGENTS.md`](AGENTS.md)):

- Image per Digest gepinnt
- absoluter Bind-Mount
- Secrets nur als `${VAR}`
- Netz `pangolin` (extern)

Arcane synchronisiert nur die Compose-Datei, deshalb muss das Image vorher in
einer Registry liegen. Das übernimmt GitHub Actions
([`.github/workflows/image.yml`](.github/workflows/image.yml)):

| Auslöser | Image-Tags | Push |
|---|---|---|
| Pull Request | – | nein, nur Tests und Build |
| Push auf `main` | `main`, `sha-<kurz>` | ja |
| Tag `v1.2.3` | `1.2.3`, `1.2`, `latest` | ja |

Versionen folgen [SemVer](https://semver.org/lang/de/) (`vMAJOR.MINOR.PATCH`).
Zusätzlich zeigt das bewegliche Git-Tag `latest` immer auf das höchste
Release-Tag ([`latest-tag.yml`](.github/workflows/latest-tag.yml), GitHub und
Gitea; Vorabversionen zählen nicht).

Ziele sind `ghcr.io/mrtea/essensplaner` (immer) und
`gitea.example.com/docker/essensplaner` (nur mit den Repository-Secrets
`GITEA_REGISTRY_USER` und `GITEA_REGISTRY_TOKEN`, Token-Scope
`write:package`). Vor jedem Build laufen pytest und der Frontend-Lint.

Release und Deployment:

```bash
# 1. Version taggen und an GitHub und Gitea pushen (origin pusht an beide)
git tag v0.2.0 && git push origin v0.2.0
# 2. Tag + Digest aus der Zusammenfassung des Workflow-Laufs übernehmen
#    oder abfragen und in docker-compose.yml eintragen
docker buildx imagetools inspect ghcr.io/mrtea/essensplaner:0.2.0
# 3. Einmalig: Datenverzeichnis auf dem VPS anlegen
install -d -o 10001 -g 10001 /opt/containers/essensplaner/data
```

Das GHCR-Paket ist privat. Arcane braucht dafür einmalig Zugangsdaten für
`ghcr.io` (GitHub-Token mit `read:packages`).

Manuell bauen geht weiterhin:

```bash
docker buildx build --platform linux/amd64 \
  -t ghcr.io/mrtea/essensplaner:dev --push .
```

Danach:

1. Arcane-Projekt `essensplaner` mit GitOps-Sync auf dieses Repo anlegen.
2. Die Variablen aus `env.example` in die Projekt-`.env` eintragen, Secrets
   zusätzlich in Vaultwarden ablegen.
3. Die Pangolin-Resource (Blueprint) `essensplaner.example.com` auf `essensplaner:8000` einrichten, ohne SSO.
4. Bring! bleibt zunächst aus: `BRING_EMAIL` und `BRING_PASSWORD` in der Projekt-`.env` nicht setzen.

**Pangolin-SSO:** Die App hat ein eigenes Login per Profil und PIN, mit Sperre
nach Fehlversuchen. Mit Pangolin-SSO davor müssen sich die Kinder zusätzlich
anmelden. Ohne SSO ist die App öffentlich erreichbar und nur durch die PINs
geschützt. Alternativ lässt sich der Zugriff per Pangolin-Regel auf das
Heimnetz beschränken.

**Backup:** Die einzige Datei mit Zustand ist
`/opt/containers/essensplaner/data/essensplaner.db` (SQLite im WAL-Modus). Sie
gehört in das bestehende Restic-Backup des VPS.

## Stage-Umgebung (`essensplaner.stage.example.com`)

Stage folgt `main` automatisch, die Produktion nur Versions-Tags:

```
PR auf GitHub mergen
  → image.yml baut ghcr.io/mrtea/essensplaner:main
  → Job "Stage aktualisieren" trägt den Digest per Bot-Commit in docker-compose.stage.yml ein
  → Commit nach Gitea gespiegelt → Gitea-Webhook → Arcane-Projekt essensplaner-stage
Release: Tag vX.Y.Z → Image X.Y.Z → PR für docker-compose.yml → Arcane-Projekt essensplaner
```

| | Stage | Produktion |
|---|---|---|
| Compose-Datei | [`docker-compose.stage.yml`](docker-compose.stage.yml) | [`docker-compose.yml`](docker-compose.yml) |
| Arcane-Projekt | `essensplaner-stage` | `essensplaner` |
| Container | `essensplaner-stage` | `essensplaner` |
| Daten | `/opt/containers/essensplaner-stage/data` | `/opt/containers/essensplaner/data` |
| Bring! | fest aus | aus der Projekt-`.env` |
| Zugang | Pangolin-SSO (Member, Vollzugriff) | öffentlich, nur Profil und PIN (Sperre nach Fehlversuchen) |

**Gitea-Spiegel:** Arcane synchronisiert wie bei allen Stacks aus
`gitea.example.com/Docker/essensplaner`. Weil PRs auf GitHub gemergt werden,
spiegelt [`.github/workflows/mirror.yml`](.github/workflows/mirror.yml) `main`
und die Tags nach Gitea. Den Bot-Commit des Stage-Updates pusht der Stage-Job
selbst, weil Pushes mit `GITHUB_TOKEN` keine Workflows auslösen. Beide brauchen
die Repository-Secrets `GITEA_MIRROR_USER` und `GITEA_MIRROR_TOKEN`
(Gitea-Token mit Scope `write:repository`).

**Einmalig einrichten:**

1. GitHub-Secrets `GITEA_MIRROR_USER` und `GITEA_MIRROR_TOKEN` setzen.
2. Auf dem VPS: `install -d -o 10001 -g 10001 /opt/containers/essensplaner-stage/data`
3. In Arcane (Environment `docker.example.com`): Projekt `essensplaner-stage` mit
   GitOps-Sync auf `Docker/essensplaner`, Branch `main`, Datei
   `docker-compose.stage.yml`; Webhook in Gitea eintragen (Branch-Filter `main`,
   Event `push`); Registry-Zugang für `ghcr.io` (GitHub-Token mit `read:packages`).
4. Projekt-`.env`: `AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL` (Bring! bleibt aus).
5. Pangolin-Resource `essensplaner-stage` im Repo `Docker/pangolin-blueprint`.

## Auf dem iPhone installieren (PWA)

1. Die App-Adresse in **Safari** öffnen (andere Browser bieten die Funktion
   unter iOS nicht immer an).
2. Unten auf **Teilen** tippen (Quadrat mit Pfeil nach oben).
3. **„Zum Home-Bildschirm“** wählen und mit **Hinzufügen** bestätigen.
4. Die App startet ab jetzt über das grüne Teller-Icon im Vollbild, wie eine
   normale App. Einmal mit Profil und PIN anmelden, dann bleibt die Anmeldung
   90 Tage bestehen.

Updates kommen automatisch: Beim nächsten Öffnen lädt der Service Worker die
neue Version.

## Projektstruktur

```
backend/app/
  main.py            App-Fabrik, Fehlerbehandlung, Auslieferung des Frontends
  config.py          Einstellungen aus Umgebungsvariablen
  models.py          Datenbanktabellen (SQLModel)
  schemas.py         API-Ein-/Ausgabemodelle
  api/               HTTP-Routen (auth, users, recipes, weeks, shopping) + presenters
  services/          Fachlogik: voting, planning, aggregation, units, auth,
                     limits, ai_provider, bring_service, offers (Andockpunkt Angebote)
backend/tests/       pytest (Ablauf einer Woche, Aggregation, KI-Provider)
frontend/src/
  api.ts             typisierter API-Client
  pages/             Setup, Login, Woche, Tag, Rezepte, Rezept, Einkauf, Familie
  components/ui.tsx  UI-Bausteine (Button, Sheet, PIN-Pad, Toasts)
```

Weiterentwicklung: siehe [ROADMAP.md](ROADMAP.md).
