#!/usr/bin/env python3
"""Servidor local do KauaOS (127.0.0.1): serve a interface e dá acesso real ao sistema.
Protegido por token aleatório (injetado na página), checagem de Host e de Origin."""
import glob, http.server, json, os, re, secrets, shlex, shutil, subprocess, urllib.parse
ROOT, PORT = os.environ.get('KOS_ROOT', '/usr/share/kauaos'), 8765
TOKEN = secrets.token_urlsafe(24)
ENV = dict(os.environ, DISPLAY=os.environ.get('DISPLAY', ':0'))
HOSTS = (f'127.0.0.1:{PORT}', f'localhost:{PORT}')
ORIGINS = (None,) + tuple('http://' + h for h in HOSTS)
live = lambda: os.path.exists('/run/live') or os.path.exists('/lib/live/mount')
P = lambda p: os.path.abspath(os.path.expanduser(p or '~'))

def sh(cmd, t=8):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=t)
        return r.returncode, (r.stdout + r.stderr)
    except Exception as e:
        return 1, str(e)

def run(cmd, cwd):
    d = P(cwd) if os.path.isdir(P(cwd)) else P('~')
    script = f'cd {shlex.quote(d)}; {cmd}\n__rc=$?; echo "__KOS_CWD__$(pwd)"; exit $__rc'
    try:
        r = subprocess.run(['bash', '-c', script], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30, env=ENV)
        out, code = r.stdout, r.returncode
    except subprocess.TimeoutExpired as e:
        out, code = (e.stdout or '') + '\n[tempo esgotado: 30s]\n', 124
    m = re.search(r'__KOS_CWD__(.*)\n?$', out)
    cwd2 = m.group(1) if m else d
    return {'out': (out[:m.start()] if m else out)[:100000], 'code': code, 'cwd': cwd2}

def sysinfo():
    o = {}
    n = os.cpu_count() or 1
    o['load'] = f'{min(100, os.getloadavg()[0] / n * 100):.0f}%'
    try:
        mem = {l.split()[0].rstrip(':'): int(l.split()[1]) for l in open('/proc/meminfo') if len(l.split()) > 1 and l.split()[1].isdigit()}
        o['ram'] = f"{(mem['MemTotal'] - mem['MemAvailable']) / 1048576:.1f} / {mem['MemTotal'] / 1048576:.1f} GB"
    except Exception: o['ram'] = 'n/d'
    try:
        t = [int(open(p).read()) / 1000 for p in glob.glob('/sys/class/thermal/thermal_zone*/temp')]
        o['temp'] = f'{max(t):.0f} °C' if t else 'n/d'
    except Exception: o['temp'] = 'n/d'
    d = shutil.disk_usage('/'); o['disk'] = f'{d.used / 1e9:.0f} / {d.total / 1e9:.0f} GB'
    try:
        u = float(open('/proc/uptime').read().split()[0]); o['up'] = f'{int(u // 3600)}h {int(u % 3600 // 60)}min'
    except Exception: o['up'] = 'n/d'
    return o

def vol_get():
    for c in (['pactl', 'get-sink-volume', '@DEFAULT_SINK@'], ['amixer', 'sget', 'Master']):
        m = re.search(r'(\d+)%', sh(c, 3)[1])
        if m: return int(m.group(1))

def vol_set(v):
    v = max(0, min(100, int(v)))
    if sh(['pactl', 'set-sink-volume', '@DEFAULT_SINK@', f'{v}%'], 3)[0]: sh(['amixer', 'sset', 'Master', f'{v}%'], 3)

def wifi_list():
    cur, seen = None, {}
    for line in sh(['nmcli', '-t', '-f', 'ACTIVE,SSID,SIGNAL,SECURITY', 'dev', 'wifi', 'list'], 15)[1].splitlines():
        p = [x.replace('\\:', ':') for x in re.split(r'(?<!\\):', line)]
        if len(p) < 4 or not p[1]: continue
        if p[0] == 'yes': cur = p[1]
        if p[1] not in seen or int(p[2] or 0) > seen[p[1]]['signal']:
            seen[p[1]] = {'ssid': p[1], 'signal': int(p[2] or 0), 'secure': bool(p[3].strip())}
    return {'current': cur, 'networks': sorted(seen.values(), key=lambda n: -n['signal'])}

