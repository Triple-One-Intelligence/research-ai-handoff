#!/bin/bash
# Generate the research-ai-ai.container quadlet based on detected GPU.
# Called by `make deploy`.
#
# Usage: ./scripts/generate-ai-quadlet.sh > kube/research-ai-ai.container

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# Run GPU detection
eval "$("$SCRIPT_DIR/detect-gpu.sh" 2>/dev/null)"

# Build the quadlet
cat <<QUADLET
[Unit]
Description=Research AI LLM Service (${GPU_VENDOR:-cpu})
QUADLET

# Add NVIDIA-specific unit dependencies
if [[ "${GPU_VENDOR:-none}" == "nvidia" && "${GPU_SUITABLE:-false}" == "true" ]]; then
    echo "After=nvidia-persistenced.service"
    echo "Wants=nvidia-persistenced.service"
fi

cat <<QUADLET

[Service]
Restart=always
RestartSec=5
StartLimitIntervalSec=0
StartLimitBurst=0

[Container]
ContainerName=research-ai-ai
Image=${OLLAMA_IMAGE:-docker.io/ollama/ollama:latest}
Network=research-ai-net

PublishPort=127.0.0.1:11434:11434

Environment=OLLAMA_KEEP_ALIVE=24h
# Three resident models: pinned HyDE + embedding models stay loaded alongside
# the one active chat model (the app evicts other chat models itself).
Environment=OLLAMA_MAX_LOADED_MODELS=3
# One request slot per model so concurrent users don't multiply the KV cache
# past the GPU's VRAM with a large chat model loaded.
Environment=OLLAMA_NUM_PARALLEL=1

# Ollama model storage. Default: the ai-data podman volume (models are pulled
# into it on first use). Set OLLAMA_STORE to a host path to reuse an existing
# model store instead, e.g.:
#   OLLAMA_STORE=/usr/share/ollama/.ollama make deploy
Volume=${OLLAMA_STORE:-ai-data}:/root/.ollama
QUADLET

# Add GPU-specific device and environment flags
if [[ "${GPU_SUITABLE:-false}" == "true" ]]; then
    echo ""
    echo "# GPU passthrough (${GPU_VENDOR}, ${GPU_VRAM_MB}MB VRAM)"
    case "$GPU_VENDOR" in
        nvidia)
            # Requires a CDI spec readable by podman. NOTE: podman <= 4.x only
            # parses CDI spec versions up to 0.5.0, while current nvidia-ctk
            # generates 0.7.0 — regenerate and downgrade after driver updates:
            #   nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml
            #   then set cdiVersion to 0.5.0 and drop the additionalGids field
            #   (see docs/install-new-server.md, "GPU in the AI container").
            echo "Environment=NVIDIA_VISIBLE_DEVICES=all"
            echo "Environment=NVIDIA_DRIVER_CAPABILITIES=compute,utility"
            echo "AddDevice=nvidia.com/gpu=all"
            ;;
        amd)
            echo "AddDevice=/dev/kfd"
            echo "AddDevice=/dev/dri"
            ;;
        intel)
            echo "AddDevice=/dev/dri"
            ;;
    esac
else
    echo ""
    echo "# No suitable GPU detected — running on CPU"
fi

echo ""
echo "# [Install] section is appended at install time by \`make deploy\` when"
echo "# AUTOSTART_ON_BOOT=true in research-ai-prod.env. Do not add one here."
