"""Job classification from title and department only.

Descriptions are deliberately ignored. Employer boilerplate repeats phrases
such as "data center" or "hardware" in every posting, so matching on the
description puts every role, including legal and payroll, in one category.
"""
from __future__ import annotations

from functools import lru_cache
import re

import pandas as pd

import config


@lru_cache(maxsize=None)
def _pattern(terms: tuple[str, ...]) -> re.Pattern:
    # Anchor at the start of a word: "recruit" matches "Recruiter",
    # but "ray" does not match "array".
    joined = "|".join(re.escape(term.lower()) for term in terms)
    return re.compile(rf"\b(?:{joined})")


def matches_any(text: str, terms) -> bool:
    return bool(_pattern(tuple(terms)).search((text or "").lower()))


@lru_cache(maxsize=None)
def categorize(title: str, departments: str = "") -> str:
    """Use the title first, then fall back to the department name."""
    for text in (title, departments):
        for category, terms in config.CATEGORY_RULES.items():
            if matches_any(text, terms):
                return category
    return "Other"


def reclassify(frame: pd.DataFrame) -> pd.DataFrame:
    """Recompute categories so stored snapshots always use current rules."""
    if frame.empty:
        return frame
    out = frame.copy()
    out["category"] = [
        categorize(title, departments)
        for title, departments in zip(
            out["title"].fillna(""), out["departments"].fillna("")
        )
    ]
    return out
