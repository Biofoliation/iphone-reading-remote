"""One phone, one Wi-Fi interface, two wheel operations. No video session."""
import hashlib
import ipaddress
import re
import secrets
import time

from aiohttp import web
from win32con import WHEEL_DELTA

from remote_system import BASE, atomic, unlocked
from remote_input import apply_gesture

WEB = BASE if (BASE / 'remote.html').is_file() else BASE / 'web'
PAGES = {'/': ('remote.html', 'text/html'), '/remote.css': ('remote.css', 'text/css'),
         '/remote.js': ('remote.js', 'text/javascript')}
PORT = 48320
# Only used between a clean exit and the next launch. A running remote's
# pairing is valid until the user explicitly replaces it.
RESTART_GRACE_SECONDS = 120
PAUSED_AFTER = 12


def operation(text):
    # The phone never supplies a virtual key, button, coordinate or event flag.
    if not isinstance(text, str):
        raise ValueError()
    if text in ('z1', 'z-1'):
        return (WHEEL_DELTA if text == 'z1' else -WHEEL_DELTA), True
    if re.fullmatch(r'w-?[1-9][0-9]{0,2}', text):
        delta = int(text[1:])
        if abs(delta) <= 480:
            return delta, False
    raise ValueError('Unknown gesture')


class Remote:
    def __init__(self, interface, emit=apply_gesture, *, resume_path=None):
        self.interface, self.emit = interface, emit
        self.resume_path = resume_path
        self.locked = False
        self.reset()

    def reset(self):
        self.code = secrets.token_urlsafe(24)
        # A new URL forces a fresh navigation even if Safari reuses an open tab.
        self.version = secrets.token_hex(4)
        self.key = self.peer = self.previous = None
        self.last = self.since = self.count = self.zooms = 0
        self.error = ''

    def digest(self, peer, key):
        return hashlib.sha256(f'{self.host}/{peer}/{key}'.encode()).digest()

    def restore(self):
        # The digest can be used only from the same phone IP on the same host.
        # Check the time once at launch, never on the phone's return.
        path = self.resume_path
        if path is None or not path.exists():
            return
        try:
            stamp, digest = path.read_bytes().split(b'\n', 1)
            remaining = float(stamp) - time.time()
            if 0 < remaining <= RESTART_GRACE_SECONDS and len(digest) == 32:
                self.previous = digest
        except (OSError, ValueError):
            pass
        finally:
            path.unlink(missing_ok=True)

    async def start(self, port=PORT):
        ip = str(self.interface.ip)
        app = web.Application(client_max_size=512)
        for path in PAGES:
            app.router.add_get(path, self.handle, allow_head=False)
        app.router.add_post('/input', self.handle)
        self.runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
        await self.runner.setup()
        try:
            await web.TCPSite(self.runner, ip, port).start()
            self.host = f'{ip}:{self.runner.addresses[0][1]}'
            self.restore()
        except BaseException:
            await self.runner.cleanup()
            raise

    async def stop(self):
        self.locked = True
        await self.runner.cleanup()
        # The quick restart interval starts at exit, even if the phone was idle.
        digest = self.digest(self.peer, self.key) if self.peer else self.previous
        if self.resume_path and digest and unlocked():
            self.resume_path.parent.mkdir(parents=True, exist_ok=True)
            expires = time.time() + RESTART_GRACE_SECONDS
            atomic(self.resume_path, str(expires).encode() + b'\n' + digest)
        self.reset()

    def status(self, renew=False):
        self.locked = not unlocked()
        if renew:
            self.reset()
        if self.locked:
            return 'locked', ''
        if self.peer:
            if time.monotonic() - self.last >= PAUSED_AFTER:
                return 'paused', self.peer
            if self.error:
                return 'error', self.error
            return 'connected', self.peer
        return 'waiting', f'http://{self.host}/?v={self.version}#{self.code}'

    async def handle(self, req):
        if (req.host != self.host or not req.remote or
                ipaddress.ip_address(req.remote) not in self.interface.network):
            raise web.HTTPForbidden()
        if req.path == '/input':
            if req.headers.get('Origin') != 'http://' + self.host or req.content_type != 'application/json':
                raise web.HTTPForbidden()
            try:
                data = await req.json()
                if not isinstance(data, dict):
                    raise ValueError()
                commands = data.get('commands', [])
                if not isinstance(commands, list) or len(commands) > 8:
                    raise ValueError()
                events = [operation(command) for command in commands]
            except (UnicodeError, ValueError, RecursionError):
                raise web.HTTPBadRequest()
            return self.receive(req.remote, data, events)
        name, mime = PAGES[req.path]
        return web.Response(body=(WEB / name).read_bytes(), content_type=mime, headers={
            'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
            'Referrer-Policy': 'no-referrer', 'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
            'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; "
                                       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"})

    def receive(self, peer, data, events):
        # One authenticated request handles pairing, a liveness check or a gesture
        # batch. No open socket or disconnect handshake is needed to resume.
        if self.locked or not unlocked():
            # Suspend input without telling Safari to discard the tab's key.
            return web.Response(status=423, headers={'Cache-Control': 'no-store'})
        key = data.get('key')
        if not isinstance(key, str) or not re.fullmatch('[a-f0-9]{32}', key):
            raise web.HTTPForbidden()
        if self.peer:
            if peer != self.peer or not secrets.compare_digest(self.key, key):
                raise web.HTTPForbidden()
        else:
            code = data.get('code')
            scan = (not events and isinstance(code, str) and code.isascii()
                    and secrets.compare_digest(self.code, code))
            resume = self.previous and secrets.compare_digest(self.previous, self.digest(peer, key))
            if not (scan or resume):
                raise web.HTTPForbidden()
            self.peer, self.key = peer, key
            self.code = self.previous = None

        now = time.monotonic()
        if now - self.since >= 1:
            self.since, self.count, self.zooms = now, 0, 0
        self.last = now
        for delta, zoom in events:
            self.count += 1
            self.zooms += zoom
            if self.count > 180 or (zoom and self.zooms > 20):
                continue
            try:
                self.emit(delta, zoom)
                self.error = ''
            except OSError as exc:
                self.error = str(exc)
                return web.Response(status=409)
        return web.Response(status=204, headers={'Cache-Control': 'no-store'})
