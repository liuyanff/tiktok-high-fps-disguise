"""Install the official portable Real-ESRGAN engine (Windows, Vulkan GPU)."""
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile
import shutil

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / 'tools'
URL = ('https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/'
       'realesrgan-ncnn-vulkan-20220424-windows.zip')

if __name__ == '__main__':
    TOOLS.mkdir(exist_ok=True)
    archive = TOOLS / 'realesrgan.zip'
    print('Downloading the official Real-ESRGAN portable engine…')
    with urlopen(URL, timeout=120) as response, archive.open('wb') as output:
        shutil.copyfileobj(response, output)
    target = (TOOLS / 'realesrgan').resolve()
    with ZipFile(archive) as package:
        for member in package.infolist():
            resolved = (target / member.filename).resolve()
            if resolved != target and target not in resolved.parents:
                raise RuntimeError('Unsafe archive entry')
        package.extractall(target)
    print('AI engine installed. Restart python server.py to enable it.')
