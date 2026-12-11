from typing import Literal

from django.db import transaction
from django.db.models import Max, QuerySet

from .models import OrderedModel

type Direction = Literal["up", "down"]


def next_position[M: OrderedModel](siblings: QuerySet[M]) -> int:
    highest: int | None = siblings.aggregate(highest=Max("position"))["highest"]
    return 0 if highest is None else highest + 1


def move[M: OrderedModel](item: M, siblings: QuerySet[M], direction: Direction) -> None:
    """Swaps the item with its nearest neighbour of the same archive status.

    The UI shows archived items only on request, so a move skips the ones of the other status.
    Positions are renumbered from 0, which also repairs duplicates.
    """
    with transaction.atomic():
        items = list(siblings.select_for_update().order_by("position", "pk"))
        same_status = [other for other in items if other.is_archived == item.is_archived]
        index = next(i for i, other in enumerate(same_status) if other.pk == item.pk)
        neighbour = index - 1 if direction == "up" else index + 1
        if not 0 <= neighbour < len(same_status):
            return
        first = next(i for i, other in enumerate(items) if other.pk == item.pk)
        second = next(i for i, other in enumerate(items) if other.pk == same_status[neighbour].pk)
        items[first], items[second] = items[second], items[first]
        for position, other in enumerate(items):
            if other.position != position:
                other.position = position
                other.save(update_fields=["position", "updated_at"])
