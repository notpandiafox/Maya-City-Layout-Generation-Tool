"""The plain data cityusd writes from, so most of it needs no Maya."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Placement:
    """One artist's asset in the city, as the Maya tool stores it (Maya tool spec req 17)."""

    name: str  # becomes the prim name, made valid and unique
    asset: str  # path to the asset's USD file
    translate: tuple[float, float, float]  # world position
    rotate_y: float  # world turn about Y, in degrees
    lot_ids: tuple[str, ...] = ()  # empty for a free placement
    locked: bool = True
    source: str = ""  # the Maya node it came from
