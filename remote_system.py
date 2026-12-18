"""Windows integration used by the standalone reading remote."""
import ctypes as ct
from ctypes import wintypes as wt
import ipaddress
import os
from pathlib import Path
import subprocess

BASE = Path(__file__).resolve().parent
STATE = Path(os.environ['LOCALAPPDATA']) / 'iPhoneReadingRemote'
user = ct.WinDLL('user32', use_last_error=True)
user.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
user.OpenInputDesktop.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
user.OpenInputDesktop.restype = wt.HANDLE
user.GetUserObjectInformationW.argtypes = (
    wt.HANDLE, ct.c_int, wt.LPVOID, wt.DWORD, ct.POINTER(wt.DWORD))
user.CloseDesktop.argtypes = (wt.HANDLE,)


def unlocked():
    desktop = user.OpenInputDesktop(0, False, 1)
    if not desktop:
        return False
    try:
        name, length = ct.create_unicode_buffer(256), wt.DWORD()
        return bool(user.GetUserObjectInformationW(desktop, 2, name, ct.sizeof(name), ct.byref(length))
                    and name.value.lower() == 'default')
    finally:
        user.CloseDesktop(desktop)


def wifi():
    script = (
        '[System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | '
        "Where-Object { $_.NetworkInterfaceType -eq 'Wireless80211' -and $_.OperationalStatus -eq 'Up' } | "
        'ForEach-Object { $_.GetIPProperties().UnicastAddresses | '
        "Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' } | "
        "ForEach-Object { $_.Address.ToString() + '/' + $_.IPv4Mask.ToString() } }")
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    lines = subprocess.check_output(
        [str(shell), '-NoProfile', '-NonInteractive', '-Command', script],
        text=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=12).splitlines()
    ranges = [ipaddress.ip_network(n) for n in ('192.168.0.0/16', '172.16.0.0/12', '10.0.0.0/8')]
    choices = [a for a in map(ipaddress.IPv4Interface, lines)
               if any(a.network.subnet_of(n) for n in ranges)]
    if len(choices) != 1:
        raise RuntimeError('请让电脑连接一个具有私有 IPv4 地址的 Wi-Fi 网络。')
    return choices[0]


def atomic(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_bytes(data)
    temp.replace(path)
