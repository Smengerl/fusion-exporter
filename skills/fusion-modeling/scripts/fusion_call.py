#!/usr/bin/env python3
"""Run a Fusion script through the Fusion MCP server, with protection against known crashes and a clear diagnosis.

fusion_call.py script.py [ro] [--timeout 45] [--wait 120] [--before helper.py]... [--allow RULE]
fusion_call.py --status      Fusion, port, screen, running call, lock, reservation, disk space
fusion_call.py --reserve MODEL [--minutes 30]   reserve Fusion for this session; repeat to extend
fusion_call.py --release STATE                  end the reservation; STATE: what is open, what is unsaved
fusion_call.py --resume      remove the lock after a crash or hang (check the design first)

Exit: 0 ok, 1 script error, 2 still running, 3 crashed, 4 hangs, 5 not sent at all
"""
import argparse, json, os, re, shutil, subprocess, sys, threading, time, urllib.request, uuid, zipfile
from pathlib import Path

URL = 'http://127.0.0.1:27182/mcp'
CER = Path.home()/'Library/Application Support/Autodesk/CER'
# Folder, file names and keys of the shared state are those of the previous tool, so both see the same reservation.
# shortcut: legacy names, rename once no session uses the old script.
STATE = Path.home()/'.cache/fusion-aufruf'
RESERVATION, LOCK, RUNNING, HANDOVER, LOG = 'belegt.json', 'gesperrt', 'offen.json', 'uebergabe.txt', 'protokoll.txt'
ME = os.environ.get('CLAUDE_CODE_HOST_SESSION_ID') or 'unnamed session'   # also the address for SendMessage
MIN_GB = 5   # below this no modifying calls: Fusion swaps a lot of memory to disk
FORBIDDEN = {   # name: (pattern, reason)
    'joint': (r'\.(rotationValue|slideValue|primarySlideValue|secondarySlideValue|pitchValue|yawValue|rollValue)\s*=(?!=)',
              'Joint value set directly: Fusion crashes if the joint cannot resolve its parts. Use set_joint(joint, value).'),
    'window': (r'\.(messageBox|inputBox|selectEntity|createFileDialog|createFolderDialog)\s*\(',
               'A window waits for a click and blocks Fusion. Use print instead.'),
}
PREAMBLE = '''
def print(*a, **k):
    with open(%(out)r, 'a', encoding='utf-8') as f: f.write(k.get('sep', ' ').join(map(str, a)) + k.get('end', '\\n'))
def set_joint(j, value):
    """Angle in rad or distance in cm. Aborts instead of letting Fusion crash. One joint per call."""
    global _joint
    assert globals().get('_joint') in (None, j.name), 'only one joint per call, already moved: ' + str(_joint)
    for k in ('occurrenceOne', 'occurrenceTwo'):
        try: o = getattr(j, k)
        except Exception: o = None
        assert o, 'NOT MOVED: ' + j.name + ' cannot resolve ' + k + ', setting it would crash Fusion'
    _joint = j.name; m = j.jointMotion
    if hasattr(m, 'rotationValue'): m.rotationValue = value
    else: m.slideValue = value
_joint = None
'''
EPILOGUE = '''
_run = run
def run(_context: str):
    try: _run(_context)
    finally: open(%(done)r, 'w').close()
'''

def pid():
    r = subprocess.run(['pgrep', '-x', 'Autodesk Fusion'], capture_output=True, text=True).stdout.split()
    return int(r[0]) if r else None
def port(): return subprocess.run(['lsof', '-nP', '-iTCP:27182', '-sTCP:LISTEN'], capture_output=True).returncode == 0
def screen_locked():
    return b'"CGSSessionScreenIsLocked"=Yes' in subprocess.run(['ioreg', '-n', 'Root', '-d1'], capture_output=True).stdout.replace(b' ', b'')
def computing(p):
    """Is the process using CPU time? Two measurements 3 s apart."""
    def cpu():
        t = subprocess.run(['ps', '-o', 'time=', '-p', str(p)], capture_output=True, text=True).stdout.strip().replace('-', ':')
        return sum(float(x) * 60**i for i, x in enumerate(reversed(t.split(':')))) if t else 0
    a = cpu(); time.sleep(3); return cpu() - a > 1.5
def wake(p=None):
    """With a locked screen macOS throttles Fusion to priority 4 and scripts stall for minutes. A short pulse lifts that, the lock stays."""
    p = p or pid(); t = subprocess.run(['ps', '-o', 'pri=', '-p', str(p)], capture_output=True, text=True).stdout.strip()
    if t.isdigit() and int(t) < 20: subprocess.run(['caffeinate', '-u', '-t', '2']); return True
    return False
