"""RescueNet: storage, heartbeats, delivery and LoRa transport."""
import json
import sqlite3
import time
import threading
import uuid
from pathlib import Path
from urllib.request import Request, urlopen
from lora import SerialRadio, ACK_TIMEOUT

MAX_BYTES = 120
MAX_ATTEMPTS = 3


def http_json(url, payload=None):
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    req = Request(url, data=data, headers={'Content-Type': 'application/json'})
    with urlopen(req, timeout=1) as response:
        return json.load(response)


class Node:
    def __init__(self, zone, peer, db, simulation=False, radio_dir=None, radio_port="auto", radio=None):
        self.zone = zone
        self.other = 'B' if zone == 'A' else 'A'
        self.peer = peer.rstrip('/')
        self.db = Path(db)
        self.db.parent.mkdir(parents=True, exist_ok=True)
        self.simulation = simulation
        self.radio_dir = Path(radio_dir or 'runtime/radio').resolve()
        if simulation:
            self.radio_dir.mkdir(parents=True, exist_ok=True)
        self.mesh_enabled = True
        self.radio_enabled = simulation
        self.radio = None if simulation else (radio if radio is not None else SerialRadio(zone, radio_port))
        self.mode = 'CHECKING'
        self.failures = self.successes = 0
        self.rtt = None
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        with self.connect() as conn:
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY, source TEXT, destination TEXT,
                    body TEXT, priority TEXT, created REAL, received REAL,
                    status TEXT, transport TEXT, attempts INTEGER DEFAULT 0,
                    next_try REAL DEFAULT 0, delivered REAL);
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, ts REAL, detail TEXT);
            ''')
        self.log('Gateway iniciado. A verificar a ligação entre zonas.')

    def connect(self):
        conn = sqlite3.connect(self.db, timeout=5)
        conn.row_factory = sqlite3.Row
        return conn

    def log(self, detail):
        with self.connect() as conn:
            conn.execute('INSERT INTO events(ts,detail) VALUES (?,?)', (time.time(), detail))

    def start(self):
        self.thread = threading.Thread(target=self.worker, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if hasattr(self, 'thread'):
            self.thread.join(timeout=5)
        if self.radio is not None:
            self.radio.close()

    def worker(self):
        next_heartbeat = 0
        while not self.stop_event.is_set():
            try:
                self.read_radio()
                if time.monotonic() >= next_heartbeat:
                    self.heartbeat()
                    next_heartbeat = time.monotonic() + 2
                self.process_queue()
            except Exception as exc:
                self.log(f'Erro de processamento: {exc}')
            self.stop_event.wait(.2)

    def heartbeat(self):
        start = time.monotonic()
        try:
            if not self.mesh_enabled:
                raise OSError('Mesh interrompida')
            reply = http_json(self.peer + '/peer/health')
            if reply.get('zone') != self.other:
                raise OSError('Zona remota incorreta')
            ok = True
        except Exception:
            ok = False
        with self.lock:
            old = self.mode
            if ok:
                self.failures = 0
                self.successes += 1
                self.rtt = round((time.monotonic() - start) * 1000, 1)
                if self.successes >= 2:
                    self.mode = 'MESH'
            else:
                self.successes = 0
                self.failures += 1
                self.rtt = None
                if self.failures >= 3:
                    self.mode = 'LORA' if self.radio_enabled else 'OFFLINE'
            if old in ('LORA', 'OFFLINE') and self.mode != 'MESH':
                self.mode = 'LORA' if self.radio_enabled else 'OFFLINE'
            if self.mode != old:
                self.log(f'Modo: {old} → {self.mode}')
                if self.mode == 'MESH' and self.radio is not None:
                    self.radio.data_queue.clear()  # Do not keep sending DATA via LoRa after recovery.
                # A different path becomes available: retry the retained backlog.
                if self.mode in ('MESH', 'LORA'):
                    with self.connect() as conn:
                        conn.execute("UPDATE messages SET attempts=0,next_try=0,status='pending' WHERE source=? AND status!='delivered'", (self.zone,))

    def submit(self, body, priority):
        if not isinstance(body, str) or not body.strip() or len(body.strip().encode('utf-8')) > MAX_BYTES:
            raise ValueError(f'A mensagem deve conter entre 1 e {MAX_BYTES} bytes UTF-8.')
        if priority not in ('normal', 'sos'):
            raise ValueError('Prioridade inválida.')
        mid = uuid.uuid4().hex
        with self.connect() as conn:
            conn.execute('INSERT INTO messages(id,source,destination,body,priority,created,status) VALUES (?,?,?,?,?,?,?)',
                         (mid,self.zone,self.other,body.strip(),priority,time.time(),'pending'))
        self.log(f'Mensagem {mid[:8]} adicionada à fila.')
        return mid

    def receive(self, msg, transport):
        # Only acknowledge a valid message after the SQLite transaction commits.
        mid = msg.get('id', '')
        if not isinstance(mid, str) or len(mid) != 32 or any(c not in '0123456789abcdef' for c in mid):
            raise ValueError('ID inválido')
        body = msg.get('body')
        if msg.get('source') != self.other or msg.get('destination') != self.zone:
            raise ValueError('Zona inválida')
        if not isinstance(body, str) or not body.strip() or len(body.encode('utf-8')) > MAX_BYTES:
            raise ValueError('Mensagem inválida')
        if msg.get('priority') not in ('normal', 'sos'):
            raise ValueError('Prioridade inválida')
        with self.connect() as conn:
            result = conn.execute('INSERT OR IGNORE INTO messages(id,source,destination,body,priority,created,received,status,transport) VALUES (?,?,?,?,?,?,?,?,?)',
                         (mid,self.other,self.zone,body,msg['priority'],float(msg['created']),time.time(),'received',transport))
            inserted = result.rowcount == 1
            if not inserted:
                old = conn.execute('SELECT source,destination,body,priority FROM messages WHERE id=?',(mid,)).fetchone()
                if tuple(old) != (self.other,self.zone,body,msg['priority']):
                    raise ValueError('ID reutilizado com dados diferentes')
        if inserted:
            self.log(f'Mensagem {mid[:8]} recebida por {transport}.')
        return {'ack': mid, 'zone': self.zone}

    def acknowledge(self, mid, transport):
        with self.connect() as conn:
            result = conn.execute("UPDATE messages SET status='delivered',transport=?,delivered=? WHERE id=? AND source=? AND status!='delivered'", (transport,time.time(),mid,self.zone))
        if result.rowcount:
            if self.radio is not None:
                self.radio.cancel_message(mid)
            self.log(f'ACK {mid[:8]} confirmado por {transport}.')

    def process_queue(self):
        with self.lock:
            mode = self.mode
            if mode not in ('MESH','LORA'):
                return
            if mode == 'MESH' and not self.mesh_enabled or mode == 'LORA' and not self.radio_enabled:
                return
        if mode == 'LORA' and self.radio is not None and not self.radio.can_queue:
            return  # Do not count attempts while serial fragments are still queued.
        retry_delay = (ACK_TIMEOUT + (7 if self.zone == 'B' else 0)) if mode == 'LORA' and self.radio is not None else 4
        with self.connect() as conn:
            msg = conn.execute("SELECT * FROM messages WHERE source=? AND status IN ('pending','sending') AND next_try<=? ORDER BY CASE priority WHEN 'sos' THEN 0 ELSE 1 END, created LIMIT 1", (self.zone,time.time())).fetchone()
            if not msg:
                return
            if msg['attempts'] >= MAX_ATTEMPTS:
                conn.execute("UPDATE messages SET status='queued' WHERE id=?", (msg['id'],))
                return
            conn.execute("UPDATE messages SET status='sending',attempts=attempts+1,next_try=?,transport=? WHERE id=?",(time.time()+retry_delay,mode,msg['id']))
        packet = {key:msg[key] for key in ('id','source','destination','body','priority','created')}
        try:
            if mode == 'MESH':
                ack = http_json(self.peer + '/peer/message', packet)
                if ack.get('ack') == msg['id'] and ack.get('zone') == self.other:
                    self.acknowledge(msg['id'],mode)
            elif mode == 'LORA':
                self.radio_send({'type':'message','payload':packet})
        except Exception:
            pass  # The message remains persistent and is retried up to the configured limit.

    def radio_send(self, frame):
        if not self.radio_enabled:
            raise OSError('Rádio indisponível')
        if self.radio is not None:
            if frame['type'] == 'message':
                self.radio.queue_message(frame['payload'])
            elif frame['type'] == 'ack':
                self.radio.queue_ack(frame['payload']['ack'])
            return
        target = self.radio_dir / f'{self.other}-{uuid.uuid4().hex}.json'
        temp = target.with_suffix('.tmp')
        temp.write_text(json.dumps(frame), encoding='utf-8')
        temp.replace(target)

    def read_radio(self):
        if self.radio is not None:
            frames = self.radio.poll()
            with self.lock:
                connected = self.radio.connected
                if connected != self.radio_enabled:
                    self.radio_enabled = connected
                    self.log('LoRa: porta USB disponível.' if connected else 'LoRa: porta USB indisponível.')
            for frame in frames:
                try:
                    if frame['type'] == 'message':
                        ack = self.receive(frame['payload'], 'LORA')
                        self.radio.queue_ack(ack['ack'])
                    elif frame['type'] == 'ack' and frame['payload'].get('zone') == self.other:
                        self.acknowledge(frame['payload']['ack'], 'LORA')
                except (ValueError, KeyError, TypeError) as exc:
                    self.log(f'RCP: {exc}')
            return
        for path in self.radio_dir.glob(f'{self.zone}-*.json'):
            try:
                frame = json.loads(path.read_text(encoding='utf-8'))
                # Simulation: a disabled receiver drops frames, not a radio delivery guarantee.
                if self.radio_enabled:
                    if frame['type'] == 'message':
                        ack = self.receive(frame['payload'],'LORA')
                        self.radio_send({'type':'ack','payload':ack})
                    elif frame['type'] == 'ack' and frame['payload'].get('zone') == self.other:
                        self.acknowledge(frame['payload']['ack'],'LORA')
            except (OSError,ValueError,KeyError,TypeError):
                pass
            finally:
                path.unlink(missing_ok=True)

    def set_link(self, link, enabled):
        if not self.simulation or link not in ('mesh','radio') or not isinstance(enabled,bool):
            raise ValueError('Controlo disponível apenas no simulador.')
        with self.lock:
            setattr(self, link+'_enabled', enabled)
            self.log(f'Simulação: {link} {"ligado" if enabled else "desligado"}.')
            if enabled:
                with self.connect() as conn:
                    conn.execute("UPDATE messages SET attempts=0,next_try=0,status='pending' WHERE source=? AND status='queued'",(self.zone,))

    def retry(self):
        with self.connect() as conn:
            conn.execute("UPDATE messages SET attempts=0,next_try=0,status='pending' WHERE source=? AND status='queued'",(self.zone,))

    def snapshot(self):
        with self.lock, self.connect() as conn:
            messages = [dict(row) for row in conn.execute('SELECT * FROM messages ORDER BY created DESC LIMIT 100')]
            events = [dict(row) for row in conn.execute('SELECT ts,detail FROM events ORDER BY id DESC LIMIT 12')]
            counts = {row['status']:row['n'] for row in conn.execute('SELECT status,COUNT(*) n FROM messages GROUP BY status')}
            return dict(zone=self.zone, other=self.other, simulation=self.simulation, mode=self.mode,
                        mesh_enabled=self.mesh_enabled, radio_enabled=self.radio_enabled, failures=self.failures,
                        successes=self.successes, rtt=self.rtt, messages=messages,events=events,counts=counts,
                        radio=self.radio.status() if self.radio is not None else None)

    def dispatch(self, method, path, data=None):
        """Shared HTTP API, used by Flask and the dependency-free local preview."""
        data = data or {}
        try:
            if method == 'GET' and path == '/api/state':
                return 200,self.snapshot()
            if method == 'GET' and path == '/peer/health':
                return (200,{'zone':self.zone}) if self.mesh_enabled else (503,{'error':'Mesh indisponível'})
            if method == 'POST' and path == '/peer/message':
                if not self.mesh_enabled:
                    return 503,{'error':'Mesh indisponível'}
                return 200,self.receive(data,'MESH')
            if method == 'POST' and path == '/api/messages':
                return 201,{'id':self.submit(data.get('body'),data.get('priority','normal'))}
            if method == 'POST' and path == '/api/link':
                self.set_link(data.get('link'),data.get('enabled'))
                return 200,{'ok':True}
            if method == 'POST' and path == '/api/retry':
                self.retry()
                return 200,{'ok':True}
            return 404,{'error':'Rota inexistente'}
        except (ValueError,TypeError,KeyError,AttributeError) as exc:
            return 400,{'error':str(exc)}
