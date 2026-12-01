#!/usr/bin/env bash
# Tests scan-spa.sh and deploy-spa.sh (infra-baseline 4.3). deploy-spa.sh runs against a
# stand-in `aws` that logs every call; nothing reaches AWS.
set -uo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
work="$(mktemp -d)"
trap 'rm -r "$work"' EXIT

failures=0
check() { # check <description> <exit status of the condition>
  if [ "$2" -eq 0 ]; then
    echo "ok   $1"
  else
    echo "FAIL $1"
    failures=$((failures + 1))
  fi
}
has() { grep -qF -- "$2" "$1"; }
lacks() { ! grep -qF -- "$2" "$1"; }

# --- scan-spa.sh ------------------------------------------------------------------
new_build() { # new_build <name> <content of assets/app.js>: a build directory
  mkdir -p "$work/$1/assets"
  printf '<html><script src="/assets/app.js"></script></html>' >"$work/$1/index.html"
  printf '%s' "$2" >"$work/$1/assets/app.js"
}
scan() { "$here/scan-spa.sh" "$work/$1" >"$work/$1.out" 2>&1; }

new_build clean 'const a="/api";svg("http://www.w3.org/2000/svg");new URL("http://localhost");fetch(`https://react.dev/errors/1`);this.internal=1'
scan clean; rc=$?; check "a build with only /api and library links passes" "$rc"

new_build aws 'fetch("https://abc.execute-api.eu-central-1.amazonaws.com/x")'
scan aws; [ $? -ne 0 ]; rc=$?; check "an AWS endpoint fails" "$rc"
has "$work/aws.out" "amazonaws.com"; rc=$?; check "the AWS endpoint is shown" "$rc"

new_build cf 'x="https://d111111abcdef8.cloudfront.net/"'
scan cf; [ $? -ne 0 ]; rc=$?; check "a CloudFront domain fails" "$rc"

new_build arn 'x="arn:aws:sqs:eu-central-1:111111111111:queue"'
scan arn; [ $? -ne 0 ]; rc=$?; check "an ARN fails" "$rc"

new_build bucket 'x="hasoub-dev-cvs-111111111111"'
scan bucket; [ $? -ne 0 ]; rc=$?; check "an account-bearing bucket name fails" "$rc"

new_build internal 'x="identity.hasoub-dev.internal:8000"'
scan internal; [ $? -ne 0 ]; rc=$?; check "a Cloud Map address fails" "$rc"

new_build host 'x="https://evil.example.org/collect"'
scan host; [ $? -ne 0 ]; rc=$?; check "a URL to another host fails" "$rc"
has "$work/host.out" "evil.example.org"; rc=$?; check "the unknown host is named" "$rc"
has "$work/host.out" "spa-allowed-hosts.txt"; rc=$?; check "the failure says where to allow a library host" "$rc"

new_build port 'x="http://localhost:8001/api"'
scan port; rc=$?; check "a port does not change the host" "$rc"

new_build dsn 'Sentry.init({dsn:"https://0123abcd@o1234.ingest.de.sentry.io/5678"})'
scan dsn; [ $? -ne 0 ]; rc=$?; check "a Sentry address fails unless it is allowed" "$rc"
SPA_EXTRA_ALLOWED_HOSTS="o1234.ingest.de.sentry.io" scan dsn; rc=$?; check "the Sentry host of the DSN in use is allowed" "$rc"

new_build binary ''
printf 'amazonaws.com\0\1\2' >"$work/binary/assets/font.woff2"
scan binary; rc=$?; check "a binary file is not scanned" "$rc"

mkdir -p "$work/ok-real"
"$here/scan-spa.sh" "$work/missing" >/dev/null 2>&1
[ $? -eq 2 ]; rc=$?; check "a missing directory is refused" "$rc"

# --- deploy-spa.sh, against a stand-in aws ----------------------------------------
stub_dir="$work/stub"
mkdir -p "$stub_dir/bin"
cat >"$stub_dir/bin/aws" <<'STUB'
#!/usr/bin/env bash
# A stand-in for the AWS CLI: logs each call, answers from fixtures.
# Knobs: STUB_NO_BUCKET, STUB_NO_DISTRIBUTION, STUB_WAIT_FAILS.
set -euo pipefail
echo "$*" >>"$STUB_DIR/calls.log"
case "$1 $2" in
  "sts get-caller-identity") echo "111111111111" ;;
  "s3api head-bucket") [ "${STUB_NO_BUCKET:-0}" = 1 ] && exit 254 || true ;;
  "cloudfront list-distributions")
    if [ "${STUB_NO_DISTRIBUTION:-0}" = 1 ]; then echo "None"; else echo "EDIST123"; fi
    ;;
  "s3 sync" | "s3 cp" | "ssm put-parameter") ;;
  "cloudfront create-invalidation") echo "I456" ;;
  "cloudfront wait") [ "${STUB_WAIT_FAILS:-0}" = 1 ] && exit 255 || true ;;
  *)
    echo "stub aws: no answer for '$*'" >&2
    exit 1
    ;;
