# Roadmap

## Stand 0.1 (MVP)

- Profil + PIN-Login, Rollen Eltern/Kinder, Ersteinrichtung in der App
- Wochenplan Folgewoche, Vorschläge, Abstimmung (👍/⭐), Patt-Erkennung,
  Eltern-Veto und -Entscheidung, Tagesnotizen (z. B. Homeoffice)
- Rezept-Pool mit Wünschen, KI-Entwurf über OpenAI-kompatible API
- Wünsche nur mit Namen; Zutaten ergänzt die KI im Hintergrund
- Rezept-Import aus Link (schema.org/Recipe, Umrechnung auf 4 Personen)
- Image-Build in GitHub Actions (GHCR, optional Gitea-Registry), da der
  Gitea-Runner Jobs keinen Docker-Socket gibt
- Einkaufsliste: Aggregation mit Einheiten-Normalisierung, Gruppierung nach
  Supermarkt-Bereich, Vorrat abhaken, Export nach Bring!
- PWA für iOS (Home-Bildschirm, Vollbild, Offline-App-Hülle)

## Stand 0.4 (Bestelltage)

- Bestelltag statt Kochen, Anbieter-Abstimmung, Einzelbestellungen mit
  Sammelübersicht, Speisekarten-Import (schema.org/Menu, KI-Fallback)

## Meilenstein 1: Regionale Supermarkt-Angebote

**Ziel:** Zur fixierten Einkaufsliste zeigt die App die aktuellen Angebote
der Märkte in der Nähe. Optional schlägt sie vor, welcher Markt für die Woche
am günstigsten ist, oder empfiehlt Gerichte, deren Zutaten gerade im Angebot
sind.

### Architektur

```
                 ┌──────────────────────────┐
  Prospekt-API / │  OfferSource (Adapter)   │  je Quelle ein Adapter:
  Feed / Scraper │  - fetch(week, region)   │  z. B. Marktguru-ähnliche API,
  ──────────────▶│  - normalisiert Produkt, │  Händler-Feeds (REWE, Lidl,
                 │    Preis, Einheit        │  Aldi …), manueller CSV-Import
                 └────────────┬─────────────┘
                              │ Offer (store, product, price_cents,
                              │        unit_price, valid_from/to, ean?)
                 ┌────────────▼─────────────┐
                 │  offer_cache (SQLite)    │  Tabelle offer + offer_import_run,
                 │  wöchentlicher Import    │  Import per Hintergrund-Job (z. B.
                 └────────────┬─────────────┘  APScheduler, Mo 06:00)
                              │
                 ┌────────────▼─────────────┐
                 │  OfferMatcher            │  Zutat -> Angebot:
                 │  - name_key + Synonyme   │  1. exakter Normalname/Synonymtabelle
                 │  - Kategorie als Filter  │  2. Fuzzy-Match (rapidfuzz)
                 │  - optional KI-Abgleich  │  3. optional KI (gleicher AIProvider)
                 └────────────┬─────────────┘
                              │
                 ┌────────────▼─────────────┐
                 │  ShoppingOptimizer       │  - Kosten je Markt für die Liste
                 │                          │  - Mengen auf Packungsgrößen runden
                 │                          │  - "Angebots-Tipp" pro Eintrag
                 └──────────────────────────┘
```

### Andockpunkte im bestehenden Code

| Stelle | Heute | Erweiterung |
|---|---|---|
| `services/offers/__init__.py` | `OfferProvider`-Protocol, `Offer`-Datenklasse, `NoOffers` | Implementierung `CachedOfferProvider` über `offer_cache` |
| `category`-Tabelle | Schlüssel, Label, Reihenfolge | Mapping Kategorie -> Händler-Kategorie, Gang-Reihenfolge je Markt (`store_category_order`) |
| `services/units.py` | Basiseinheiten g/ml/Stk | Grundpreis-Berechnung (€/kg, €/l) für den Preisvergleich |
| `shopping_item` | Menge, Einheit, Kategorie | neue Spalten `offer_id`, `preferred_store`; Anzeige des Angebots in der UI |
| `GET /api/weeks/{id}/shopping` | gruppierte Liste | optional `?store=` und Feld `offers[]` je Eintrag |
| Bring!-Export | Spezifikation = Menge | Spezifikation um Angebot ergänzen, z. B. `1 kg · REWE 1,99 €` |

### Neue Datenmodelle

```
store            id, name, chain, address, distance_km, active
offer            id, store_id, source, product, brand, price_cents,
                 quantity, unit, unit_price_cents, valid_from, valid_to,
                 category_key, ean, raw_json
offer_import_run id, source, started_at, finished_at, ok, count, error
ingredient_alias id, name_key, alias        # Synonyme ("Hackfleisch" ~ "Rinderhack")
```

### Neue Konfiguration

`OFFERS_SOURCES` (Liste der Adapter), `OFFERS_POSTCODE`, `OFFERS_RADIUS_KM`
und `OFFERS_STORES` (Filter auf bevorzugte Märkte). Ohne Konfiguration bleibt
`NoOffers` aktiv, es gilt also dieselbe Graceful Degradation wie bei der KI.

### Offene Fragen vor der Umsetzung

- Welche Quelle ist rechtlich und technisch nutzbar? Offizielle Händler-APIs
  sind selten. Prospekt-Aggregatoren haben Nutzungsbedingungen, die vorher
  geprüft werden müssen.
- Wie gut trifft die Zuordnung „Zutat → Produkt“? Vor dem UI-Ausbau die
  Trefferquote mit echten Wochenlisten messen.

## Weitere Ideen (ohne festen Zeitplan)

- Alembic-Migrationen. Bisher legt `create_all` nur neue Tabellen an;
  Spaltenänderungen brauchen ab der ersten produktiven Version Migrationen.
- Erinnerung am Abend (Mattermost/Push), wenn für die Folgewoche noch Tage
  offen sind.
- „Heute Abend“-Widget bzw. Kurzbefehl für iOS.
- Portionen pro Tag anpassen (Gäste), skaliert die Zutatenmengen.
- Zubereitungsschritte beim Link-Import mit übernehmen (eigenes Feld).
