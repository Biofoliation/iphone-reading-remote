"""Build the standalone Windows release using only the three remote web assets."""
from hashlib import sha256
from importlib.metadata import distribution
from pathlib import Path
import subprocess
import sys
import zipfile

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'dist'
WORK = ROOT / 'build'
NAME = 'ReadingRemote'
VERSION = '1.0.0'


def build_icon():
    image = Image.new('RGBA', (256, 256))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((0, 0, 255, 255), radius=56, fill='black')
    for side in (-1, 1):
        points = [(128 + side * x, y) for x, y in ((0, 91), (25, 72), (86, 72),
                  (86, 175), (25, 175), (0, 192), (0, 91))]
        pen.line(points, fill='white', width=12, joint='curve')
    path = WORK / 'reading.ico'
    image.save(path, sizes=[(size, size) for size in (16, 24, 32, 48, 64, 128, 256)])
    return path


def notices():
    documents = []
    runtime = Path(sys.base_prefix)
    for path in [runtime / 'LICENSE.txt', *sorted((runtime / 'tcl').glob('*/license.terms'))]:
        documents.append(('Python / ' + path.relative_to(runtime).as_posix(), path))
    names = [line.split('==')[0] for line in (ROOT / 'requirements.txt').read_text().splitlines() if line]
    for name in names + ['pyinstaller']:
        dist = distribution(name)
        for item in dist.files or ():
            if '.dist-info/' in str(item) and item.name.lower().startswith(('license', 'copying', 'notice')):
                documents.append((f'{name} {dist.version} / {item.name}', item.locate()))
    return '\n\n'.join(title + '\n\n' + path.read_text(encoding='utf-8', errors='replace')
                       for title, path in documents)


def build():
    WORK.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    subprocess.run([sys.executable, '-B', 'remote_selftest.py'], cwd=ROOT, check=True)
    cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--onefile', '--windowed',
           '--noupx', '--name', NAME, '--icon', str(build_icon()), '--specpath', str(WORK),
           '--distpath', str(OUT), '--workpath', str(WORK), '--hidden-import', 'win32timezone']
    for ext in ('html', 'css', 'js'):
        cmd += ['--add-data', str(ROOT / f'remote.{ext}') + ':.']
    subprocess.run([*cmd, 'remote_window.py'], cwd=ROOT, check=True)
    exe = OUT / f'{NAME}.exe'
    subprocess.run([str(exe), '--check'], cwd=OUT, check=True, timeout=45)
    package = OUT / f'{NAME}-v{VERSION}-Windows-x64.zip'
    with zipfile.ZipFile(package, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.write(exe, exe.name)
        z.write(ROOT / 'README.md', 'README.md')
        z.writestr('THIRD_PARTY_NOTICES.txt', notices())
    digest = sha256(package.read_bytes()).hexdigest()
    package.with_suffix('.zip.sha256').write_text(f'{digest}  {package.name}\n', encoding='ascii')
    print(package.name, digest)


if __name__ == '__main__':
    build()
