"""
src/advisor/schema.py
Data models for the Draft Advisor's recommendations.
"""

from dataclasses import dataclass
from functools import cached_property
from typing import List, Optional
from pydantic import BaseModel


@dataclass
class ScoreTrace:
    """Display data for one pick. None means a step wasn't reached."""
    overall: float = 0.0
    estimated: bool = False
    global_mean: float = 0.0
    global_std: float = 0.0
    pair_rate: float = 0.0
    samples: Optional[int] = None
    used_rate: Optional[float] = None
    adjusted_points: float = 0.0
    pack_mean: float = 0.0
    pack_std: float = 0.0
    pack_fallback: bool = False
    z: float = 0.0
    pack: int = 0
    colors: str = ""
    fixing: int = 0
    pips: int = 0
    guessed_cost: bool = False
    basic: bool = False
    initial: Optional[float] = None
    deck_status: str = ""
    raw_deck_value: Optional[float] = None
    deck_value: Optional[float] = None
    deck_count: int = 0
    deck_mean: float = 0.0
    deck_spread: float = 0.0
    score_spread: float = 0.0
    deck_step: float = 0.0


class Recommendation(BaseModel):
    card_name: str
    contextual_score: float
    z_score: float
    wheel_chance: float  # 0.0 to 100.0 (Polynomial probability)
    reasoning: List[str]  # e.g. ["Uncastable (Double Pip)", "Wheels 80%"]
    is_elite: bool = False
    tags: List[str] = []
    set_code: str = ""
    archetype: str = "All Decks"
    base_points: float = 0.0
    pair_delta: float = 0.0
    lane_factor: float = 1.0
    power_bonus: float = 0.0
    cast_factor: float = 1.0
    deck_shift: float = 0.0
    role_factor: float = 1.0

    @cached_property
    def score_trace(self) -> ScoreTrace:
        # Like other cached properties, this is outside Pydantic's model
        # fields, equality comparisons and serialized recommendations.
        return ScoreTrace()
