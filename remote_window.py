"""Local QR window. Closing it stops the Wi-Fi listener."""
import asyncio
import ipaddress
import sys
from queue import SimpleQueue
from threading import Event, Thread
import tkinter as tk
from tkinter import messagebox

from PIL import ImageTk
from aiohttp import ClientSession
import pythoncom
import pywintypes
import qrcode
import win32con
import win32gui

from remote_system import STATE, wifi
from remote import PORT, Remote


async def serve(changes, renew, done):
    remote = Remote(wifi(), resume_path=STATE / 'remote-resume.bin')
    try:
        await remote.start()
    except OSError as exc:
        if exc.errno in (10048, 10013):
            raise RuntimeError(f'遥控器端口 {PORT} 暂时不可用，请确认旧窗口已退出。') from exc
        raise
    last = None
    try:
        while not done.is_set():
            reset = renew.is_set()
            if reset:
                renew.clear()
            state = remote.status(reset)
            if state != last:
                changes.put(state)
                last = state
            await asyncio.sleep(.15)
    finally:
        await remote.stop()


def worker(changes, renew, done):
    pythoncom.CoInitialize()
    try:
        asyncio.run(serve(changes, renew, done))
    except Exception as exc:
        changes.put(('failed', str(exc)))
    finally:
        pythoncom.CoUninitialize()


PAPER, INK, MUTED, LINE = '#ffffff', '#090909', '#595959', '#e5e5e5'
TITLE = 'iPhone 阅读遥控器'