esac
STUB
chmod +x "$stub_dir/bin/aws"

run_spa() { # run_spa <name> <build directory> [VAR=value ...]
  local name="$1" build="$2"
  shift 2
  rm -f "$stub_dir/calls.log"
  env "$@" STUB_DIR="$stub_dir" PATH="$stub_dir/bin:$PATH" \
    "$here/deploy-spa.sh" "$build" abcdef1234567 >"$work/$name.out" 2>&1
  echo $? >"$work/$name.status"
  cp "$stub_dir/calls.log" "$work/$name.calls" 2>/dev/null || : >"$work/$name.calls"
}
status_of() { cat "$work/$1.status"; }
line_of() { grep -n -- "$2" "$work/$1.calls" | head -1 | cut -d: -f1; }

run_spa ok "$work/clean"
[ "$(status_of ok)" = 0 ]; rc=$?; check "a good SPA deployment succeeds" "$rc"
has "$work/ok.calls" "s3api head-bucket --bucket hasoub-dev-spa-111111111111"; rc=$?; check "it publishes to the account's SPA bucket" "$rc"
assets="$(line_of ok 's3 sync '"$work"'/clean/assets s3://hasoub-dev-spa-111111111111/assets')"
root="$(line_of ok '--exclude assets/\*')"
index="$(line_of ok 's3 cp '"$work"'/clean/index.html')"
inval="$(line_of ok 'create-invalidation')"
wait_="$(line_of ok 'cloudfront wait invalidation-completed')"
record="$(line_of ok 'ssm put-parameter')"
[ -n "$assets" ] && [ -n "$root" ] && [ -n "$index" ] && [ -n "$inval" ] && [ -n "$wait_" ] && [ -n "$record" ] &&
  [ "$assets" -lt "$root" ] && [ "$root" -lt "$index" ] && [ "$index" -lt "$inval" ] && [ "$inval" -lt "$wait_" ] && [ "$wait_" -lt "$record" ]
rc=$?
check "assets, then the root files, then index.html, then the invalidation, then the record" "$rc"
grep -F "assets s3://" "$work/ok.calls" | grep -q -- "--delete"; [ $? -ne 0 ]; rc=$?; check "the hashed assets are never deleted" "$rc"
grep -F "assets s3://" "$work/ok.calls" | grep -qF "max-age=31536000, immutable"; rc=$?; check "the hashed assets are cached for a year" "$rc"
grep -F "s3 cp" "$work/ok.calls" | grep -qF "no-cache"; rc=$?; check "index.html is never cached" "$rc"
has "$work/ok.calls" "--distribution-id EDIST123 --paths /*"; rc=$?; check "all paths are invalidated" "$rc"
has "$work/ok.calls" "--name /hasoub/dev/deployed/spa --value abcdef1234567"; rc=$?; check "the commit is recorded" "$rc"

mkdir -p "$work/empty"
run_spa noindex "$work/empty"
[ "$(status_of noindex)" != 0 ]; rc=$?; check "a directory without index.html is refused" "$rc"
lacks "$work/noindex.calls" "s3 sync"; rc=$?; check "nothing is uploaded without a build" "$rc"

run_spa nobucket "$work/clean" STUB_NO_BUCKET=1
[ "$(status_of nobucket)" != 0 ]; rc=$?; check "a missing bucket fails" "$rc"
has "$work/nobucket.out" "Apply the infrastructure first"; rc=$?; check "a missing bucket says what to do" "$rc"
lacks "$work/nobucket.calls" "s3 sync"; rc=$?; check "nothing is uploaded to a missing bucket" "$rc"

run_spa nodist "$work/clean" STUB_NO_DISTRIBUTION=1
[ "$(status_of nodist)" != 0 ]; rc=$?; check "a missing distribution fails" "$rc"
lacks "$work/nodist.calls" "s3 sync"; rc=$?; check "nothing is uploaded when there is nothing to invalidate" "$rc"

run_spa slow "$work/clean" STUB_WAIT_FAILS=1
[ "$(status_of slow)" != 0 ]; rc=$?; check "an invalidation that does not finish fails" "$rc"
lacks "$work/slow.calls" "ssm put-parameter"; rc=$?; check "it records nothing then" "$rc"

if [ "$failures" -ne 0 ]; then
  echo "$failures check(s) failed"
  exit 1
fi
echo "all checks passed"
