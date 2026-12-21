"""Run vimp-server with a piped console and an exit code that reflects the test.
Usage: python -I srvwrap.py SERVERDIR LOGFILE [--expect M1,M2,...] [--auto-stop] [--timeout SECONDS]

Lines appended to SERVERDIR/console.in go to the server console. A 'STOP' line sends Ctrl+Break.
Without --expect it only runs the server (exit code 0 once the server has exited).
With --expect it is a test run:
  - a failure line (a resource 'error:', SCRIPT ERROR, P6_ACTION_ERROR or a *_FAIL marker) stops the
    server at once;
  - no P6_OPERATOR_READY within --timeout (default 180 s) stops it;
  - with --auto-stop the server stops after P6_OPERATOR_READY, otherwise it waits for STOP
    (so evidence can be captured while it runs).
After the server exits the wrapper exits 0 only if every expected marker appeared, P6_OPERATOR_READY
appeared and no failure line did; otherwise 1. The verdict also goes to the log and to
SERVERDIR/verdict.txt, because a run started through explorer.exe loses the exit code.
The server's own exit code (0xC000013A after Ctrl+Break) is reported but does not decide the verdict.
"""
import argparse, pathlib, re, signal, subprocess, threading, time

ap = argparse.ArgumentParser()
ap.add_argument('serverdir'); ap.add_argument('logfile')
ap.add_argument('--expect', default=''); ap.add_argument('--auto-stop', action='store_true')
ap.add_argument('--timeout', type=float, default=180)
a = ap.parse_args()
d = pathlib.Path(a.serverdir)
expect = [m for m in a.expect.split(',') if m]
testing = bool(expect)
FAIL = re.compile(r'\] error: |SCRIPT ERROR|P6_ACTION_ERROR|\b[A-Z0-9_]+_FAIL\b')
log = open(a.logfile, 'a', encoding='utf-8', buffering=1)
ctl = d / 'console.in'; ctl.write_text('')
(d / 'verdict.txt').unlink(missing_ok=True)
p = subprocess.Popen([str(d / 'vimp-server.exe'), '--cfg', 'server\\server.cfg', '--bind', '127.0.0.1:7788'], cwd=d,
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                     creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
(d / 'server.pid').write_text(str(p.pid))
out, fails, state = [], [], {'ready': False, 'stop': False, 'why': ''}

def stop(why):
    if not state['stop']:
        state['stop'], state['why'] = True, why
        log.write(f'[wrapper] stopping: {why}\n')
        p.send_signal(signal.CTRL_BREAK_EVENT)

def pump():
    for b in p.stdout:
        line = b.decode('utf-8', 'replace')
        log.write(line); out.append(line)
        if not testing: continue
        if FAIL.search(line):
            fails.append(line.strip()); stop('failure line')
        elif 'P6_OPERATOR_READY' in line:
            state['ready'] = True
            if a.auto_stop: stop('ready (auto-stop)')

pumper = threading.Thread(target=pump, daemon=True)
pumper.start()
start, seen = time.time(), 0
while p.poll() is None:
    lines = ctl.read_text().splitlines()
    for ln in lines[seen:]:
        if ln == 'STOP': stop('STOP requested')
        else:
            p.stdin.write((ln + '\n').encode()); p.stdin.flush()
        log.write(f'[wrapper] sent console line: {ln.split()[0] if ln else ""}\n')
    seen = len(lines)
    if testing and not state['ready'] and time.time() - start > a.timeout: stop('timeout before P6_OPERATOR_READY')
    time.sleep(0.5)
# The server has exited; read the rest of its output before judging it (stdout closes with the process).
pumper.join(timeout=30)
if pumper.is_alive(): fails.append('[wrapper] output reader still running 30 s after server exit')
text = ''.join(out)
log.write(f'[wrapper] server exited rc={p.returncode} ({state["why"] or "on its own"})\n')
rc = 0
if testing:
    missing = [m for m in expect + ['P6_OPERATOR_READY'] if m not in text]
    rc = 0 if not missing and not fails else 1
    verdict = f'VERDICT {"PASS" if rc == 0 else "FAIL"} rc={rc} missing={missing} failures={len(fails)}'
    for f in fails[:5]: log.write(f'[wrapper] failure: {f}\n')
    log.write(f'[wrapper] {verdict}\n')
    (d / 'verdict.txt').write_text(verdict + '\n')
raise SystemExit(rc)
