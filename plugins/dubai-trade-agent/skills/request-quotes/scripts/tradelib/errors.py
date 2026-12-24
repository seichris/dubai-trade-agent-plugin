"""Errors the command line reports as structured JSON."""


class TradeError(Exception):
    """The request was refused and nothing was saved."""

    exit_code = 2

    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class NeedsConfirmation(TradeError):
    """The owner has to confirm something before this can be saved."""

    exit_code = 3
