"""Stammdaten: Supermarkt-Kategorien und optionale Beispielrezepte."""

from sqlmodel import Session, select

from .models import Category, Recipe, RecipeIngredient, RecipeStatus

# Reihenfolge = typischer Weg durch den Supermarkt
CATEGORIES: list[tuple[str, str]] = [
    ("obst_gemuese", "Obst & Gemüse"),
    ("backwaren", "Backwaren"),
    ("fleisch_fisch", "Fleisch & Fisch"),
    ("kuehlregal", "Kühlregal"),
    ("trockensortiment", "Trockensortiment"),
    ("konserven", "Konserven & Gläser"),
    ("gewuerze", "Gewürze & Backzutaten"),
    ("tiefkuehl", "Tiefkühl"),
    ("getraenke", "Getränke"),
    ("drogerie", "Drogerie & Haushalt"),
    ("sonstiges", "Sonstiges"),
]
CATEGORY_KEYS = {key for key, _ in CATEGORIES}
DEFAULT_CATEGORY = "sonstiges"


def seed_categories(session: Session) -> None:
    existing = {c.key for c in session.exec(select(Category)).all()}
    for order, (key, label) in enumerate(CATEGORIES):
        if key not in existing:
            session.add(Category(key=key, label=label, sort_order=order * 10))


# (Titel, Minuten, Kategorie, [(Zutat, Menge, Einheit, Kategorie)])
EXAMPLE_RECIPES = [
    (
        "Spaghetti Bolognese",
        40,
        "trockensortiment",
        [
            ("Spaghetti", 500, "g", "trockensortiment"),
            ("Rinderhackfleisch", 500, "g", "fleisch_fisch"),
            ("Passierte Tomaten", 700, "g", "konserven"),
            ("Zwiebel", 1, "Stk", "obst_gemuese"),
            ("Karotte", 2, "Stk", "obst_gemuese"),
            ("Parmesan", 60, "g", "kuehlregal"),
        ],
    ),
    (
        "Pfannkuchen mit Apfelmus",
        30,
        "trockensortiment",
        [
            ("Weizenmehl", 300, "g", "trockensortiment"),
            ("Milch", 500, "ml", "kuehlregal"),
            ("Eier", 4, "Stk", "kuehlregal"),
            ("Apfelmus", 720, "ml", "konserven"),
            ("Zucker", 2, "EL", "gewuerze"),
        ],
    ),
    (
        "Schnelle Gemüsepfanne mit Reis",
        25,
        "obst_gemuese",
        [
            ("Basmatireis", 300, "g", "trockensortiment"),
            ("Paprika", 2, "Stk", "obst_gemuese"),
            ("Zucchini", 1, "Stk", "obst_gemuese"),
            ("Brokkoli", 1, "Stk", "obst_gemuese"),
            ("Sojasauce", 4, "EL", "konserven"),
        ],
    ),
]


def seed_example_recipes(session: Session) -> int:
    """Legt Beispielrezepte an, falls der Pool leer ist. Gibt die Anzahl zurück."""
    if session.exec(select(Recipe).limit(1)).first():
        return 0
    for title, minutes, cat, ingredients in EXAMPLE_RECIPES:
        recipe = Recipe(
            title=title, prep_minutes=minutes, category_key=cat, status=RecipeStatus.ACTIVE
        )
        session.add(recipe)
        session.flush()
        for pos, (name, qty, unit, icat) in enumerate(ingredients):
            session.add(
                RecipeIngredient(
                    recipe_id=recipe.id,
                    name=name,
                    quantity=qty,
                    unit=unit,
                    category_key=icat,
                    position=pos,
                )
            )
    return len(EXAMPLE_RECIPES)
