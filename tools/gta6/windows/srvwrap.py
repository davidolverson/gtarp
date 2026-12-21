"""Run vimp-server with a piped console. Usage: python -I srvwrap.py SERVERDIR LOGFILE
Lines appended to SERVERDIR/console.in are sent to the server console. A line 'STOP' sends Ctrl+Break."""
import subprocess,sys,threading,time,pathlib,signal
d=pathlib.Path(sys.argv[1]); log=open(sys.argv[2],'a',encoding='utf-8',buffering=1)
ctl=d/'console.in'; ctl.write_text('')
p=subprocess.Popen([str(d/'vimp-server.exe'),'--cfg','server\\server.cfg','--bind','127.0.0.1:7788'],cwd=d,
  stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
(d/'server.pid').write_text(str(p.pid))
def pump():
    for b in p.stdout: log.write(b.decode('utf-8','replace'))
threading.Thread(target=pump,daemon=True).start()
seen=0
while p.poll() is None:
    lines=ctl.read_text().splitlines()
    for ln in lines[seen:]:
        if ln=='STOP': p.send_signal(signal.CTRL_BREAK_EVENT)
        else: p.stdin.write((ln+'\n').encode()); p.stdin.flush()
        log.write(f'[wrapper] sent console line: {ln.split()[0] if ln else ""}\n')
    seen=len(lines); time.sleep(0.5)
time.sleep(1); log.write(f'[wrapper] server exited rc={p.returncode}\n')
