#!/usr/bin/env python3
"""Servidor local do KauaOS (127.0.0.1): serve a interface e dá acesso real ao sistema.
Protegido por token aleatório (injetado na página), checagem de Host e de Origin."""
import glob, hashlib, http.server, json, os, re, secrets, shlex, shutil, subprocess, threading, time, urllib.parse
ROOT, PORT = os.environ.get('KOS_ROOT', '/usr/share/kauaos'), int(os.environ.get('KOS_PORT', '8765'))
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


# ---------------- Armazenamento persistente criptografado (LUKS) ----------------
DRY = os.environ.get('KOS_PERSIST_DRY')  # modo de teste: usa pastas comuns, sem LUKS
HOME = os.path.expanduser('~')
PART, VOL, MAP, DIRN = '/mnt/ventoy', '/mnt/kauaos-persist', 'kauaos-persist', 'KauaOS-persistencia'
DOCS = ['Documentos', 'Downloads', 'Imagens', 'Desktop']
ST = {'unlocked': False, 'items': {}, 'stop': None, 'progress': ''}
LOG = '/tmp/kauaos-persist.log'
def plog(m):
    ST['progress'] = m
    try: open(LOG, 'a').write(time.strftime('%H:%M:%S ') + m + '\n')
    except Exception: pass
UG = f'{os.getuid()}:{os.getgid()}'
PROF = os.path.join(HOME, '.config', 'kauaos-chromium')
ENTRADA = '--user-data-dir=/tmp/kos-entrada'
SESS = {'started': False}
VOLP = os.path.join(DRY, 'vol') if DRY else VOL

def sudo(cmd, inp=None, t=600):
    try:
        r = subprocess.run(['sudo', '-n'] + cmd, input=inp, capture_output=True, timeout=t)
        return r.returncode, (r.stdout + r.stderr).decode(errors='replace')
    except Exception as e:
        return 1, str(e)

def find_part():
    rc, out = sh(['lsblk', '-J', '-o', 'NAME,PATH,LABEL,FSTYPE'], 8)
    try: devs = json.loads(out)['blockdevices']
    except Exception: return None
    def walk(ds):
        for d in ds:
            if (d.get('label') or '').lower() in ('ventoy', 'kauaos-data') and d.get('fstype'): yield d
            yield from walk(d.get('children') or [])
    return next(walk(devs), None)

def mount_part(d):
    if os.path.ismount(PART): return True
    sudo(['mkdir', '-p', PART])
    for o in (f'uid={os.getuid()},gid={os.getgid()},umask=022', 'rw'):
        if sudo(['mount', '-o', o, d['path'], PART])[0] == 0: return True
    return False

def pbase():
    return os.path.join(DRY, 'part') if DRY else os.path.join(PART, DIRN)

def pstatus():
    s = {'available': False, 'has_volume': False, 'unlocked': ST['unlocked'], 'login': '', 'items': ST['items'], 'max_gb': 0}
    if DRY:
        s['available'], s['max_gb'] = True, 16
    else:
        if not ST['unlocked'] and os.path.ismount(VOL) and os.path.exists('/dev/mapper/' + MAP):
            ST['unlocked'] = s['unlocked'] = True
            try: ST['items'] = s['items'] = json.load(open(VOL + '/persist.json'))
            except Exception: pass
        d = find_part()
        if not d:
            s['reason'] = 'Nenhum pendrive Ventoy encontrado. Use o KauãOS a partir de um pendrive preparado com Ventoy.'; return s
        if not mount_part(d):
            s['reason'] = 'Não consegui abrir a partição de dados do pendrive.'; return s
        s['max_gb'] = int(shutil.disk_usage(PART).free / 1e9) - 1
        if s['max_gb'] < 1:
            s['reason'] = 'Pouco espaço livre no pendrive (mínimo de uns 2 GB).'; return s
        s['available'] = True
    mp = os.path.join(pbase(), 'meta.json')
    if os.path.exists(mp):
        s['has_volume'] = True
        try: s['login'] = json.load(open(mp)).get('login', '')
        except Exception: pass
    return s

