"""Internal storage outcomes; subclasses preserve existing ValueError handling."""


class BatchConflict(ValueError):
    pass


class BatchNotFound(ValueError):
    pass
