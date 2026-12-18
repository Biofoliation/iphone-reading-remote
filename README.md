# iPhone 阅读遥控器

用 iPhone 在 Windows 上滚动 Word 文档和网页，双指调整显示比例。手机只需 Safari，电脑端提供免安装的 64 位程序。

[下载 Windows 版](https://github.com/Biofoliation/iphone-reading-remote/releases/latest) · [报告问题](https://github.com/Biofoliation/iphone-reading-remote/issues)

<p>
  <img src="remote-light.png" width="280" alt="白底黑字的遥控界面">
  <img src="sensitivity.png" width="280" alt="滚动和缩放各有一条灵敏度滑块">
</p>

## 开始阅读

1. 电脑和 iPhone 连到同一可信 Wi-Fi。下载并解压发行包，双击 `ReadingRemote.exe`。无需安装 Python。
2. 用 iPhone 相机扫电脑上的二维码，在 Safari 打开。看到「已连接」后，可以把电脑端窗口最小化。
3. 在电脑上切到要读的 Word 文档。阅读网页时，先激活浏览器，把鼠标停在正文上。
4. 回到手机，用下列手势控制。用完关闭电脑端窗口，即可停止遥控。

| 在手机上 | 在电脑上 |
| --- | --- |
| 单指上滑 | 向下滚动，继续往后读 |
| 单指下滑 | 向上滚动，回看前文 |
| 双指张开 | 放大 |
| 双指捏合 | 缩小 |

点手机右下角的 **灵敏度**，分别调整滚动和缩放，范围为 0.5× 到 2.0×。数值越大，同样的动作滚动得越远、缩放档数越多。设置保存在手机浏览器里，点「恢复默认」回到 1.0×。

桌面版 Word 在前台时，滚轮消息直接发给正文，缩放调整视图比例，保持原字号。若缩放受限，可在 Word 的「视图」里选页面视图和纵向页面移动。其他应用使用滚轮或 Ctrl 加滚轮，效果取决于应用对这些操作的支持。

## 连接和隐私

- 只要电脑端保持运行，iPhone 暂离没有时间限制。回到原 Safari 标签页即可自动连接。电脑锁定时暂停输入，解锁后恢复。
- 正常退出后两分钟内重启电脑端，可以沿用原配对。电脑只在退出时为快速重启保存带有效期的配对摘要，位置为 `%LOCALAPPDATA%\iPhoneReadingRemote`。
- 每次只配对一个标签页。点「重新配对」或「刷新二维码」可撤销旧配对。关闭标签页、清除浏览器数据或更换网络后，可能需要重新扫码。
- 连接使用局域网 HTTP，未加密。仅在可信网络使用，请勿分享二维码。程序不读取文档正文、不采集屏幕，也不提供远程打字、点击或移动鼠标的功能。
- 电脑端需要一个已连接、使用私有 IPv4 地址的 Wi-Fi 网卡，监听该地址的 TCP 48320 端口。连接失败时请检查手机本地网络权限、Wi-Fi 设备隔离和防火墙规则。电脑换网络后需重启遥控器。

## 从源码运行

使用带 Tk 的 Windows x64 Python 3.13。在仓库根目录打开 PowerShell。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B remote_selftest.py
.\.venv\Scripts\python.exe -B remote_window.py
```

## 构建独立程序

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe -B build_release.py
```

构建脚本执行本机测试，打包程序，再通过 `ReadingRemote.exe --check` 检查随包网页、二维码和本机回环通信。测试使用模拟输入。程序、发行压缩包和 SHA-256 校验文件保存在 `dist` 目录。
