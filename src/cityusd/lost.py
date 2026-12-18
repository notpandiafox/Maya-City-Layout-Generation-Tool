"""Which placements hang on lots, and the check that a layout still has those lots."""

from cityusd.model import LostLot


def on_lots(placements):
    """Unlocked placements with lots: they hang under lot frames and follow them."""
    return [p for p in placements if not p.locked and p.lot_ids]


def check_lots(layout, placements):
    """Raise LostLot naming every placement whose lots the layout no longer has."""
    present = {lot.id for lot in layout.lots}
    missing = (
        (p.name, tuple(i for i in p.lot_ids if i not in present)) for p in on_lots(placements)
    )
    lost = tuple((name, lot_ids) for name, lot_ids in missing if lot_ids)
    if lost:
        raise LostLot(lost)