class Window:
    def __init__(self, root, renew):
        self.root = root
        root.title(TITLE)
        root.configure(bg=PAPER)
        root.resizable(False, False)
        scale = min(root.winfo_fpixels('1i') / 96, root.winfo_screenheight() / 600)
        self.px = px = lambda n: round(n * scale)
        family = 'Microsoft YaHei UI'
        body = tk.Frame(root, bg=PAPER, padx=px(28), pady=px(22))
        body.pack()

        def label(text, size, color, bold=False):
            return tk.Label(body, text=text, fg=color, bg=PAPER, wraplength=px(326),
                            font=(family, -px(size), 'bold' if bold else 'normal'))

        head = tk.Frame(body, bg=PAPER)
        head.pack(fill='x')
        tk.Label(head, text='阅读遥控器', fg=INK, bg=PAPER, font=(family, -px(15), 'bold')).pack(side='left')
        tk.Label(head, text='iPhone', fg=MUTED, bg=PAPER, font=('Segoe UI', -px(14))).pack(side='right')
        tk.Frame(body, bg=LINE, height=1).pack(fill='x', pady=(px(16), px(20)))
        self.title = label('正在连接 Wi-Fi', 23, INK, True)
        self.title.pack(pady=(0, px(4)))
        self.panel = tk.Canvas(body, width=px(224), height=px(224), highlightthickness=0, bg=PAPER)
        self.panel.pack()
        self.note = label('请稍候', 14, MUTED)
        self.note.configure(height=3, width=38)
        self.note.pack(pady=(0, px(15)))
        actions = tk.Frame(body, bg=PAPER)
        actions.pack(fill='x')

        def button(text, primary, command):
            return tk.Button(actions, text=text, command=command, relief='flat',
                             bg=INK if primary else '#f0f0f0', fg=PAPER if primary else INK,
                             activebackground='#383838', activeforeground=PAPER,
                             font=(family, -px(14), 'bold'), cursor='hand2',
                             pady=px(8), bd=0, highlightthickness=0)

        actions.columnconfigure((0, 1), weight=1, uniform='action')
        self.renew = button('刷新二维码', True, renew.set)
        self.renew.grid(row=0, column=0, sticky='ew', padx=(0, px(5)))
        button('退出遥控器', False, root.destroy).grid(row=0, column=1, sticky='ew', padx=(px(5), 0))
        root.update_idletasks()
        x = (root.winfo_screenwidth() - root.winfo_width()) // 2
        y = (root.winfo_screenheight() - root.winfo_height()) // 2
        root.geometry(f'+{x}+{y}')

    def draw(self, state, detail):
        if state == 'failed':
            messagebox.showerror('无法启动遥控器', detail, parent=self.root)
            self.root.destroy()
            return
        captions = {
            'waiting': ('扫码连接', '连接同一可信 Wi-Fi，用 iPhone 相机扫码。\n在 Safari 打开，或返回刚才的标签页。'),
            'connected': ('已连接', '切到 Word 文档即可开始阅读。\n控制网页时，请把鼠标停在正文上。'),
            'paused': ('手机已暂离', '保持此窗口开启，返回原来的 Safari 标签页\n即可自动连接，无需重新扫码。'),
            'locked': ('电脑已锁定', '遥控已暂停，解锁后自动恢复。'),
            'error': ('操作受阻', detail),
        }
        title, note = captions[state]
        self.title.configure(text=title)
        self.note.configure(text=note)
        self.renew.configure(text='刷新二维码' if state == 'waiting' else '重新配对')
        c, p = self.panel, self.px
        c.delete('all')
        self.qr = None
        if state == 'waiting':
            code = qrcode.QRCode(box_size=1, border=4)
            code.add_data(detail)
            code.make()
            code.box_size = max(1, p(224) // (code.modules_count + 8))
            self.qr = ImageTk.PhotoImage(code.make_image(fill_color='black').convert('RGB'))
            c.create_image(p(112), p(112), image=self.qr)
            return
        c.create_oval(p(67), p(44), p(157), p(134), outline=INK, width=p(2))
        if state == 'connected':
            c.create_line(*map(p, (91, 89, 106, 104, 135, 75)), fill=INK,
                          capstyle='round', joinstyle='round', width=p(3))
        else:
            for x in (104, 120):
                c.create_line(p(x), p(75), p(x), p(103), fill=INK, width=p(4))
        if state in ('connected', 'paused'):
            c.create_text(p(112), p(166), text=detail, fill=MUTED, font=('Segoe UI', -p(16)))


def main():
    existing = win32gui.FindWindow('TkTopLevel', TITLE)
    if existing:
        win32gui.ShowWindow(existing, win32con.SW_RESTORE)
        try:
            win32gui.SetForegroundWindow(existing)
        except pywintypes.error:
            win32gui.FlashWindow(existing, True)
        return
    changes, renew, done = SimpleQueue(), Event(), Event()
    root = tk.Tk()
    window = Window(root, renew)
    thread = Thread(target=worker, args=(changes, renew, done), daemon=True)

    def poll():
        if not changes.empty():
            window.draw(*changes.get())
        if thread.is_alive():
            root.after(120, poll)

    thread.start()
    root.after(100, poll)
    try:
        root.mainloop()
    finally:
        done.set()
        thread.join(timeout=3)


async def check_bundle():
    """Exercise the shipped web assets, QR and input protocol on loopback only."""
    received = []
    test = Remote(ipaddress.ip_interface('127.0.0.1/32'), lambda *event: received.append(event))
    await test.start(0)
    root = tk.Tk()
    root.withdraw()
    try:
        window = Window(root, Event())
        window.draw('waiting', f'http://{test.host}/#{test.code}')
        address = 'http://' + test.host
        async with ClientSession(headers={'Origin': address}) as client:
            for path, marker in [('/', 'scrollRate'), ('/remote.css', '#tune'), ('/remote.js', 'setRate')]:
                async with client.get(address + path) as r:
                    assert r.status == 200 and marker in await r.text()
            key = 'a3' * 16
            for data in ({'key': key, 'code': test.code}, {'key': key, 'commands': ['w-120', 'z1']}):
                async with client.post(address + '/input', json=data) as r:
                    assert r.status == 204
            assert received == [(-120, False), (120, True)]
    finally:
        root.destroy()
        await test.stop()


if __name__ == '__main__':
    if sys.argv[1:] == ['--check']:
        try:
            asyncio.run(check_bundle())
        except Exception:
            sys.exit(1)
    else:
        main()
