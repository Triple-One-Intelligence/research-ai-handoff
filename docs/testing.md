<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Testing

## Test Structure

```
api/tests/
├── unit/           # fully mocked, no services needed
├── integration/    # HTTP tests against the running dev pod
└── system/
    └── test_smoke.py  # smoke tests against the deployed server
```

## Running Tests

```bash
make test-unit         # unit only, offline
make test-integration  # needs: make dev
make test-smoke        # needs: running server
make lint              # ruff check
make test              # all of the above
```

## Unit Tests

All external dependencies are mocked. `tests/unit/conftest.py` sets stub env vars so `Settings()` loads without real credentials.

## Integration Tests

Tests skip when the pod is unreachable. Cover health, autocomplete, connections, and CORS headers.

## Smoke Tests

Run against the production server or a local instance started with `make dev`. Set `SMOKE_CONNECTIONS_ENTITY_ID` to the `value` field of a person-root node in the graph for connection testing. Tests skip (not fail) when the SSH tunnel is inactive.

## Frontend

No automated tests. Quality enforced by ESLint and TypeScript compilation.
