# AGENTS.md

Konventionen für alle Agenten und Mitwirkenden an diesem Repo. Für Menschen
gibt [`README.md`](README.md) den Überblick, hier steht, wie gearbeitet wird.

## Sprache und Rückfragen

- Kommunikation, Commit-Nachrichten, PR-Texte, Doku und Kommentare auf Deutsch.
- Bei Unklarheit nachfragen statt raten. Nichts erfinden, was sich nicht im
  Repo prüfen lässt.

## Arbeitsweise

- Nur über Feature-Branches und Pull Requests arbeiten, nie direkt auf `main`
  pushen. `main` ist mangels GitHub Pro technisch nicht geschützt, das ist
  reine Disziplin. (Ausnahme: der Bot-Commit „Stage: …“ aus `image.yml`.)
- Das Repo ist privat und bleibt es vorerst.
- Vor dem PR die Tests laufen lassen (siehe unten). Schlägt etwas fehl, nicht
  überspringen oder abschalten, sondern beheben.
- Commits nur mit `221588+mrtea@users.noreply.github.com` als Autor-Adresse (`git config user.email 221588+mrtea@users.noreply.github.com`);
  keine Firmen- oder weiteren privaten Adressen.
- Keine Secrets einchecken. Konfiguration nur über Umgebungsvariablen
  (Vorlage: `env.example`); in Compose-Dateien Secrets nur als `${VAR}`.
  Gitleaks prüft jeden PR.

## Struktur

- `backend/`: Python 3.13, FastAPI, SQLModel, SQLite. Abhängigkeiten über `uv`
  (`pyproject.toml`, `uv.lock`). Code in `backend/app/`, Tests in `backend/tests/`.
- `frontend/`: React 19, Vite, Tailwind CSS 4, PWA. Code in `frontend/src/`.
- `Dockerfile`: ein Container, FastAPI liefert API (`/api`) und das gebaute Frontend.
- `docker-compose.yml` (Produktion), `docker-compose.stage.yml` (Stage),
  `docker-compose.local.yml` (lokal).
- `ROADMAP.md`: geplante Meilensteine.

## Tests und Checks

```bash
cd backend && uv run pytest
cd frontend && npm ci && npm run lint && npm run build
```

Dieselben Prüfungen laufen in GitHub Actions (`image.yml`: pytest und
Frontend-Lint; Build des Images im PR ohne Push).

## Versionierung und Release

- [SemVer](https://semver.org/lang/de/): `MAJOR.MINOR.PATCH`.
- Bei neuen Features die Minor-Version der App erhöhen, bei reinen Fixes die
  Patch-Version. Die Version steht an drei Stellen und muss gleich bleiben:
  `backend/pyproject.toml`, `frontend/package.json` und `frontend/package-lock.json`
  (zweimal, oben und unter `packages."".version`).
- **Release-Tags `vX.Y.Z` setzt der Maintainer nach dem Merge.** Agenten setzen keine
  Release-Tags und pushen sie nicht.
- Ein Tag `vX.Y.Z` löst aus:
  - `image.yml`: Image-Tags `X.Y.Z`, `X.Y` und `latest` auf `ghcr.io/mrtea/essensplaner`
    (und, mit Secrets, in der Gitea-Registry),
  - `latest-tag.yml`: verschiebt das Git-Tag `latest` auf das höchste Release-Tag,
  - `mirror.yml`: spiegelt `main` und die Tags nach Gitea.
- Nach dem Release den Image-Pin in `docker-compose.yml` nachziehen: Tag und
  Digest aus der Zusammenfassung des Tag-Laufs übernehmen, also
  `image: ghcr.io/mrtea/essensplaner:X.Y.Z@sha256:…`. Das passiert in einem
  eigenen PR nach dem Release, weil der Digest erst dann existiert.
- `docker-compose.stage.yml` pflegt der Bot (`image.yml`, Job „Stage aktualisieren“)
  per Commit nach jedem Push auf `main`. Nicht von Hand ändern.

## CI, Security und Gitea

- Gitea ist nur ein Spiegel (Deployment per Arcane). CI und Security laufen
  ausschließlich auf GitHub: Tests und Image-Build (`image.yml`),
  Secret-Scan mit Gitleaks (`secret-scan.yml`) und Dependabot
  (`.github/dependabot.yml`). CodeQL und Push Protection sind nicht gewünscht.
- Actions sind per Commit-SHA gepinnt (Kommentar = Version), Basis-Images per
  Digest. Beim Ändern von Workflows und Dockerfile dabei bleiben.
- Compose-Dateien: Image per Digest gepinnt, absoluter Bind-Mount, Secrets nur
  als `${VAR}`, externes Netz `pangolin`.
