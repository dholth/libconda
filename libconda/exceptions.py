class InvalidSpec(ValueError):
    pass


class InvalidVersionSpec(InvalidSpec):
    def __init__(self, spec: str, details: str):
        super().__init__(f"Invalid version '{spec}': {details}")
        self.spec = spec
        self.details = details


class InvalidMatchSpec(InvalidSpec):
    def __init__(self, spec: str, details: str | Exception | None = None):
        if details is None:
            message = f"Invalid match spec: {spec}"
        else:
            message = f"Invalid match spec '{spec}': {details}"
        super().__init__(message)
        self.spec = spec
        self.details = details
