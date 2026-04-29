<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Development Workflow

## Branch Naming

```
{type}/{ticket}-{description}
```

Valid types: `feat/`, `fix/`, `refactor/`, `test/`, `docs/`

Example: `feat/V26J-153-autocomplete-ranking`

CI rejects PRs with non-conforming branch names.

## Workflow

1. Create a branch following the naming convention above
2. Run `make test-unit` locally before pushing
3. Push and open a PR to `master`
4. CI runs automatically:
   - Branch name check
   - Unit tests (GitHub-hosted)
   - Frontend build (GitHub-hosted)
5. Get team member approval
6. **Squash merge** to master
7. CI auto-deploys API + frontend to production
8. Branch is tagged `archive/<branch-name>` and deleted

## Rules

- Only squash merge. No merge commits.
- Never push directly to master
- `make test-unit` before every push
- Changes to `api/app/services/`, `api/app/repositories/`, `kube/`, or `Makefile` require manual testing on the server before merging
