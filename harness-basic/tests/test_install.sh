#!/usr/bin/env bash
# test_install.sh — install.sh and the installed health check.
#
# Every harness documents its architecture (ARCHITECTURE.md plus
# docs/architecture/frontend.md and backend.md) and closes features with the
# clean-state checklist. These tests install the package into a scratch Git
# repository and check that the files land, that the health check requires
# them, and that a `passing` feature without a completed clean_state is flagged.
set -uo pipefail

PKG="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PASS=0; FAIL=0
_pass() { printf 'PASS %s\n' "$1"; PASS=$((PASS + 1)); }
_fail() { printf 'FAIL %s — %s\n' "$1" "$2"; FAIL=$((FAIL + 1)); }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# A fresh Git repository with the harness installed.
installed() {
  local dir="$TMP/$1"
  rm -rf "$dir"; mkdir -p "$dir"
  git -C "$dir" init -q
  bash "$PKG/install.sh" "$dir" >/dev/null 2>&1 || return 1
  printf '%s\n' "$dir"
}

validate() { ( cd "$1" && bash scripts/validate-harness.sh 2>&1 ); }

# Sets the first example feature to `passing` with the given clean_state status.
first_feature_passing() {
  python3 -I - "$1/feature_list.json" "$2" <<'PY'
import json, sys
path, clean = sys.argv[1], sys.argv[2]
data = json.load(open(path))
data["features"][0]["status"] = "passing"
data["features"][0]["clean_state"]["status"] = clean
json.dump(data, open(path, "w"), indent=2)
PY
}

t_install_lands_architecture_and_clean_state() {
  local d missing="" f
  d="$(installed a)" || { _fail "${FUNCNAME[0]}" "install.sh failed"; return; }
  for f in ARCHITECTURE.md clean-state-checklist.md docs/architecture/README.md \
           docs/architecture/frontend.md docs/architecture/backend.md; do
    [ -f "$d/$f" ] || missing="$missing $f"
  done
  [ -z "$missing" ] && _pass "${FUNCNAME[0]}" || _fail "${FUNCNAME[0]}" "not installed:$missing"
}

t_installed_harness_is_healthy() {
  local d out
  d="$(installed b)" || { _fail "${FUNCNAME[0]}" "install.sh failed"; return; }
  out="$(validate "$d")"
  if [ $? -eq 0 ] && grep -q "HARNESS OK" <<<"$out"; then
    _pass "${FUNCNAME[0]}"
  else
    _fail "${FUNCNAME[0]}" "health check failed on a fresh install: $(grep FAIL <<<"$out" | head -3)"
  fi
}

t_passing_without_clean_state_warns() {
  local d out
  d="$(installed c)" || { _fail "${FUNCNAME[0]}" "install.sh failed"; return; }
  first_feature_passing "$d" pending
  out="$(validate "$d")"
  grep -q "passing without clean_state completed: feature/OEM-123" <<<"$out" \
    && _pass "${FUNCNAME[0]}" || _fail "${FUNCNAME[0]}" "no warning for a passing feature with clean_state pending"
}

t_passing_with_clean_state_is_quiet() {
  local d out
  d="$(installed d)" || { _fail "${FUNCNAME[0]}" "install.sh failed"; return; }
  first_feature_passing "$d" completed
  out="$(validate "$d")"
  if grep -q "passing without clean_state" <<<"$out"; then
    _fail "${FUNCNAME[0]}" "warned about a feature whose clean_state is completed"
  else
    _pass "${FUNCNAME[0]}"
  fi
}

t_missing_backend_doc_breaks_the_harness() {
  local d out rc
  d="$(installed e)" || { _fail "${FUNCNAME[0]}" "install.sh failed"; return; }
  rm "$d/docs/architecture/backend.md"
  out="$(validate "$d")"; rc=$?
  if [ "$rc" -ne 0 ] && grep -q "missing: docs/architecture/backend.md" <<<"$out"; then
    _pass "${FUNCNAME[0]}"
  else
    _fail "${FUNCNAME[0]}" "a harness without backend.md passed (exit $rc)"
  fi
}

t_install_refuses_to_overwrite() {
  local d
  d="$(installed f)" || { _fail "${FUNCNAME[0]}" "install.sh failed"; return; }
  if bash "$PKG/install.sh" "$d" >/dev/null 2>&1; then
    _fail "${FUNCNAME[0]}" "a second install overwrote the harness without --force"
  else
    _pass "${FUNCNAME[0]}"
  fi
}

t_package_payload_is_consistent() {
  local out
  out="$(bash "$PKG/scripts/validate-harness.sh" 2>&1)"
  if [ $? -eq 0 ] && grep -q "every template is referenced by install.sh" <<<"$out"; then
    _pass "${FUNCNAME[0]}"
  else
    _fail "${FUNCNAME[0]}" "package check failed: $(grep FAIL <<<"$out" | head -3)"
  fi
}

for t in $(declare -F | awk '{print $3}' | grep '^t_' | sort); do "$t"; done

printf '\n== %d/%d passed\n' "$PASS" "$((PASS + FAIL))"
[ "$FAIL" -eq 0 ]
