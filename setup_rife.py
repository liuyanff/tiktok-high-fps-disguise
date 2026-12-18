"""Install the official RIFE NCNN Vulkan Windows release."""
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile
import shutil

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / 'tools'
URL = ('https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/'
       'rife-ncnn-vulkan-20221029-windows.zip')

if __name__ == '__main__':
    TOOLS.mkdir(exist_ok=True)
    archive = TOOLS / 'rife.zip'
    print('Downloading official RIFE NCNN Vulkan Windows release (~432 MB)…', flush=True)
    with urlopen(URL, timeout=120) as response, archive.open('wb') as output:
        shutil.copyfileobj(response, output)
    target = (TOOLS / 'rife').resolve()
    with ZipFile(archive) as package:
        for member in package.infolist():
            resolved = (target / member.filename).resolve()
            if resolved != target and target not in resolved.parents:
                raise RuntimeError('Unsafe archive entry')
        package.extractall(target)
    archive.unlink()
    print('RIFE installed. Restart python server.py to enable it.')
