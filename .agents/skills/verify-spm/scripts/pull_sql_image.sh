#!/usr/bin/env bash
set -euo pipefail
IMAGE=mssql/server TAG=2019-latest REF=mcr.microsoft.com/mssql/server:2019-latest
work="${TMPDIR:-/tmp}/verify-spm-image"
export DOCKER_HOST="unix://$HOME/.colima/verify-spm/docker.sock"
export DOCKER_CONFIG="$HOME/.colima/verify-spm-dockercfg"
mkdir -p "$work/blobs/sha256" "$DOCKER_CONFIG"
[ -s "$DOCKER_CONFIG/config.json" ] || echo '{}' >"$DOCKER_CONFIG/config.json"
cd "$work"
curl -sf -m 60 -H 'Accept: application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json' \
  "https://mcr.microsoft.com/v2/$IMAGE/manifests/$TAG" -o manifest.json
digests="$(python3 -c 'import json;m=json.load(open("manifest.json"));print(m["config"]["digest"]);[print(l["digest"]) for l in m["layers"]]')"
for d in $digests; do
  out="blobs/sha256/${d#sha256:}"
  if [ -s "$out" ] && [ "$(shasum -a 256 "$out" | cut -d' ' -f1)" = "${d#sha256:}" ]; then continue; fi
  url="$(curl -s -o /dev/null -m 30 -w '%{redirect_url}' "https://mcr.microsoft.com/v2/$IMAGE/blobs/$d")"
  [ -n "$url" ] || url="https://mcr.microsoft.com/v2/$IMAGE/blobs/$d"
  echo "$url"
  echo "  out=$out"
done >aria.txt
if [ -s aria.txt ]; then
  aria2c --console-log-level=warn --summary-interval=0 -c -j4 -x16 -s16 -k1M --dir="$work" -i aria.txt
fi
for d in $digests; do
  got="$(shasum -a 256 "blobs/sha256/${d#sha256:}" | cut -d' ' -f1)"
  [ "$got" = "${d#sha256:}" ] || { echo "sha256 mismatch for $d" >&2; exit 1; }
done
md="$(shasum -a 256 manifest.json | cut -d' ' -f1)"
cp manifest.json "blobs/sha256/$md"
size="$(wc -c <manifest.json | tr -d ' ')"
echo '{"imageLayoutVersion":"1.0.0"}' >oci-layout
printf '{"schemaVersion":2,"manifests":[{"mediaType":"application/vnd.oci.image.manifest.v1+json","digest":"sha256:%s","size":%s,"annotations":{"io.containerd.image.name":"%s","org.opencontainers.image.ref.name":"%s"}}]}' \
  "$md" "$size" "$REF" "$TAG" >index.json
tar -cf image.tar oci-layout index.json blobs
docker load -i image.tar
docker image inspect "$REF" --format 'loaded {{.RepoTags}} {{.Architecture}} {{.Size}}'
