#!/usr/bin/env bash
# Fails when the built SPA holds an address other than the Public_Origin's /api
# (infra-baseline 4.3; requirement 6.6).
#
#   scan-spa.sh <build directory>
#
# Two checks over every text file in the directory:
#   1. a cloud or internal identifier: an AWS endpoint, a CloudFront domain, an ARN, an
#      account-bearing bucket name, a Cloud Map name. Never allowed.
#   2. a URL whose host is not in spa-allowed-hosts.txt, or in SPA_EXTRA_ALLOWED_HOSTS
#      (space separated; the deployment gives the Sentry host of the DSN it builds with).
# The SPA calls /api and nothing else, so the allowed hosts are text inside libraries.
set -euo pipefail

dir="${1:?usage: scan-spa.sh <build directory>}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -d "$dir" ] || { echo "No such directory: $dir" >&2; exit 2; }

status=0

identifiers='amazonaws\.com|cloudfront\.net|arn:aws:|hasoub-[a-z0-9]+-(spa|cvs)-[0-9]{12}|hasoub-[a-z0-9]+\.internal|\.internal:[0-9]+'
if hits="$(grep -rIlE -- "$identifiers" "$dir")" && [ -n "$hits" ]; then
  echo "A cloud or internal identifier is in the built files:" >&2
  grep -rIoE -- ".{0,30}($identifiers).{0,30}" "$dir" | head -10 >&2
  status=1
fi

allowed="$(sed -e 's/#.*//' "$here/spa-allowed-hosts.txt" | tr -s '[:space:]' '\n' | grep -v '^$' || true)"
allowed="$(printf '%s\n%s\n' "$allowed" "${SPA_EXTRA_ALLOWED_HOSTS:-}" | tr -s '[:space:]' '\n' | grep -v '^$' || true)"

hosts="$(grep -rIhoE "https?://[^/\"'\`[:space:])<>\\\\]+" "$dir" |
  sed -E -e 's#^https?://##' -e 's#^[^@]*@##' -e 's#:[0-9]+$##' |
  tr 'A-Z' 'a-z' | grep -E '^[a-z0-9][a-z0-9.-]*$' | sort -u || true)"
unknown=""
while IFS= read -r host; do
  [ -z "$host" ] && continue
  if ! grep -qxF -- "$host" <<<"$allowed"; then
    unknown="$unknown $host"
  fi
done <<<"$hosts"

if [ -n "$unknown" ]; then
  echo "The built files hold addresses the SPA must not carry:$unknown" >&2
  for host in $unknown; do
    grep -rIlF -- "$host" "$dir" | sed 's/^/  in /' >&2
  done
  echo "If a host is only text inside a library, add it to infra/scripts/spa-allowed-hosts.txt with the reason." >&2
  status=1
fi

if [ "$status" -eq 0 ]; then
  echo "The built SPA holds no address other than /api ($(grep -c . <<<"$hosts") library hosts, all allowed)."
fi
exit "$status"
