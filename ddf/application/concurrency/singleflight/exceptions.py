class SingleFlightError(Exception):
    """Ошибка координации совместного выполнения."""


class SingleFlightTimeoutError(SingleFlightError):
    """Истекло время выполнения или ожидания результата."""


class SingleFlightFailedError(SingleFlightError):
    """Общая операция завершилась ошибкой на другом исполнителе."""


class SingleFlightLeaseLostError(SingleFlightError):
    """Исполнитель потерял право публикации результата."""
