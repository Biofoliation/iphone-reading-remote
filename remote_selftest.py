"""Local tests. Never send input to an actual desktop or bind to Wi-Fi."""
import ctypes as ct
import ipaddress
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import aiohttp
import win32con as wc

import remote
import remote_input


class WindowsInput(unittest.TestCase):
    def setUp(self):
        self.gui = self.enterContext(patch('remote_input.gui'))
        self.gui.GetForegroundWindow.return_value = 31
        self.gui.GetClassName.return_value = 'Chrome_WidgetWin_1'
        self.keys = self.enterContext(patch('remote_input.win32api.GetAsyncKeyState', return_value=0))

    @patch('remote_input.send_input')
    @patch('remote_input.pythoncom.ObjectFromLresult', return_value=None)
    @patch('remote_input.win32com.client.Dispatch')
    def test_word_document(self, dispatch, native, send):
        self.gui.GetClassName.return_value = 'OpusApp'
        self.gui.FindWindowEx.side_effect = [32, 33, 34] * 5
        self.gui.GetWindowRect.return_value = (-300, 10, -100, 510)
        self.gui.SendMessageTimeout.return_value = (1, 111)
        window = dispatch.return_value
        window.Hwnd = 31
        window.View.Zoom = Mock(Percentage=100)
        remote_input.apply_gesture(-120, False)
        self.gui.PostMessage.assert_called_once_with(
            34, wc.WM_MOUSEWHEEL, (-120 & 0xffff) << 16, (260 << 16) | (-200 & 0xffff))
        remote_input.apply_gesture(120, True)
        self.assertEqual(window.View.Zoom.Percentage, 110)
        remote_input.apply_gesture(-120, True)
        self.assertEqual(window.View.Zoom.Percentage, 100)
        window.Hwnd = 999
        remote_input.apply_gesture(120, True)
        self.assertEqual(window.View.Zoom.Percentage, 100)
        self.gui.GetForegroundWindow.side_effect = [31, 999]
        remote_input.apply_gesture(-120, False)
        self.gui.PostMessage.assert_called_once()
        send.assert_not_called()

    @patch('remote_input.send_input')
    def test_wheel_and_ctrl_wheel(self, send):
        send.side_effect = lambda n, events, size: n
        self.assertEqual(ct.sizeof(remote_input.Input), 40 if ct.sizeof(ct.c_void_p) == 8 else 28)
        for text, delta, zoom in [('w-120', -120, False), ('w40', 40, False),
                                  ('z1', 120, True), ('z-1', -120, True)]:
            remote_input.apply_gesture(*remote.operation(text))
            n, events, size = send.call_args.args
            self.assertEqual(n, 3 if zoom else 1)
            self.assertEqual(size, ct.sizeof(remote_input.Input))
            event = events[1 if zoom else 0]
            self.assertEqual(event.type, 0)
            self.assertEqual(event.mouse.dwFlags, wc.MOUSEEVENTF_WHEEL)
            self.assertEqual(ct.c_int32(event.mouse.mouseData).value, delta)
            if zoom:
                self.assertEqual([e.type for e in events], [1, 0, 1])
                for i, flags in [(0, 0), (2, wc.KEYEVENTF_KEYUP)]:
                    self.assertEqual(events[i].key.wVk, wc.VK_LCONTROL)
                    self.assertEqual(events[i].key.dwFlags, flags)
        self.keys.return_value = 0x8000
        remote_input.apply_gesture(120, True)
        self.assertEqual(send.call_count, 4)
        self.keys.return_value = 0
        send.side_effect = [2, 1]
        with self.assertRaises(OSError):
            remote_input.wheel(120, True)
        self.assertEqual(send.call_args.args[1]._obj.key.dwFlags, wc.KEYEVENTF_KEYUP)

    def test_only_two_operations(self):
        for msg in ('w', 'w0', 'w-481', 'w1.5', 'w1234', 'z0', 'z2', 'z1\n', 'key', 'click'):
            with self.assertRaises(ValueError):
                remote.operation(msg)


