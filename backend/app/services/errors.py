class AppError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


class FormulaError(AppError):
    pass


class ExplosionError(AppError):
    pass


class ImportErrorCode(AppError):
    pass