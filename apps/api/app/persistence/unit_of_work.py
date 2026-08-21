"""Transport- and adapter-neutral transaction boundary."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol


class UnitOfWork(Protocol):
    """Minimum transaction lifecycle required by an application operation."""

    def commit(self) -> None: ...

    def rollback(self) -> None: ...

    def close(self) -> None: ...


class UnitOfWorkFactory(Protocol):
    """Create one isolated unit of work for one transaction scope."""

    def __call__(self) -> UnitOfWork: ...


@contextmanager
def unit_of_work_scope(factory: UnitOfWorkFactory) -> Iterator[UnitOfWork]:
    """Commit once on success and otherwise roll back without hiding the cause."""
    unit_of_work = factory()
    try:
        yield unit_of_work
        unit_of_work.commit()
    except BaseException as error:
        try:
            unit_of_work.rollback()
        except BaseException:
            BaseException.add_note(error, "AFOS persistence rollback also failed")
        try:
            unit_of_work.close()
        except BaseException:
            BaseException.add_note(error, "AFOS persistence close also failed")
        raise
    else:
        unit_of_work.close()
