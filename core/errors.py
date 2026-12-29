class ApiError(Exception):
    """An error the visitor should see. `fields` maps form fields to messages."""

    def __init__(self, status: int, message: str, fields: dict[str, str] | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.fields = fields
