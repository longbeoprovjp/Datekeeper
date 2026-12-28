"""Small shared helpers (app/util.py) and the food list the photo recogniser picks from (app/food_words.py)."""
from datetime import date, datetime

import pytest
from fastapi import HTTPException

from app.food_words import FOODS, TEMPLATES
from app.util import HEX_RE, IMAGE_TYPES, _day, _iso, _norm


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Mẹ", "me"),
        ("Đậu", "dau"),
        (None, ""),
    ],
)
def test_norm(value, expected):
    assert _norm(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (datetime(2024, 1, 2, 3, 4, 5), "2024-01-02T03:04:05"),
        (date(2024, 1, 2), "2024-01-02"),
        (None, None),
        ("2024-01-02", None),
    ],
)
def test_iso(value, expected):
    assert _iso(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2024-01-02", date(2024, 1, 2)),
        ("2024-01-02T03:04:05", date(2024, 1, 2)),
    ],
)
def test_day_parses_iso_dates(value, expected):
    assert _day(value) == expected


@pytest.mark.parametrize("value", ["garbage", None])
def test_day_rejects_bad_dates(value):
    with pytest.raises(HTTPException) as exc_info:
        _day(value)

    assert exc_info.value.status_code == 400


def test_hex_re_fullmatches_six_digit_colors():
    assert HEX_RE.fullmatch("#a1B2c3")
    assert HEX_RE.fullmatch("#abc") is None


def test_image_types_entries_are_extension_and_bytes():
    assert all(
        isinstance(entry, tuple)
        and len(entry) == 2
        and isinstance(entry[0], str)
        and isinstance(entry[1], bytes)
        for entry in IMAGE_TYPES.values()
    )


def test_foods_have_valid_unique_names_and_types():
    # No case-insensitive duplicate names found.
    allowed_types = {
        "Produce",
        "Bakery",
        "Dairy",
        "Meat & fish",
        "Leftovers",
        "Pantry",
        "Drinks",
        "Frozen",
    }

    assert all(
        isinstance(food, tuple)
        and len(food) == 3
        and all(isinstance(value, str) for value in food)
        and food[0]
        and food[0] == food[0].strip()
        for food in FOODS
    )

    names = [food[0].casefold() for food in FOODS]
    assert len(names) == len(set(names))
    assert {food[1] for food in FOODS} == allowed_types


def test_templates_each_have_exactly_one_placeholder():
    assert all(template.count("{}") == 1 for template in TEMPLATES)
