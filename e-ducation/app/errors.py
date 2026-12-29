class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def require(condition, message, status=400):
    if not condition:
        raise ApiError(message, status)