class H(http.server.BaseHTTPRequestHandler):
    def send(self, code, obj, ct='application/json'):
        b = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code); self.send_header('Content-Type', ct); self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(b)
    def ok(self, need_token=True):
        if self.headers.get('Host') not in HOSTS or self.headers.get('Origin') not in ORIGINS: return False
        return (not need_token) or self.headers.get('X-KOS-Token') == TOKEN
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query); g = lambda k: (q.get(k) or [''])[0]
        if not self.ok(False): return self.send(403, {'error': 'proibido'})
        if u.path in ('/', '/index.html'):
            return self.send(200, open(ROOT + '/index.html', 'rb').read().replace(b'content="__KOS_TOKEN__"', b'content="' + TOKEN.encode() + b'"'), 'text/html; charset=utf-8')
        if u.path == '/api/status': return self.send(200, {'live': live(), 'local': True})
        if not self.ok(): return self.send(403, {'error': 'token inválido'})
        try:
            if u.path == '/api/sys': return self.send(200, sysinfo())
            if u.path == '/api/volume': return self.send(200, {'v': vol_get()})
            if u.path == '/api/wifi': return self.send(200, wifi_list())
            if u.path == '/api/fs':
                p = P(g('path'))
                it = [{'name': e.name, 'dir': e.is_dir()} for e in os.scandir(p) if not e.name.startswith('.')]
                it.sort(key=lambda x: (not x['dir'], x['name'].lower()))
                return self.send(200, {'path': p, 'items': it[:500]})
            if u.path == '/api/file':
                p = P(g('path'))
                if os.path.getsize(p) > 1048576: return self.send(200, {'error': 'arquivo maior que 1 MB'})
                return self.send(200, {'content': open(p, encoding='utf-8', errors='replace').read()})
        except Exception as e:
            return self.send(200, {'error': str(e)})
        self.send(404, {})
    def do_POST(self):
        if not self.ok(): return self.send(403, {'error': 'proibido'})
        a = self.path.removeprefix('/api/')
        try:
            d = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            if a == 'exec': return self.send(200, run(str(d.get('cmd', '')), d.get('cwd', '~')))
            if a == 'volume': vol_set(d['v']); return self.send(200, {'v': vol_get()})
            if a == 'wifi':
                c = ['nmcli', 'dev', 'wifi', 'connect', d['ssid']] + (['password', d['password']] if d.get('password') else [])
                rc, out = sh(c, 40); return self.send(200, {} if rc == 0 else {'error': out.strip()})
            if a == 'browser':
                if not re.match(r'https?://', d.get('url', '')): return self.send(200, {'error': 'URL inválida'})
                subprocess.Popen(['chromium', '--new-window', d['url']], env=ENV); return self.send(200, {})
            if a == 'file':
                open(P(d['path']), 'w', encoding='utf-8').write(d.get('content', '')); return self.send(200, {})
            if a == 'fs':
                p = P(d['path'])
                if p in ('/', P('~')): return self.send(200, {'error': 'caminho protegido'})
                if d['op'] == 'mkdir': os.makedirs(p, exist_ok=True)
                elif d['op'] == 'touch': open(p, 'a').close()
                elif d['op'] == 'rm': shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
                return self.send(200, {})
            if a == 'install' and live(): subprocess.Popen(['sudo', '-E', 'calamares'], env=ENV); return self.send(200, {})
            if a == 'reboot': subprocess.Popen(['sudo', 'systemctl', 'reboot']); return self.send(200, {})
            if a == 'poweroff': subprocess.Popen(['sudo', 'systemctl', 'poweroff']); return self.send(200, {})
        except Exception as e:
            return self.send(200, {'error': str(e)})
        self.send(404, {})
    def log_message(self, *a): pass

http.server.ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