def keep_awake(stop):
    while not stop.wait(4): wake()
def crash(since, cer=CER):
    """Newest report after `since`: top frames of the stack, otherwise None."""
    b = [z for z in cer.glob('*/*/crashLog*.zip') if z.stat().st_mtime >= since - 2]
    if not b: return None
    with zipfile.ZipFile(max(b, key=lambda z: z.stat().st_mtime)) as f: t = f.read(f.namelist()[0]).decode('latin1')
    r = [x[1].split(' + ')[0] for x in re.findall(r'^\s*(\d+)\s+\S+\s+0x\w+\s+(.*)$', t, re.M)]
    i = next((k for k, s in enumerate(r) if '_sigtramp' in s), -1)
    return r[i+1:i+8]
def free_gb(): return shutil.disk_usage(Path.home()).free / 1e9
def swapped():
    t = re.search(r'used = ([\d.]+)M', subprocess.run(['sysctl', '-n', 'vm.swapusage'], capture_output=True, text=True).stdout)
    return f'{float(t[1])/1024:.0f} GB' if t else '?'
def reservation(state=None):
    """The valid reservation or None. Expired ones do not count."""
    try: b = json.loads(((state or STATE)/RESERVATION).read_text(encoding='utf-8'))
    except (OSError, ValueError): return None
    return b if b['bis'] > time.time() else None
def reservation_text(b): return f"{b['modell']}, {'this session' if b['sitzung'] == ME else b['sitzung']}, until {time.strftime('%H:%M', time.localtime(b['bis']))}"
def reserve(model, minutes):
    b = reservation()
    if b and b['sitzung'] != ME: print('NOT RESERVED, taken:', reservation_text(b)); return 5
    d = STATE/RESERVATION; new = {'sitzung': ME, 'modell': model, 'bis': time.time() + minutes*60}
    if not b: d.unlink(missing_ok=True)
    try:
        with open(d, 'w' if b else 'x', encoding='utf-8') as f: json.dump(new, f)
    except FileExistsError: print('NOT RESERVED, another session was faster'); return 5
    print('reserved:', reservation_text(new)); return 0
def release(state):
    b = reservation()
    if b and b['sitzung'] != ME: print('NOT RELEASED, taken:', reservation_text(b)); return 5
    (STATE/HANDOVER).write_text(f"{time.strftime('%Y-%m-%d %H:%M')} {ME}: {state}", encoding='utf-8'); (STATE/RESERVATION).unlink(missing_ok=True); print('released'); return 0
def screen_script(code, allowed=()):
    lines = [(i, z) for i, z in enumerate(code.splitlines(), 1) if not z.lstrip().startswith('#')]
    return [f'line {i} [{n}]: {g}' for n, (m, g) in FORBIDDEN.items() if n not in allowed for i, z in lines if re.search(m, z)]
def diagnose(p0, since, out, done, wait, pid=pid, crash=crash, computing=computing):
    """After a timeout or a dropped connection: 0 done, 2 still running, 3 crashed, 4 hangs."""
    t0 = time.time(); size, moved = -1, t0
    while True:
        if done.exists(): return 0, f'done after {time.time()-since:.0f} s, only after the timeout'
        b = crash(since)   # the report appears before the process ends
        if b or pid() != p0: return 3, 'Fusion CRASHED' + (': ' + ' < '.join(b) if b else ' (process gone, no report)')
        g = out.stat().st_size if out.exists() else 0
        if g != size: size, moved = g, time.time()
        if time.time() - t0 > wait:
            if time.time() - moved < 60: return 2, 'Script is STILL RUNNING, its output grows. Send nothing, look with --status'
            if computing(p0): return 2, 'Script is STILL RUNNING: no output, but Fusion computes. Send nothing, look with --status'
            return 4, f'Fusion HANGS: no output for {time.time()-moved:.0f} s, no CPU load, process alive'
        time.sleep(1)
