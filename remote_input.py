"""Windows input for the two gestures supported by the phone remote."""
import ctypes as ct
from ctypes import wintypes as wt

import pythoncom
import pywintypes
import win32api
import win32com.client
import win32con as wc
import win32gui as gui


class Mouse(ct.Structure):
    _fields_ = [('dx', wt.LONG), ('dy', wt.LONG), ('mouseData', wt.DWORD),
                ('dwFlags', wt.DWORD), ('time', wt.DWORD), ('dwExtraInfo', ct.c_size_t)]


class Keyboard(ct.Structure):
    _fields_ = [('wVk', wt.WORD), ('wScan', wt.WORD), ('dwFlags', wt.DWORD),
                ('time', wt.DWORD), ('dwExtraInfo', ct.c_size_t)]


class Payload(ct.Union):
    _fields_ = [('mouse', Mouse), ('key', Keyboard)]


class Input(ct.Structure):
    _anonymous_ = ('data',)
    _fields_ = [('type', wt.DWORD), ('data', Payload)]


send_input = ct.WinDLL('user32', use_last_error=True).SendInput
send_input.argtypes = (wt.UINT, ct.POINTER(Input), ct.c_int)
send_input.restype = wt.UINT
MODIFIERS = (wc.VK_CONTROL, wc.VK_SHIFT, wc.VK_MENU, wc.VK_LWIN, wc.VK_RWIN)
OBJID_NATIVEOM = -16


def word_gesture(hwnd, delta, zoom):
    # Word exposes its document window through the innermost _WwG pane.
    # Never attach to another running instance or retrieve the document text.
    pane = hwnd
    for name in ('_WwF', '_WwB', '_WwG'):
        pane = gui.FindWindowEx(pane, 0, name, None)
        if not pane:
            raise OSError('请先在 Word 中打开文档并切到正文。')
    if not gui.IsWindowVisible(pane) or gui.GetForegroundWindow() != hwnd:
        return
    if zoom:
        # Word treats WM_MOUSEWHEEL + MK_CONTROL as a plain scroll on some builds.
        # Use the view percentage instead. No global keypress and no font edits.
        result = gui.SendMessageTimeout(pane, wc.WM_GETOBJECT, 0, OBJID_NATIVEOM,
                                        wc.SMTO_ABORTIFHUNG, 300)
        if not result or not result[1]:
            raise OSError('无法调整显示比例，请在 Word 中切到页面视图。')
        dispatch = pythoncom.ObjectFromLresult(result[1], pythoncom.IID_IDispatch, 0)
        window = win32com.client.Dispatch(dispatch)
        if window.Hwnd == hwnd and gui.GetForegroundWindow() == hwnd:
            view = window.View.Zoom
            view.Percentage = min(500, max(10, view.Percentage + (10 if delta > 0 else -10)))
    else:
        # Route the wheel to the document even when the cursor is on the ribbon.
        left, top, right, bottom = gui.GetWindowRect(pane)
        x, y = (left + right) // 2, (top + bottom) // 2
        point = ((y & 0xffff) << 16) | (x & 0xffff)
        gui.PostMessage(pane, wc.WM_MOUSEWHEEL, (delta & 0xffff) << 16, point)


def apply_gesture(delta, zoom):
    # Never turn a scroll into a shortcut or release the user's own Ctrl key.
    if any(win32api.GetAsyncKeyState(key) & 0x8000 for key in MODIFIERS):
        return
    hwnd = gui.GetForegroundWindow()
    if not hwnd:
        return
    try:
        kind = gui.GetClassName(hwnd)
        if kind == 'OpusApp':
            word_gesture(hwnd, delta, zoom)
        elif kind not in ('Progman', 'WorkerW', 'Shell_TrayWnd', 'TkTopLevel'):
            wheel(delta, zoom)
    except (pywintypes.error, pywintypes.com_error, AttributeError) as exc:
        raise OSError('请先切到文档正文。Word 缩放受限时，请改用页面视图。') from exc


def wheel(delta, zoom):
    event = Input(type=0, mouse=Mouse(mouseData=delta, dwFlags=wc.MOUSEEVENTF_WHEEL))
    if zoom:
        # One atomic batch per notch. No modifier stays down between messages.
        down = Input(type=1, key=Keyboard(wVk=wc.VK_LCONTROL))
        up = Input(type=1, key=Keyboard(wVk=wc.VK_LCONTROL, dwFlags=wc.KEYEVENTF_KEYUP))
        events = (Input * 3)(down, event, up)
    else:
        events = (Input * 1)(event)
    sent = send_input(len(events), events, ct.sizeof(Input))
    if sent != len(events):
        if zoom and sent:
            send_input(1, ct.byref(up), ct.sizeof(Input))
        raise OSError('Windows 未能发送滚轮操作，请切换到普通权限的窗口。')
