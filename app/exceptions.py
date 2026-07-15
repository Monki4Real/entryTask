class PaymentServiceError(Exception):
    """Базовое исключение"""

    pass


class ConflictError(PaymentServiceError):
    """Конфликт (409)"""

    pass


class ValidationError(PaymentServiceError):
    """Ошибка валидации (400)"""

    pass


class InvalidStateError(PaymentServiceError):
    """Некорректный переход состояния (400)"""

    pass


class ProviderError(PaymentServiceError):
    """Ошибка при обращении к провайдеру"""

    pass
