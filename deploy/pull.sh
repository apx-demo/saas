#!/bin/sh
# The server's half of a deploy, run as root by saas-pull.timer, once per release kind: `production` (no argument) and
# `preview`. When the kind's tag names a new release, it checks who signed it, unpacks it and brings that kind's Compose
# project to it. The images are in a public registry and the signature is checked against Sigstore's public keys, so the
# server needs no credential for any of this.
# - production: tag `production`, signed only by deploy.yml on main; the Compose project `saas`.
# - preview: tag `preview`, signed by build.yml on any other branch (the last branch pushed); the Compose project
#   `saas-preview`, one service on the production project's network and database (repos/saas/deploy/compose-preview.yaml).
# Settings, from /etc/saas/pull.conf: SAAS_REPOSITORY (owner/name on GitHub, whose workflows sign), SAAS_REGISTRY (where
# the images are: <registry>/playground-saas and -saas-db), and APX_ZONE and SITES_ZONE for the Compose project. The
# release whose services came up is kept in /var/lib/saas-pull/<kind>/deployed: until it is there, every run tries again.
set -eu
kind=${1:-production}
# The version the workflows sign with.
cosign=ghcr.io/sigstore/cosign/cosign:v3.1.7@sha256:14c59b6bf8c81a92558aef3628978860e0ca4997797cff8d1bb363d61266134d
image="$SAAS_REGISTRY/playground-saas"
workflows="https://github.com/$SAAS_REPOSITORY/.github/workflows"
case "$kind" in
  # Whoever may push images can move the tag; only deploy.yml on main, in this repository, can make this signature.
  production) project=saas identity="--certificate-identity $workflows/deploy.yml@refs/heads/main" ;;
  # A preview is any branch's build: the signature proves only that this repository's build.yml made it.
  preview) project=saas-preview identity="--certificate-identity-regexp ^$workflows/build\\.yml@refs/heads/.+\$" ;;
  *) echo "usage: saas-pull [production|preview]" >&2; exit 2 ;;
esac
state=/var/lib/saas-pull/$kind

install -d "$state"
digest=$(docker pull "$image:$kind" 2>/dev/null | sed -n 's/^Digest: //p' || true)
if [ -z "$digest" ]; then
  # No preview is the normal state until a branch is pushed; a missing production release is worth a line.
  [ "$kind" = preview ] && exit 0
  echo "no release at $image:$kind yet" >&2
  exit 1
fi
[ "$(cat "$state/deployed" 2>/dev/null || true)" != "$digest" ] || exit 0

# shellcheck disable=SC2086 # $identity is two words on purpose.
docker run --rm "$cosign" verify \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  $identity \
  --certificate-github-workflow-repository "$SAAS_REPOSITORY" \
  "$image@$digest" > /dev/null

# The release holds two files and no program: compose.yaml, and images.env with the images by digest.
rm -rf "$state/release"
install -d "$state/release"
container=$(docker create "$image@$digest" none)
docker cp "$container:/compose.yaml" "$state/release/compose.yaml"
docker cp "$container:/images.env" "$state/release/images.env"
docker rm "$container" > /dev/null

compose() { docker compose -p "$project" --env-file "$state/release/images.env" -f "$state/release/compose.yaml" "$@"; }
compose pull --quiet
# Forgotten first, so going back to the earlier release after a failed start is a deploy too.
rm -f "$state/deployed"
compose up --detach --wait --wait-timeout 300 --remove-orphans
echo "$digest" > "$state/deployed"
docker image prune --all --force --filter until=168h > /dev/null
echo "$project runs $digest"
