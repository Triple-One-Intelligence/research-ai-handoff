<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Development Guide

## Prerequisites

- Podman
- SSH access to the production server
- Git

## Environment File

Copy the example and fill in the required values:

```bash
cp kube/research-ai-dev.env.example kube/research-ai-dev.env
```

| Variable | Description |
| --- | --- |
| `REMOTE_SERVER` | SSH target, e.g. `root@<server-ip>` |
| `REMOTE_NEO4J_PASS` | Neo4j password |

All other variables have working defaults. See `kube/research-ai-dev.env.example` for the full list.

## Getting Started

```bash
make dev   # build + start pod + open SSH tunnel
```

App runs at **http://localhost:3000**.

```bash
make up      # build and start pod (no tunnel)
make tunnel  # open tunnel only (blocking)
make down    # stop pod
```

## Logs

```bash
make watch   # all pod logs
make wapi    # API only
make wui     # frontend only
```

## Tests

```bash
make test-unit         # unit tests, fully offline
make test-integration  # needs: make dev
make test-smoke        # needs: running server
make lint              # ruff lint
make format            # ruff format (rewrites files)
```

## Data Pipeline

```bash
make enrich        # fetch abstracts + embeddings (skip already done)
make enrich-force  # re-enrich everything
make harvest       # run Ricgraph harvesting
make neo4j-backup  # backup Neo4j to /var/backups/research-ai
make neo4j-restore # restore from backup
```

## WSL

If you see SSH key permission errors, add to `/etc/wsl.conf`:

```ini
[automount]
options = "metadata,umask=22,fmask=177"
```

Then run `wsl --shutdown` and retry.

## SELinux

```bash
make labelSELinux
```

## Production Deploy

```bash
ssh root@<server-ip>
cd research-ai/
git pull
make deploy
```

`make deploy` builds containers, installs systemd unit files, restarts all services, and pulls Ollama models.
