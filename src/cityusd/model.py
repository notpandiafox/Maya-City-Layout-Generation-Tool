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


class LostLot(ValueError):
    """A layout without some of the lots unlocked placements hang on (USD spec rule 17).
    Written anyway, USD would drop those placements without a word."""

    def __init__(self, lost):
        self.lost = lost  # ((placement name, (lost lot id, ...)), ...)
        lines = "\n".join(f"  {name}: {', '.join(lot_ids)}" for name, lot_ids in lost)
        super().__init__(
            "These placements would lose their lots, so nothing was written. Lock or remove "
            f"them, or undo the change:\n{lines}"
        )
