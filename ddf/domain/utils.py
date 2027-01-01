from datetime import UTC, datetime

from .models import Entity
from .types import UNSET


def apply_changes[EntityT: Entity](entity: EntityT, **changes) -> EntityT:
    """
    Применяет переданные изменения к сущности.

    Значения ``None`` игнорируются.

    Если хотя бы одно значение изменилось, ``updated_at``
    сущности обновляется.

    Raises:
        AttributeError: Если у сущности отсутствует указанный атрибут.
    """

    changed = False

    for field_name, value in changes.items():
        if value is None:
            continue

        current = getattr(entity, field_name)
        if current == value:
            continue

        setattr(entity, field_name, value)
        changed = True

    if changed:
        entity.updated_at = datetime.now(UTC)

    return entity


def apply_patch(entity: Entity, /, *, now: datetime, **changes: object) -> bool:
    """
    Применяет частичные изменения к сущности.

    Если значение поля равно ``UNSET``, оно игнорируется (поле не меняется).
    Значение ``None`` считается явным обновлением и записывается в атрибут.

    Если хотя бы одно значение изменилось, ``updated_at``
    сущности обновляется на ``now``.

    Returns:
        ``True``, если хотя бы один атрибут был изменён, иначе ``False``.

    Raises:
        AttributeError: Если у сущности отсутствует указанный атрибут.
    """

    changed = False

    for name, value in changes.items():
        if value is UNSET:
            continue

        if getattr(entity, name) == value:
            continue

        setattr(entity, name, value)
        changed = True

    if changed:
        entity.updated_at = now

    return changed


__all__ = ["apply_changes", "apply_patch"]
