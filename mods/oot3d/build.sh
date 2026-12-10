#!/bin/sh
# Build the patches inside the devkitARM container (needs Docker, no admin rights or local toolchain).
set -e
cd "$(dirname "$0")"
IMAGE=devkitpro/devkitarm@sha256:116afba8df8453961de2936ffab20dd441edf4d682856c1ec8b0e53d7ed0bbf5
exec docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/mod" -w /mod "$IMAGE" make -B "$@"