class Session(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        self.unlocked = self.enterContext(patch('remote.unlocked', return_value=True))
        self.directory = self.enterContext(tempfile.TemporaryDirectory())
        self.memo = Path(self.directory) / 'resume.bin'
        self.key = '1a' * 16
        self.http = await self.enterAsyncContext(aiohttp.ClientSession())
        await self.start(0)
        self.addAsyncCleanup(self.cleanup)

    async def start(self, port):
        self.server = remote.Remote(ipaddress.ip_interface('127.0.0.1/32'),
                                    lambda *event: self.events.append(event), resume_path=self.memo)
        await self.server.start(port)
        self.url = 'http://' + self.server.host

    async def cleanup(self):
        await self.server.stop()

    async def restart(self):
        old = self.url
        port = int(self.server.host.split(':')[1])
        await self.server.stop()
        if self.memo.exists():
            self.assertNotIn(self.key.encode(), self.memo.read_bytes())
        await self.start(port)
        self.assertEqual(self.url, old)

    async def post(self, *commands, code=None, key=None, origin=None):
        data = {'commands': list(commands), 'key': key or self.key, 'code': code}
        async with self.http.post(self.url + '/input', json=data,
                                  headers={'Origin': origin or self.url}) as r:
            return r.status

    async def pair(self):
        status, url = self.server.status()
        self.assertEqual(status, 'waiting')
        code = url.split('#')[1]
        self.assertEqual(await self.post(code=code), 204)
        self.assertEqual(self.server.status()[0], 'connected')
        return code

    async def test_pages_and_gates(self):
        for path in ('/', '/remote.js', '/remote.css'):
            async with self.http.get(self.url + path) as res:
                self.assertEqual(res.status, 200)
                self.assertNotIn(self.server.code, await res.text())
        async with self.http.get(self.url + '/control.js') as res:
            self.assertEqual(res.status, 404)
        async with self.http.get(self.url, headers={'Host': 'example.test'}) as res:
            self.assertEqual(res.status, 403)
        self.assertEqual(await self.post(code=self.server.code, origin='http://example.test'), 403)
        self.assertEqual(await self.post('w120', code=self.server.code), 403)
        self.assertEqual(await self.post('w120'), 403)
        self.assertEqual(await self.post(code=self.server.code, key='abc'), 403)
        self.assertEqual(self.events, [])

    async def test_pair_and_input(self):
        code = await self.pair()
        self.assertEqual(await self.post(code=code), 204)  # lost ACK, same tab
        self.assertEqual(await self.post(code=code, key='ab' * 16), 403)
        for commands in [('w-120', 'click'), ('w120', None), ('z1',) * 9]:
            self.assertEqual(await self.post(*commands), 400)
        self.assertEqual(await self.post('w-120', 'w46', 'z1', 'z-1'), 204)
        self.assertEqual(self.events, [(-120, False), (46, False), (120, True), (-120, True)])

    async def test_background_has_no_expiry(self):
        await self.pair()
        with patch('remote.time', wraps=time) as clock:
            for delay in (30, 121, 24 * 3600, 7 * 24 * 3600):
                clock.monotonic.return_value = self.server.last + delay
                clock.time.return_value = time.time() + delay
                self.assertEqual(self.server.status()[0], 'paused')
                self.assertEqual(await self.post('w-100'), 204)
                self.assertEqual(self.server.status()[0], 'connected')
        self.assertEqual(self.events, [(-100, False)] * 4)

    async def test_normal_restart_and_new_scan(self):
        first = await self.pair()
        self.server.last -= 24 * 3600
        await self.restart()
        self.assertEqual(await self.post(code=first, key='ab' * 16), 403)
        with patch('remote.time', wraps=time) as clock:
            clock.monotonic.return_value = time.monotonic() + 3600
            self.assertEqual(await self.post('w70'), 204)
        self.assertEqual(self.events, [(70, False)])
        await self.restart()
        old, self.key = self.key, '34' * 16
        self.assertNotEqual(first, await self.pair())
        self.assertEqual(await self.post('z1', key=old), 403)
        self.assertEqual(self.events, [(70, False)])

    async def test_lock_only_suspends_input(self):
        await self.pair()
        self.unlocked.return_value = False
        self.assertEqual(await self.post('z1'), 423)
        self.assertEqual(self.server.status()[0], 'locked')
        self.assertEqual(self.events, [])
        self.unlocked.return_value = True
        self.server.status()
        self.assertEqual(await self.post('z-1'), 204)
        self.assertEqual(self.events, [(-120, True)])

    async def test_revocation(self):
        await self.pair()
        self.server.last -= 24 * 3600
        self.server.status(renew=True)
        self.assertEqual(await self.post('w100'), 403)
        await self.pair()
        await self.restart()
        self.server.status(renew=True)
        self.assertEqual(await self.post(), 403)
        self.assertEqual(self.events, [])

    async def test_restart_deadline_and_address(self):
        await self.pair()
        await self.restart()
        with self.assertRaises(remote.web.HTTPForbidden):
            self.server.receive('127.0.0.2', {'key': self.key}, [])
        self.assertEqual(await self.post(), 204)
        port = int(self.server.host.split(':')[1])
        await self.server.stop()
        with patch('remote.time', wraps=time) as clock:
            clock.time.return_value = time.time() + remote.RESTART_GRACE_SECONDS + 1
            await self.start(port)
        self.assertEqual(await self.post(), 403)


if __name__ == '__main__':
    unittest.main(verbosity=2)
