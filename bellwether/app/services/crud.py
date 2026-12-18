"""Generic CRUD used by the administration section. Delete is LOGICAL (deleted_at is set)."""
import logging
from typing import Any, Generic, Sequence, TypeVar

from sqlalchemy.exc import IntegrityError

from ..events import EntityChanged, EventBus
from ..repositories import GenericRepository
from .errors import NotFound, ValidationFailed

logger = logging.getLogger(__name__)
T = TypeVar("T")


class CrudService(Generic[T]):
    def __init__(self, repo: GenericRepository[T], entity_name: str, bus: EventBus, order_by=None) -> None:
        self.repo = repo
        self.entity_name = entity_name
        self.bus = bus
        self.order_by = order_by

    def list(self, page: int = 1, page_size: int = 20, trash: bool = False) -> tuple[int, Sequence[T]]:
        total = self.repo.count(only_deleted=trash)
        rows = self.repo.list(only_deleted=trash, limit=page_size, offset=(max(page, 1) - 1) * page_size,
                              order_by=self.order_by)
        return total, rows

    def get(self, entity_id: int, include_deleted: bool = False) -> T:
        entity = self.repo.get(entity_id, include_deleted=include_deleted)
        if entity is None:
            raise NotFound(f"{self.entity_name} #{entity_id} was not found.")
        return entity

    def create(self, data: dict[str, Any]) -> T:
        entity = self.repo.model(**data)
        return self._save(lambda: self.repo.add(entity), entity, "created")

    def update(self, entity_id: int, data: dict[str, Any]) -> T:
        entity = self.get(entity_id)

        def apply():
            for key, value in data.items():
                setattr(entity, key, value)
            self.repo.db.flush()

        return self._save(apply, entity, "updated")

    def delete(self, entity_id: int) -> None:
        entity = self.get(entity_id)
        self.repo.soft_delete(entity)
        self.repo.commit()
        logger.info("%s #%s soft-deleted", self.entity_name, entity_id)
        self.bus.publish(EntityChanged(self.entity_name, entity_id, "deleted"))

    def restore(self, entity_id: int) -> T:
        entity = self.get(entity_id, include_deleted=True)
        self.repo.restore(entity)
        self.repo.commit()
        self.bus.publish(EntityChanged(self.entity_name, entity_id, "restored"))
        return entity

    def _save(self, action, entity: T, verb: str) -> T:
        try:
            action()
            self.repo.commit()
        except IntegrityError as exc:
            self.repo.rollback()
            logger.warning("%s %s rejected: %s", self.entity_name, verb, exc.orig)
            raise ValidationFailed(
                "Saving failed: a record with the same unique value already exists, "
                "or a required reference is missing."
            ) from exc
        self.bus.publish(EntityChanged(self.entity_name, entity.id, verb))
        return entity