def send(script, ro, timeout):
    head = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
    def call(method, params, nr=None, limit=8):
        m = {'jsonrpc': '2.0', 'method': method, 'params': params, **({'id': nr} if nr else {})}
        with urllib.request.urlopen(urllib.request.Request(URL, json.dumps(m).encode(), head), timeout=limit) as a:
            if a.headers.get('MCP-Session-Id'): head['MCP-Session-Id'] = a.headers['MCP-Session-Id']
            t = a.read().decode()
        if not nr: return
        if t.lstrip().startswith(('event:', 'data:')):
            return next(e for e in (json.loads(z[5:]) for z in t.splitlines() if z.startswith('data:')) if e.get('id') == nr)
        return json.loads(t)
    call('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'fusion-call', 'version': '1'}}, 1)
    call('notifications/initialized', {})
    return call('tools/call', {'name': 'fusion_mcp_execute', 'arguments': {'featureType': 'script', 'object': {'script': script, 'readOnly': ro}}}, 2, timeout)

def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('script', nargs='?'); a.add_argument('ro', nargs='?'); a.add_argument('--timeout', type=float, default=45); a.add_argument('--wait', type=float, default=120)
    a.add_argument('--before', action='append', default=[]); a.add_argument('--allow', action='append', default=[]); a.add_argument('--status', action='store_true'); a.add_argument('--resume', action='store_true')
    a.add_argument('--reserve', metavar='MODEL'); a.add_argument('--minutes', type=float, default=30); a.add_argument('--release', metavar='STATE')
    o = a.parse_args(); STATE.mkdir(parents=True, exist_ok=True); lock, running = STATE/LOCK, STATE/RUNNING
    if o.reserve: return reserve(o.reserve, o.minutes)
    if o.release: return release(o.release)
    if o.resume: lock.unlink(missing_ok=True); running.unlink(missing_ok=True); print('lock removed'); return 0
    current = json.loads(running.read_text()) if running.exists() else None
    if current and (Path(current['ende']).exists() or pid() != current['pid']): running.unlink(); current = None
    if o.status:
        print('Fusion', pid() or 'not running', '| computing' if pid() and computing(pid()) else '| idle', '| port', 'open' if port() else 'closed', '| screen', 'LOCKED' if screen_locked() else 'free',
              '| running call', current['skript'] if current else 'none', '| lock', lock.read_text() if lock.exists() else 'none')
        b, u = reservation(), STATE/HANDOVER
        print('reservation', reservation_text(b) if b else 'none', '| disk', f'{free_gb():.1f} GB free', '| swapped', swapped())
        if u.exists(): print('last handover', u.read_text(encoding='utf-8'))
        return 0
    if not o.script: a.error('script missing')
    code = Path(o.script).read_text(encoding='utf-8'); why = screen_script(code, o.allow)
    if lock.exists(): why.append('locked after: ' + lock.read_text() + '. Check the design first, then --resume')
    b = reservation()
    if b and b['sitzung'] != ME: why.append('Fusion is taken: ' + reservation_text(b) + '. Ask there with SendMessage')
    if o.ro != 'ro' and 'disk' not in o.allow and free_gb() < MIN_GB: why.append(f'only {free_gb():.1f} GB free, below {MIN_GB} GB no changes. Ask the user to free space')
    if current: why.append(f"previous call is still running in Fusion: {current['skript']}")
    if not pid(): why.append('Fusion is not running (start only after a yes from the user)')
    elif not port(): why.append('MCP port 27182 is closed')
    if why: print('NOT SENT', *why, sep='\n  '); return 5
    k = uuid.uuid4().hex; out, done = STATE/f'{k}.txt', STATE/f'{k}.ende'; w = {'out': str(out), 'done': str(done)}
    script = '\n'.join([PREAMBLE % w] + [f"exec(open({str(Path(v).resolve())!r}, encoding='utf-8').read())" for v in o.before] + [code, EPILOGUE % w])
    p0, since, error = pid(), time.time(), ''
    running.write_text(json.dumps({'skript': o.script, 'pid': p0, 'ende': str(done), 'seit': since}))
    stop = threading.Event(); threading.Thread(target=keep_awake, args=(stop,), daemon=True).start(); wake(p0)
    try:
        r = send(script, o.ro == 'ro', o.timeout); t = json.dumps(r.get('error')) if 'error' in r else '\n'.join(c.get('text', '') for c in r['result'].get('content', []))
        status, text = (0, '') if '"success": true' in t else (1, 'ERROR ' + t)
    except Exception as e:
        status, text = diagnose(p0, since, out, done, o.wait); text += f' ({type(e).__name__} after {o.timeout:.0f} s)' if status else ''
    stop.set()
    if out.exists(): print(out.read_text(encoding='utf-8').rstrip())
    if text: print(text)
    if status != 2: running.unlink(missing_ok=True); [x.unlink(missing_ok=True) for x in (out, done)]
    if status in (3, 4): lock.write_text(f"{time.strftime('%Y-%m-%d %H:%M')} {Path(o.script).name}: {text[:200]}")
    with open(STATE/LOG, 'a') as f: f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {time.time()-since:5.0f} s exit {status} {'ro' if o.ro == 'ro' else 'rw'} {o.script}\n")
    return status
if __name__ == '__main__': sys.exit(main())
