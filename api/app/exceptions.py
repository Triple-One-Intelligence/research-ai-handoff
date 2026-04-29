# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

# Database-level errors — raised when a Neo4j query fails unexpectedly.
# These propagate up to the router and are caught as 500s.
class ConnectionsError(Exception):
    pass


class PublicationsError(Exception):
    pass


# Validation errors — subclass ValueError so they carry a human-readable message
# that routers can forward directly as a 400 detail string.
class InvalidEntityTypeError(ValueError):
    pass


class InvalidCursorError(ValueError):
    pass


class InvalidSortError(ValueError):
    pass


class InvalidQueryError(ValueError):
    pass


# AI service errors — split into two subtypes so callers can distinguish between
# a network failure (ConnectionError: the service is unreachable) and a bad response
# (ResponseError: the service replied but with an error or unexpected payload).
class AIServiceError(Exception):
    pass


class AIServiceConnectionError(AIServiceError):
    pass


class AIServiceResponseError(AIServiceError):
    pass


# Autocomplete-specific database error.
class AutocompleteError(Exception):
    pass
