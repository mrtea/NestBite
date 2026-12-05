"""Rezept-Pool und Essenswünsche."""

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from sqlmodel import col, or_, select

from ..deps import DB, AI, CurrentUser, Importer, Parent
from ..models import Category, Recipe, RecipeIngredient, RecipeStatus, Role, utcnow
from ..schemas import AIDraftIn, ImportUrlIn, RecipeIn, RecipeOut, RecipeSummary
from ..services.ai_provider import RecipeDraft
from ..services.recipe_fill import autofill_recipe
from .presenters import ingredient_counts, recipe_out, recipe_summary

router = APIRouter(prefix="/recipes", tags=["recipes"])


def _get(session, recipe_id: int) -> Recipe:
    recipe = session.get(Recipe, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Rezept nicht gefunden.")
    return recipe


def _check_categories(session, body: RecipeIn) -> None:
    valid = {c.key for c in session.exec(select(Category)).all()}
    keys = {body.category_key} | {i.category_key for i in body.ingredients}
    unknown = {k for k in keys if k is not None and k not in valid}
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unbekannte Kategorie: {', '.join(unknown)}")


def _apply(session, recipe: Recipe, body: RecipeIn, user) -> None:
    recipe.title = body.title.strip()
    if body.price_level is not None and user.role == Role.PARENT:
        recipe.price_level = body.price_level
    recipe.description = body.description.strip()
    recipe.prep_minutes = body.prep_minutes
    recipe.category_key = body.category_key
    recipe.source = body.source
    recipe.updated_at = utcnow()
    session.add(recipe)
    session.flush()
    for old in session.exec(
        select(RecipeIngredient).where(RecipeIngredient.recipe_id == recipe.id)
    ).all():
        session.delete(old)
    for pos, ing in enumerate(body.ingredients):
        session.add(
            RecipeIngredient(
                recipe_id=recipe.id,
                name=ing.name.strip(),
                quantity=ing.quantity,
                unit=ing.unit.strip(),
                category_key=ing.category_key,
                position=pos,
            )
        )


@router.get("", response_model=list[RecipeSummary])
def list_recipes(
    session: DB, _: CurrentUser, status: RecipeStatus | None = None, q: str | None = None
):
    stmt = select(Recipe)
    if status:
        stmt = stmt.where(Recipe.status == status)
    else:
        stmt = stmt.where(Recipe.status != RecipeStatus.ARCHIVED)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(col(Recipe.title).ilike(pattern), col(Recipe.description).ilike(pattern)))
    recipes = session.exec(stmt.order_by(col(Recipe.title))).all()
    counts = ingredient_counts(session, [r.id for r in recipes])
    return [recipe_summary(r, counts.get(r.id, 0)) for r in recipes]


@router.get("/{recipe_id}", response_model=RecipeOut)
def get_recipe(recipe_id: int, session: DB, _: CurrentUser):
    return recipe_out(session, _get(session, recipe_id))


@router.post("", response_model=RecipeOut, status_code=201)
def create_recipe(
    body: RecipeIn,
    session: DB,
    user: CurrentUser,
    ai: AI,
    request: Request,
    background: BackgroundTasks,
):
    """Eltern legen direkt im Pool an, Kinder reichen einen Wunsch ein.

    Ohne Zutaten ergänzt die KI (falls konfiguriert) das Rezept nach der
    Antwort im Hintergrund, damit niemand auf sie warten muss."""
    _check_categories(session, body)
    recipe = Recipe(
        title=body.title,
        status=RecipeStatus.ACTIVE if user.role == Role.PARENT else RecipeStatus.WISH,
        created_by=user.id,
    )
    _apply(session, recipe, body, user)
    session.commit()
    if not body.ingredients and ai.available:
        background.add_task(
            autofill_recipe, request.app.state.engine, ai, recipe.id, recipe.title
        )
    return recipe_out(session, recipe)


@router.put("/{recipe_id}", response_model=RecipeOut)
def update_recipe(recipe_id: int, body: RecipeIn, session: DB, user: CurrentUser):
    recipe = _get(session, recipe_id)
    if user.role != Role.PARENT and not (
        recipe.status == RecipeStatus.WISH and recipe.created_by == user.id
    ):
        raise HTTPException(status_code=403, detail="Nur eigene Wünsche können bearbeitet werden.")
    _check_categories(session, body)
    _apply(session, recipe, body, user)
    session.commit()
    return recipe_out(session, recipe)


def _set_status(session, recipe_id: int, status: RecipeStatus) -> RecipeOut:
    recipe = _get(session, recipe_id)
    recipe.status = status
    recipe.updated_at = utcnow()
    session.add(recipe)
    session.commit()
    return recipe_out(session, recipe)


@router.post("/{recipe_id}/activate", response_model=RecipeOut)
def activate_recipe(recipe_id: int, session: DB, _: Parent):
    """Wunsch in den Pool übernehmen bzw. archiviertes Rezept wiederherstellen."""
    return _set_status(session, recipe_id, RecipeStatus.ACTIVE)


@router.post("/{recipe_id}/archive", response_model=RecipeOut)
def archive_recipe(recipe_id: int, session: DB, _: Parent):
    """Archivieren statt Löschen: vergangene Wochenpläne bleiben vollständig."""
    return _set_status(session, recipe_id, RecipeStatus.ARCHIVED)


@router.post("/ai-draft", response_model=RecipeDraft)
async def ai_draft(body: AIDraftIn, ai: AI, _: CurrentUser):
    """KI-Entwurf (Zeit, Zutaten für 4 Personen). Wird nicht gespeichert:
    Die UI zeigt ihn zum Prüfen an und speichert dann über POST /recipes."""
    return await ai.draft_recipe(body.wish)


@router.post("/import-url", response_model=RecipeDraft)
async def import_url(body: ImportUrlIn, ai: AI, importer: Importer, _: Parent):
    """Rezept von einer Webseite übernehmen (schema.org/Recipe), Mengen für
    4 Personen. Wird wie der KI-Entwurf nicht gespeichert."""
    return await importer.import_recipe(body.url, ai)
