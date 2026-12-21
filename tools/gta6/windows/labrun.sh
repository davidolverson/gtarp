#!/usr/bin/env bash
# lab6 run helper (Git Bash on Windows). LAB holds vimp-server/, oxmysql/, mariadb/, secrets/ (root.cnf,
# lab6.cnf, mysql_connection_string.txt) and a running loopback MariaDB. Nothing here prints a secret.
#   labrun.sh fresh RUN GENERATOR [SRCROOT]  drop+recreate lab6, load fixture.sql + upgrade-courier.sql,
#                                             build LAB/RUN, generate citylab with tools/gta6/GENERATOR from SRCROOT
#   labrun.sh boot RUN TAG MARKERS [auto]    start RUN unelevated (explorer.exe), test mode with the
#                                             comma-separated PASS MARKERS; waits for the verdict, prints the
#                                             wrapper's real exit code. Without 'auto' the server stays up
#                                             after P6_OPERATOR_READY until: labrun.sh stop RUN
#   labrun.sh stop RUN                       send STOP and wait for the verdict
#   labrun.sh evidence RUN TAG SQL           evidence.ps1 into LAB/RUN/evidence-TAG.txt
set -euo pipefail
LAB=${LAB:-/c/Users/Mgtda/Projects/gtarp-lab6}
WLAB=$(cygpath -w "$LAB")
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../../.." && pwd)
MYSQL=$(ls "$LAB"/mariadb/*/bin/mariadb.exe | head -1)
PY=$(python -I -c "import sys;print(sys.executable)")
cmd=$1; shift
case $cmd in
fresh)
  run=$1 gen=$2 src=${3:-$REPO}
  # FiveM cut phase 2: refuse before touching the DB if the lab reads the FiveM override layer
  (cd "$src" && "$PY" -I tools/gta6/check_lab_sources.py) || { echo "fresh: lab source guard failed"; exit 1; }
  "$MYSQL" --defaults-file="$WLAB\\secrets\\root.cnf" -e "DROP DATABASE IF EXISTS lab6; CREATE DATABASE lab6 CHARACTER SET utf8mb4;"
  "$MYSQL" --defaults-file="$WLAB\\secrets\\lab6.cnf" < "$src/tools/gta6/fixture.sql"
  "$MYSQL" --defaults-file="$WLAB\\secrets\\lab6.cnf" < "$src/tools/gta6/upgrade-courier.sql"
  R=$LAB/$run; rm -rf "$R"; mkdir "$R"
  cp -r "$LAB"/vimp-server/VI-MP-server-*/. "$R"/
  rm -rf "$R/server/resources/oxmysql"; cp -r "$LAB/oxmysql/oxmysql" "$R/server/resources/oxmysql"
  printf '%s\n' '# lab6 private city test: loopback only, never listed' 'endpoint_add_udp "127.0.0.1:7788"' \
    'endpoint_add_tcp "127.0.0.1:7788"' 'set sv_hostname "lab6 private"' 'set sv_master 0' 'set vimp_js 1' 'set palm6_store_platform vimp' \
    'add_ace identifier.discord:100000000000000063 palm6.store.staff allow' 'add_principal identifier.discord:100000000000000061 group.lab6staff' 'add_ace group.lab6staff palm6.store.staff allow' \
    'set vimp_server_log "on"' 'exec private.cfg' 'ensure oxmysql' 'ensure citylab' > "$R/server/server.cfg"
  "$PY" -I -c "import pathlib,sys;s=pathlib.Path(sys.argv[1]).read_text().strip();pathlib.Path(sys.argv[2]).write_text('set mysql_connection_string \"'+s+'\"\n')" \
    "$WLAB\\secrets\\mysql_connection_string.txt" "$(cygpath -w "$R/server/private.cfg")"
  (cd "$src" && "$PY" -I "tools/gta6/$gen" "$(cygpath -w "$R/server/resources/citylab")")
  echo "built $run with $gen from $(git -C "$src" rev-parse --short HEAD 2>/dev/null || echo "$src")" ;;
boot)
  run=$1 tag=$2 markers=$3 auto=${4:-}
  R=$LAB/$run; W=$(cygpath -w "$R")
  flag=""; [ "$auto" = auto ] && flag="--auto-stop"
  rm -f "$R/verdict.txt" "$R/wrapper-rc-$tag.txt"
  printf '@echo off\r\n"%s" -I "%s" "%s" "%s\\%s.log" --expect %s %s\r\n> "%s\\wrapper-rc-%s.txt" echo wrapper_rc=%%ERRORLEVEL%%\r\n' \
    "$(cygpath -w "$PY")" "$(cygpath -w "$HERE/srvwrap.py")" "$W" "$W" "$tag" "$markers" "$flag" "$W" "$tag" > "$R/boot-$tag.cmd"
  powershell -NoProfile -Command "explorer.exe '$W\\boot-$tag.cmd'"
  for _ in $(seq 1 120); do
    [ -f "$R/wrapper-rc-$tag.txt" ] && break
    grep -q P6_OPERATOR_READY "$R/$tag.log" 2>/dev/null && [ "$auto" != auto ] && break
    sleep 2
  done
  grep -E 'LAB_|P6_OPERATOR|\] error: |SCRIPT ERROR|_FAIL|\[wrapper\] (VERDICT|failure|stopping)' "$R/$tag.log" || true
  [ -f "$R/wrapper-rc-$tag.txt" ] && cat "$R/wrapper-rc-$tag.txt" || echo "running (P6_OPERATOR_READY); stop with: labrun.sh stop $run" ;;
stop)
  run=$1; R=$LAB/$run
  echo STOP >> "$R/console.in"
  for _ in $(seq 1 30); do ls "$R"/wrapper-rc-*.txt >/dev/null 2>&1 && [ -f "$R/verdict.txt" ] && break; sleep 1; done
  sleep 1; grep -h VERDICT "$R"/*.log | tail -1; cat "$(ls -t "$R"/wrapper-rc-*.txt | head -1)" ;;
evidence)
  run=$1 tag=$2 sql=$3
  powershell -NoProfile -ExecutionPolicy Bypass -File "$(cygpath -w "$HERE/evidence.ps1")" -Lab "$WLAB" \
    -Out "$(cygpath -w "$LAB/$run")\\evidence-$tag.txt" -Label "$run $tag live" -Sql "$sql"
  grep -E '^## PID|LISTEN|^UDP|bind_address' "$LAB/$run/evidence-$tag.txt" ;;
*) echo "unknown command $cmd" >&2; exit 2 ;;
esac
