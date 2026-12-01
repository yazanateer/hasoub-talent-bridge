#!/usr/bin/env bash
# Publishes the built SPA and makes it visible at the Public_Origin (infra-baseline 4.3;
# requirements 2.2, 2.8).
#
#   deploy-spa.sh <build directory> <commit sha>
#
# In order:
#   1. the hashed files under assets/ go first, cached for a year. They are never deleted:
#      a tab that loaded the previous index.html still asks for its own files;
#   2. the other files at the root (icons) go next, with --delete, cached for an hour;
#   3. index.html goes last, never cached, so no visitor is sent an index whose files are
#      not there yet;
#   4. CloudFront is invalidated and the script waits for it, so a successful run means
#      the new version is what the Public_Origin serves;
#   5. the commit is written to /hasoub/<env>/deployed/spa (2.8).
#
# The bucket is hasoub-<env>-spa-<account> and the distribution is the one whose comment
# is "hasoub <env>: SPA and /api" (modules/storage and modules/edge); no Services are
# redeployed. DEPLOY_ENV (default dev) names the Environment.
set -Eeuo pipefail

build="${1:?usage: deploy-spa.sh <build directory> <commit sha>}"
sha="${2:?missing commit sha}"
env_name="${DEPLOY_ENV:-dev}"
export AWS_PAGER=""

fail() {
  echo "::error title=Deploying the SPA failed::$1"
  exit 1
}

[ -f "$build/index.html" ] || fail "$build has no index.html. Build the SPA first."

account="$(aws sts get-caller-identity --query Account --output text)"
echo "::add-mask::$account"
bucket="hasoub-$env_name-spa-$account"
aws s3api head-bucket --bucket "$bucket" >/dev/null 2>&1 || fail "The SPA bucket for $env_name does not exist. Apply the infrastructure first."

distribution="$(aws cloudfront list-distributions \
  --query "DistributionList.Items[?Comment=='hasoub $env_name: SPA and /api'].Id | [0]" --output text)"
if [ -z "$distribution" ] || [ "$distribution" = "None" ]; then
  fail "The CloudFront distribution of $env_name was not found. Apply the infrastructure first."
fi

if [ -d "$build/assets" ]; then
  aws s3 sync "$build/assets" "s3://$bucket/assets" --only-show-errors \
    --cache-control "public, max-age=31536000, immutable"
fi
aws s3 sync "$build" "s3://$bucket" --only-show-errors --delete \
  --exclude "assets/*" --exclude "index.html" \
  --cache-control "public, max-age=3600"
aws s3 cp "$build/index.html" "s3://$bucket/index.html" --only-show-errors \
  --cache-control "no-cache" --content-type "text/html; charset=utf-8"

invalidation="$(aws cloudfront create-invalidation --distribution-id "$distribution" --paths "/*" \
  --query 'Invalidation.Id' --output text)"
echo "Waiting for CloudFront to serve the new files" >&2
aws cloudfront wait invalidation-completed --distribution-id "$distribution" --id "$invalidation" ||
  fail "CloudFront did not finish the invalidation in time; the files are uploaded."

aws ssm put-parameter --name "/hasoub/$env_name/deployed/spa" --value "$sha" \
  --type String --overwrite >/dev/null
echo "::notice title=Deployed the SPA::${sha:0:7} is served at the Public_Origin of $env_name."
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  echo "- **spa**: \`${sha:0:7}\` is served in $env_name" >>"$GITHUB_STEP_SUMMARY"
fi