def papply(items):
    if DRY: return
    if items.get('docs'):
        for d in DOCS:
            src, dst = os.path.join(VOL, 'home', d), os.path.join(HOME, d)
            sudo(['mkdir', '-p', src])
            if not os.listdir(src) and os.path.isdir(dst): sudo(['rsync', '-a', dst + '/', src + '/'])
            sudo(['chown', '-R', UG, src]); sudo(['mkdir', '-p', dst]); sudo(['mount', '--bind', src, dst])
    if items.get('cfg'):
        src, dst = os.path.join(VOL, 'chromium'), PROF
        sudo(['mkdir', '-p', src]); sudo(['chown', UG, src]); sudo(['mkdir', '-p', dst]); sudo(['mount', '--bind', src, dst])
    if items.get('wifi'):
        nm = '/etc/NetworkManager/system-connections/'
        sudo(['mkdir', '-p', VOL + '/wifi']); sudo(['rsync', '-a', VOL + '/wifi/', nm]); sudo(['nmcli', 'connection', 'reload'])
        ev = ST['stop'] = threading.Event()
        def loop():
            while not ev.is_set():
                sudo(['rsync', '-a', '--delete', nm, VOL + '/wifi/'], t=60); ev.wait(20)
        threading.Thread(target=loop, daemon=True).start()

def punapply():
    if ST['stop']: ST['stop'].set(); ST['stop'] = None
    if DRY: return
    if ST['items'].get('wifi'): sudo(['rsync', '-a', '--delete', '/etc/NetworkManager/system-connections/', VOL + '/wifi/'], t=60)
    for d in DOCS: sudo(['umount', '-l', os.path.join(HOME, d)])
    sudo(['umount', '-l', PROF])

def pfail(msg):
    time.sleep(1); return {'error': msg}

def pcreate(login, pw, size, items):
    login = (login or '').strip()[:32]
    if not login or len(pw or '') < 6: return {'error': 'Informe um login e uma senha com pelo menos 6 caracteres.'}
    st = pstatus()
    if not st['available']: return {'error': st.get('reason', 'Indisponível.')}
    if st['has_volume']: return {'error': 'Este pendrive já tem um armazenamento persistente.'}
    size = max(1, min(int(size or 2), st['max_gb'])); base = pbase(); meta = {'login': login, 'created': time.time(), 'size_gb': size}
    if DRY:
        os.makedirs(base, exist_ok=True); os.makedirs(VOLP, exist_ok=True)
        meta['pw'] = hashlib.sha256(pw.encode()).hexdigest()
    else:
        sudo(['mkdir', '-p', base]); sudo(['chown', UG, base]); f = base + '/volume.luks'
        plog(f'1/5 Reservando {size} GB no pendrive (pode levar alguns minutos)...')
        rc, o = sudo(['fallocate', '-l', f'{size}G', f])
        if rc: rc, o = sudo(['truncate', '-s', f'{size}G', f])
        if rc: return {'error': 'Falha ao reservar espaço: ' + o[-200:]}
        pb = pw.encode()
        steps = [('2/5 Criando a criptografia...', ['cryptsetup', 'luksFormat', '--batch-mode', '--type', 'luks2', '--pbkdf', 'argon2id', '--pbkdf-memory', '262144', '--iter-time', '1000', '--key-file=-', f], pb),
                 ('3/5 Abrindo o volume...', ['cryptsetup', 'open', '--key-file=-', f, MAP], pb),
                 ('4/5 Formatando o volume...', ['mkfs.ext4', '-q', '-E', 'lazy_itable_init=1,lazy_journal_init=1', '-L', 'kauaos-persist', '/dev/mapper/' + MAP], None),
                 ('5/5 Montando...', ['mkdir', '-p', VOL], None), ('5/5 Montando...', ['mount', '/dev/mapper/' + MAP, VOL], None), ('5/5 Montando...', ['chown', UG, VOL], None)]
        for msg, c, i in steps:
            plog(msg); rc, o = sudo(c, i)
            if rc:
                sudo(['umount', '-l', VOL]); sudo(['cryptsetup', 'close', MAP]); sudo(['rm', '-f', f])
                plog('ERRO: ' + o[-200:]); return {'error': 'Falha ao criar o volume criptografado: ' + o[-200:]}
    json.dump(meta, open(os.path.join(base, 'meta.json'), 'w'))
    ST['items'] = items = {k: bool(items.get(k)) for k in ('docs', 'cfg', 'wifi')}; ST['unlocked'] = True
    json.dump(items, open(os.path.join(VOLP, 'persist.json'), 'w')); papply(items); plog('Concluido.')
    return {'ok': True}

