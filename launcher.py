"""Windows startup checks, using only the Python standard library."""
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def check_environment():
    tools = ROOT / 'tools'
    rife = next(tools.rglob('rife-ncnn-vulkan.exe'), None)
    return {
        'Python 3.10+': sys.version_info >= (3, 10),
        'Flask': importlib.util.find_spec('flask') is not None,
        'FFmpeg + ffprobe': bool(shutil.which('ffmpeg') and shutil.which('ffprobe')),
        'AI 超分（可选）': any(tools.rglob('realesrgan-ncnn-vulkan.exe')),
        'RIFE GPU 补帧（可选）': bool(rife and (rife.parent / 'rife-v4.6').is_dir()),
    }


def show_status():
    status = check_environment()
    print('\n本机环境检查')
    for name, available in status.items():
        print(f"  [{'已检测到' if available else '未检测到'}] {name}")
    print('  GPU 引擎需支持 Vulkan 的显卡和驱动；检测到文件不代表运行兼容。')
    if not status['FFmpeg + ffprobe']:
        print('  安装 FFmpeg: https://ffmpeg.org/download.html')
        print('  将 FFmpeg 的 bin 文件夹加入 PATH，然后重新打开启动器。')
        print('  旧版伪装可在浏览器中使用。原速导出、增强和补帧需要 FFmpeg。')
    return status


def main():
    status = show_status()
    if '--check' in sys.argv:
        return 0 if status['Python 3.10+'] else 1
    if not status['Python 3.10+']:
        print('请安装 Python 3.10 或更高版本：https://www.python.org/downloads/')
        return 1
    if not status['Flask']:
        answer = input('\n启动服务需要 Flask，是否现在安装？[y/N] ').strip().lower()
        if answer != 'y':
            print('可稍后在项目目录运行 python -m pip install -r requirements.txt。')
            return 1
        result = subprocess.run([sys.executable, '-m', 'pip', 'install', '-r', str(ROOT / 'requirements.txt')])
        if result.returncode:
            print('安装失败，请检查网络和 pip 后重试。')
            return result.returncode
    print('\n可选引擎可在项目目录运行 python setup_ai.py 或 python setup_rife.py 安装。')
    print('正在启动服务，打开 http://localhost:4173 使用。关闭此窗口将停止服务。', flush=True)
    return subprocess.call([sys.executable, str(ROOT / 'server.py')], cwd=str(ROOT))


if __name__ == '__main__':
    sys.exit(main())
