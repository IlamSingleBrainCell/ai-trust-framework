#!/usr/bin/env bash
# Exercise the signed-image workflow using a disposable, loopback-only registry.
set -euo pipefail
work="$(mktemp -d)"
registry=$(docker run -d -p 127.0.0.1:5050:5000 registry:2)
trap 'docker rm -f "$registry"; rm -rf "$work"' EXIT
cd "$work"
curl -fsS --retry 10 --retry-delay 1 --retry-all-errors http://127.0.0.1:5050/v2/
export COSIGN_PASSWORD
COSIGN_PASSWORD=$(openssl rand -hex 24)
cosign generate-key-pair
export COSIGN_PRIVATE_KEY
COSIGN_PRIVATE_KEY="$(cat cosign.key)"
cosign public-key --key env://COSIGN_PRIVATE_KEY | diff -w - cosign.pub
repo=127.0.0.1:5050/aitrust
docker tag aitrust:ci "$repo:ci"
docker push "$repo:ci"
ref=$(docker inspect --format '{{index .RepoDigests 0}}' "$repo:ci")
[[ "$ref" == "$repo@sha256:"* ]]
cosign sign --yes --tlog-upload=false --key env://COSIGN_PRIVATE_KEY "$ref"
cosign verify --key cosign.pub --insecure-ignore-tlog "$ref"
