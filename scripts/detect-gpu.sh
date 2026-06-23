#!/bin/bash
# Detect GPU vendor and VRAM, output Ollama container config.
# Called by `make deploy` to generate the AI container quadlet.
#
# Outputs (sourced by caller):
#   GPU_VENDOR    — nvidia, amd, intel, or none
#   GPU_VRAM_MB   — VRAM in MB (0 if unknown)
#   GPU_SUITABLE  — true if VRAM >= 8GB, false otherwise
#   OLLAMA_IMAGE  — container image for Ollama
#   GPU_DEVICES   — podman device flags (empty for CPU-only)
#   GPU_ENV       — podman environment flags

set -euo pipefail

MIN_VRAM_MB=8000

GPU_VENDOR="none"
GPU_VRAM_MB=0
GPU_SUITABLE="false"
OLLAMA_IMAGE="docker.io/ollama/ollama:latest"
GPU_DEVICES=""
GPU_ENV=""

# ---------- NVIDIA ----------
if command -v nvidia-smi &>/dev/null; then
    vram=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' ')
    if [[ -n "$vram" && "$vram" -gt 0 ]] 2>/dev/null; then
        GPU_VENDOR="nvidia"
        GPU_VRAM_MB="$vram"
        if [[ "$vram" -ge "$MIN_VRAM_MB" ]]; then
            GPU_SUITABLE="true"
            OLLAMA_IMAGE="docker.io/ollama/ollama:latest"
            GPU_DEVICES="AddDevice=nvidia.com/gpu=all"
            GPU_ENV="Environment=NVIDIA_VISIBLE_DEVICES=all
Environment=NVIDIA_DRIVER_CAPABILITIES=compute,utility"
        fi
    fi
fi

# ---------- AMD (ROCm) ----------
if [[ "$GPU_VENDOR" == "none" ]] && [[ -e /dev/kfd ]]; then
    # Try rocm-smi first, fall back to sysfs
    if command -v rocm-smi &>/dev/null; then
        vram=$(rocm-smi --showmeminfo vram 2>/dev/null | grep "Total" | awk '{print $NF}' | head -1)
        # rocm-smi reports in bytes, convert to MB
        if [[ -n "$vram" && "$vram" -gt 0 ]] 2>/dev/null; then
            GPU_VRAM_MB=$((vram / 1024 / 1024))
        fi
    fi
    # Fallback: read from sysfs (amdgpu driver exposes vram_total in bytes)
    # Pick the GPU with the MOST VRAM (skip integrated GPUs)
    if [[ "$GPU_VRAM_MB" -eq 0 ]]; then
        for card in /sys/class/drm/card*/device/mem_info_vram_total; do
            if [[ -f "$card" ]]; then
                vram_bytes=$(cat "$card" 2>/dev/null)
                if [[ -n "$vram_bytes" && "$vram_bytes" -gt 0 ]] 2>/dev/null; then
                    vram_mb=$((vram_bytes / 1024 / 1024))
                    if [[ "$vram_mb" -gt "$GPU_VRAM_MB" ]]; then
                        GPU_VRAM_MB="$vram_mb"
                    fi
                fi
            fi
        done
    fi
    if [[ "$GPU_VRAM_MB" -gt 0 ]]; then
        GPU_VENDOR="amd"
        if [[ "$GPU_VRAM_MB" -ge "$MIN_VRAM_MB" ]]; then
            GPU_SUITABLE="true"
            OLLAMA_IMAGE="docker.io/ollama/ollama:rocm"
            GPU_DEVICES="AddDevice=/dev/kfd
AddDevice=/dev/dri"
        fi
    fi
fi

# ---------- Intel (Arc / Xe) ----------
if [[ "$GPU_VENDOR" == "none" ]] && ls /dev/dri/renderD* &>/dev/null; then
    # Check if it's actually Intel (not AMD which also uses /dev/dri)
    if lspci 2>/dev/null | grep -qi 'vga.*intel\|display.*intel\|3d.*intel'; then
        GPU_VENDOR="intel"
        # Try to get VRAM from sysfs (i915/xe driver)
        for mem in /sys/class/drm/card*/lmem_total_bytes; do
            if [[ -f "$mem" ]]; then
                vram_bytes=$(cat "$mem" 2>/dev/null)
                if [[ -n "$vram_bytes" && "$vram_bytes" -gt 0 ]] 2>/dev/null; then
                    GPU_VRAM_MB=$((vram_bytes / 1024 / 1024))
                    break
                fi
            fi
        done
        # Fallback for integrated Intel (shared memory, typically < 8GB dedicated)
        if [[ "$GPU_VRAM_MB" -eq 0 ]]; then
            # Check if it's a discrete Arc GPU via device ID
            if lspci 2>/dev/null | grep -qi 'arc\|dg[12]\|battlemage'; then
                # Assume discrete Intel has enough VRAM if we can't detect it
                GPU_VRAM_MB=16000
            fi
        fi
        if [[ "$GPU_VRAM_MB" -ge "$MIN_VRAM_MB" ]]; then
            GPU_SUITABLE="true"
            OLLAMA_IMAGE="docker.io/ollama/ollama:latest"
            GPU_DEVICES="AddDevice=/dev/dri"
        fi
    fi
fi

# ---------- Output ----------
echo "GPU_VENDOR=$GPU_VENDOR"
echo "GPU_VRAM_MB=$GPU_VRAM_MB"
echo "GPU_SUITABLE=$GPU_SUITABLE"
echo "OLLAMA_IMAGE=$OLLAMA_IMAGE"

if [[ "$GPU_SUITABLE" == "true" ]]; then
    echo ">>> Detected $GPU_VENDOR GPU with ${GPU_VRAM_MB}MB VRAM — using GPU acceleration" >&2
else
    if [[ "$GPU_VENDOR" != "none" ]]; then
        echo ">>> Detected $GPU_VENDOR GPU with ${GPU_VRAM_MB}MB VRAM — below ${MIN_VRAM_MB}MB minimum, falling back to CPU" >&2
    else
        echo ">>> No supported GPU detected — running Ollama on CPU" >&2
    fi
fi
