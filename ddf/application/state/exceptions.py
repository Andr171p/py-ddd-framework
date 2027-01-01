from http import HTTPStatus

from ddf.application.exceptions import AlreadyExistsError, ApplicationError, NotFoundError


class StateAlreadyExistsError(AlreadyExistsError):
    """Состояние уже существует."""


class StateNotFoundError(NotFoundError):
    """Состояние отсутствует или истекло."""


class StateConflictError(ApplicationError):
    """Состояние изменилось после чтения."""

    error_code = "state_conflict"
    status_code = HTTPStatus.CONFLICT
