#!/usr/bin/env bash
# Which Services a deployment covers (infra-baseline 4.2; requirements 2.1, 2.7).
#
#   changed-services.sh changed <base> <head>   the Services a commit changed
#   changed-services.sh named <list>            the Services someone named, or "all"
#
# Prints a compact JSON array in a fixed order, for a workflow matrix: ["identity","job"].
#
# The rules are the ones ci.yml uses for the backend: a change inside a Service's
# directory selects that Service; a change to backend/shared or backend/.python-version
# selects all five. Tests and Markdown files never select anything: the image holds
# neither, so redeploying would only restart the Service for nothing.
set -euo pipefail

all=(identity candidate job application ai-matching)

json() { # json <names...>: the names that are Services, in the fixed order
  local out="" service name
  for service in "${all[@]}"; do
    for name in "$@"; do
      if [ "$service" = "$name" ]; then
        out="$out\"$service\","
      fi
    done
  done
  printf '[%s]\n' "${out%,}"
}

mode="${1:?usage: changed-services.sh changed <base> <head> | named <list>}"

case "$mode" in
  changed)
    base="${2:?missing base}"
    head="${3:?missing head}"
    selected=()
    everything=false
    while IFS= read -r file; do
      case "$file" in
        */tests/* | *.md) continue ;;
        backend/shared/* | backend/.python-version)
          everything=true
          ;;
        backend/services/*-service/*)
          dir="${file#backend/services/}"
          dir="${dir%%/*}"
          selected+=("${dir%-service}")
          ;;
      esac
    done < <(git diff --name-only "$base" "$head")
    if [ "$everything" = true ]; then
      json "${all[@]}"
    elif [ "${#selected[@]}" -gt 0 ]; then
      json "${selected[@]}"
    else
      echo "[]"
    fi
    ;;
  named)
    list="${2:?missing list}"
    selected=()
    for name in $(tr ',' ' ' <<<"$list"); do
      if [ "$name" = "all" ]; then
        selected=("${all[@]}")
        break
      fi
      known=false
      for service in "${all[@]}"; do
        [ "$service" = "$name" ] && known=true
      done
      if [ "$known" = false ]; then
        echo "Unknown Service '$name'. The Services are: ${all[*]}, or all." >&2
        exit 2
      fi
      selected+=("$name")
    done
    if [ "${#selected[@]}" -eq 0 ]; then
      echo "No Service named." >&2
      exit 2
    fi
    json "${selected[@]}"
    ;;
  *)
    echo "usage: changed-services.sh changed <base> <head> | named <list>" >&2
    exit 2
    ;;
esac
