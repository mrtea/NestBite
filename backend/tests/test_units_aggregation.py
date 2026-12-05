from app.services.aggregation import IngredientLine, aggregate
from app.services.units import format_quantity, normalize_unit


def line(name, qty, unit, src="A", cat="trockensortiment"):
    return IngredientLine(name=name, quantity=qty, unit=unit, category_key=cat, source=src)


def test_normalize_units():
    assert normalize_unit("kg", 1.5) == ("g", 1500)
    assert normalize_unit("L", 0.5) == ("ml", 500)
    assert normalize_unit("", 3) == ("Stk", 3)
    assert normalize_unit("Stück", 2) == ("Stk", 2)
    assert normalize_unit("Handvoll", 1) == ("Handvoll", 1)
    assert normalize_unit("g", None) == ("g", None)


def test_same_ingredient_is_summed():
    result = aggregate([line("Nudeln", 500, "g", "A"), line("nudeln ", 0.5, "kg", "B")])
    assert len(result) == 1
    assert result[0].quantity == 1000
    assert result[0].unit == "g"
    assert result[0].sources == ["A", "B"]


def test_different_units_stay_separate():
    result = aggregate([line("Zwiebel", 2, "Stk"), line("Zwiebel", 1, "EL")])
    assert len(result) == 2


def test_without_quantity_listed_once():
    result = aggregate([line("Salz", None, "", "A"), line("Salz", None, "", "B")])
    assert len(result) == 1 and result[0].quantity is None


def test_format_quantity():
    assert format_quantity(1000, "g") == "1 kg"
    assert format_quantity(1500, "ml") == "1,5 l"
    assert format_quantity(750, "g") == "750 g"
    assert format_quantity(3, "Stk") == "3 Stk"
    assert format_quantity(None, "") == ""
