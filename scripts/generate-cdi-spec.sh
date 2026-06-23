#!/bin/bash
# Generate /etc/cdi/nvidia.yaml for GPU access in the AI container — and make it
# parseable by podman 4.x.
#
# nvidia-ctk currently emits CDI spec version 0.7.0, but podman <= 4.x only
# parses specs up to 0.5.0 and rejects the 0.6+ `additionalGids` field; a spec
# it cannot parse makes ALL nvidia.com/gpu devices "unresolvable". This script
# downgrades the version and strips that field (it only adds group IDs, which
# rootful containers don't need).
#
# Run after every NVIDIA driver update (the spec hardcodes driver file paths):
#   sudo bash scripts/generate-cdi-spec.sh

set -euo pipefail

nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml
rm -f /var/run/cdi/nvidia.yaml   # stale runtime copies shadow /etc/cdi

python3 - <<'EOF'
import yaml

p = '/etc/cdi/nvidia.yaml'
spec = yaml.safe_load(open(p))
spec['cdiVersion'] = '0.5.0'

def scrub(edits):
    if edits:
        edits.pop('additionalGids', None)

scrub(spec.get('containerEdits'))
for dev in spec.get('devices') or []:
    scrub(dev.get('containerEdits'))

open(p, 'w').write(yaml.safe_dump(spec, sort_keys=False))
print('wrote /etc/cdi/nvidia.yaml (cdiVersion 0.5.0, podman 4.x compatible)')
EOF

# Smoke test: the device must resolve and see the GPU.
podman run --rm --entrypoint nvidia-smi --device nvidia.com/gpu=all \
    docker.io/ollama/ollama:latest --query-gpu=name --format=csv,noheader
