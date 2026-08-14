#!/usr/bin/env bash
set -Eeuo pipefail

[[ "$(id -un)" == "ubtci" ]]
! id -nG | tr ' ' '\n' | grep -Fxq docker
! sudo -n true >/dev/null 2>&1
[[ ! -r /run/docker.sock && ! -w /run/docker.sock ]]
[[ ! -r /var/run/docker.sock && ! -w /var/run/docker.sock ]]
[[ ! -r /opt/ubt-os ]]
[[ ! -r /opt/ubt-os/.env ]]

echo "Self-hosted runner isolation checks passed."
