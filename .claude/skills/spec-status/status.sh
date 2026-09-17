#!/usr/bin/env bash
# Lists every spec under .kiro/specs with document state and task progress.
root="${CLAUDE_PROJECT_DIR:-$(pwd)}"
specs="$root/.kiro/specs"

doc_state() {                       # prints -, draft, or ok
  local f="$1"
  [ -f "$f" ] || { printf -- '-'; return; }
  if grep -qiE 'Status:\*{0,2} *approved' "$f"; then printf 'ok'; else printf 'draft'; fi
}

# Prints "done/total<TAB>next" for a tasks.md.
# Optional tasks (- [ ]*) are excluded from counts and never suggested as next.
# A parent task (its successor is "N.M") is never suggested; its sub-tasks are.
task_progress() {
  awk '
    /^[[:space:]]*- \[[ xX]\]/ {
      line=$0
      sub(/^[[:space:]]*- \[/, "", line)
      checked = (substr(line,1,1) != " ")
      sub(/^.\]/, "", line)
      optional = (substr(line,1,1) == "*")
      sub(/^\*? */, "", line)
      n++; chk[n]=checked; opt[n]=optional; txt[n]=line
      num[n]=line; sub(/ .*$/, "", num[n]); sub(/\.$/, "", num[n])
    }
    END {
      total=0; done=0; next_txt=""
      for (i=1;i<=n;i++) {
        if (opt[i]) continue
        is_parent = (i<n && index(num[i+1], num[i] ".")==1)
        if (is_parent) continue
        total++
        if (chk[i]) done++
        else if (next_txt=="") next_txt=txt[i]
      }
      if (total>0 && done==total) next_txt="(complete)"
      printf "%d/%d\t%s\n", done, total, substr(next_txt,1,50)
    }' "$1"
}

printf '%-26s %-6s %-7s %-6s %-8s %s\n' FEATURE REQ DESIGN TASKS DONE NEXT
found=0
for d in "$specs"/*/; do
  [ -d "$d" ] || continue
  found=1
  f=$(basename "$d")
  req=$(doc_state "$d/requirements.md")
  des=$(doc_state "$d/design.md")
  tsk=$(doc_state "$d/tasks.md")
  done_col='-'; next=''
  if [ -f "$d/tasks.md" ]; then
    IFS=$'\t' read -r done_col next < <(task_progress "$d/tasks.md")
  fi
  printf '%-26s %-6s %-7s %-6s %-8s %s\n' "$f" "$req" "$des" "$tsk" "$done_col" "$next"
done
[ "$found" -eq 0 ] && echo "(no specs yet — start one with /spec-requirements <feature>)"
exit 0