def punlock(login, pw):
    st = pstatus()
    if not st['available'] or not st['has_volume']: return {'error': st.get('reason', 'Nenhum armazenamento criado neste pendrive.')}
    if ST['unlocked']: return {'ok': True}
    base = pbase()
    meta = json.load(open(os.path.join(base, 'meta.json')))
    if (login or '').strip().lower() != meta.get('login', '').lower(): return pfail('Login ou senha incorretos.')
    if DRY:
        if hashlib.sha256((pw or '').encode()).hexdigest() != meta.get('pw'): return pfail('Login ou senha incorretos.')
    else:
        rc, o = sudo(['cryptsetup', 'open', '--key-file=-', base + '/volume.luks', MAP], (pw or '').encode())
        if rc: return pfail('Login ou senha incorretos.')
        sudo(['mkdir', '-p', VOL]); rc, o = sudo(['mount', '/dev/mapper/' + MAP, VOL])
        if rc: sudo(['cryptsetup', 'close', MAP]); return {'error': 'Não consegui montar o volume: ' + o[-200:]}
    try: items = json.load(open(os.path.join(VOLP, 'persist.json')))
    except Exception: items = {'docs': True, 'cfg': True, 'wifi': True}
    ST['items'] = items; ST['unlocked'] = True; papply(items)
    return {'ok': True}

def plock():
    if not ST['unlocked']: return {'ok': True}
    punapply()
    if not DRY:
        sudo(['sync']); 
        if sudo(['umount', VOL])[0]: sudo(['umount', '-l', VOL])
        sudo(['cryptsetup', 'close', MAP])
    ST['unlocked'] = False; ST['items'] = {}
    return {'ok': True}

def pitems(items):
    if not ST['unlocked']: return {'error': 'Desbloqueie primeiro.'}
    punapply(); ST['items'] = items = {k: bool(items.get(k)) for k in ('docs', 'cfg', 'wifi')}
    json.dump(items, open(os.path.join(VOLP, 'persist.json'), 'w')); papply(items)
    return {'ok': True}

def psettings(new=None):
    p = os.path.join(VOLP, 'settings.json')
    if not ST['unlocked'] or not ST['items'].get('cfg'): return {'settings': None}
    if new is None:
        try: return {'settings': json.load(open(p))}
        except Exception: return {'settings': None}
    json.dump(new, open(p, 'w')); return {'ok': True}


def session_start():
    if SESS['started']: return {'ok': True}
    SESS['started'] = True
    def go():
        subprocess.run(['pkill', '-f', '--', ENTRADA])
        if os.environ.get('KOS_NO_LAUNCH'): return
        os.makedirs(PROF, exist_ok=True)
        try:
            subprocess.Popen(['chromium', '--user-data-dir=' + PROF, '--password-store=basic', '--lang=pt-BR', '--disable-features=Translate',
                              '--no-first-run', '--no-default-browser-check', '--disable-infobars', '--start-maximized',
                              f'--app=http://127.0.0.1:{PORT}/'], env=ENV)
        except Exception: SESS['started'] = False
    threading.Timer(1.0, go).start()
    return {'ok': True}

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
        pages = {'/': 'index.html', '/index.html': 'index.html', '/entrada': 'entrada.html'}
        if u.path in pages:
            return self.send(200, open(ROOT + '/' + pages[u.path], 'rb').read().replace(b'content="__KOS_TOKEN__"', b'content="' + TOKEN.encode() + b'"'), 'text/html; charset=utf-8')
        if u.path == '/api/status': return self.send(200, {'live': live(), 'local': True})
        if not self.ok(): return self.send(403, {'error': 'token inválido'})
        try:
            if u.path == '/api/sys': return self.send(200, sysinfo())
            if u.path == '/api/volume': return self.send(200, {'v': vol_get()})
            if u.path == '/api/wifi': return self.send(200, wifi_list())
            if u.path == '/api/persist/status': return self.send(200, pstatus())
            if u.path == '/api/persist/progress': return self.send(200, {'step': ST['progress']})
            if u.path == '/api/persist/settings': return self.send(200, psettings())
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
            if a == 'persist/create': return self.send(200, pcreate(d.get('login'), d.get('password'), d.get('size_gb'), d.get('items') or {}))
            if a == 'persist/unlock': return self.send(200, punlock(d.get('login'), d.get('password')))
            if a == 'persist/lock': return self.send(200, plock())
            if a == 'session/start': return self.send(200, session_start())
            if a == 'persist/items': return self.send(200, pitems(d.get('items') or {}))
            if a == 'persist/settings': return self.send(200, psettings(d))
            if a == 'install' and live(): subprocess.Popen(['sudo', '-E', 'calamares'], env=ENV); return self.send(200, {})
            if a in ('reboot', 'poweroff'): plock()
            if a == 'reboot': subprocess.Popen(['sudo', 'systemctl', 'reboot']); return self.send(200, {})
            if a == 'poweroff': subprocess.Popen(['sudo', 'systemctl', 'poweroff']); return self.send(200, {})
        except Exception as e:
            return self.send(200, {'error': str(e)})
        self.send(404, {})
    def log_message(self, *a): pass

http.server.ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
