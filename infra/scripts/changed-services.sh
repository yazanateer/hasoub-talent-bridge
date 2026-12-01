#!/usr/bin/env bash
# Which Services a deployment covers (infra-baseline 4.2; requirements 2.1, 2.7).
#
#   changed-services.sh changed <base> <head>   the Services a commit changed
#   changed-services.sh named <list>            the Services someone named, or "all"
#   changed-services.sh spa-changed <base> <head>   true when the commit changed the SPA
#   changed-services.sh spa-named <list>        true when the list names "spa" or "all"
#
# The first two print a compact JSON array in a fixed order, for a workflow matrix:
# ["identity","job"]. The list of `named` may also name "spa", which is not a Service and
# is left out of the array. The last two print true or false.
#
# The rules are the ones ci.yml uses for the backend: a change inside a Service's
# directory selects that Service; a change to backend/shared or backend/.python-version
# selects all five. A change under frontend/ selects the SPA. Tests and Markdown files
# never select anything: neither is in an image or in the build, so redeploying would
# only restart a Service, or publish the same files again, for nothing.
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

mode="${1:?usage: changed-services.sh changed <base> <head> | named <list> | spa-changed <base> <head> | spa-named <list>}"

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
  spa-changed)
    base="${2:?missing base}"
    head="${3:?missing head}"
    result=false
    while IFS= read -r file; do
      case "$file" in
        */*.test.ts | */*.test.tsx | frontend/src/test/* | *.md) continue ;;
        frontend/*) result=true ;;
      esac
    done < <(git diff --name-only "$base" "$head")
    echo "$result"
    ;;
  spa-named)
    list="${2:?missing list}"
    result=false
    for name in $(tr ',' ' ' <<<"$list"); do
      if [ "$name" = "all" ] || [ "$name" = "spa" ]; then
        result=true
      fi
    done
    echo "$result"
    ;;
  named)
    list="${2:?missing list}"
    selected=()
    only_spa=false
    for name in $(tr ',' ' ' <<<"$list"); do
      if [ "$name" = "all" ]; then
        selected=("${all[@]}")
        break
      fi
      if [ "$name" = "spa" ]; then
        only_spa=true
        continue
      fi
      known=false
      for service in "${all[@]}"; do
        [ "$service" = "$name" ] && known=true
      done
      if [ "$known" = false ]; then
        echo "Unknown Service '$name'. The Services are: ${all[*]}, spa, or all." >&2
        exit 2
      fi
      selected+=("$name")
    done
    if [ "${#selected[@]}" -eq 0 ]; then
      if [ "$only_spa" = true ]; then
        echo "[]"
        exit 0
      fi
      echo "No Service named." >&2
      exit 2
    fi
    json "${selected[@]}"
    ;;
  *)
    echo "usage: changed-services.sh changed <base> <head> | named <list> | spa-changed <base> <head> | spa-named <list>" >&2
    exit 2
    ;;
esac
