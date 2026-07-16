#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
三角洲行动 · 地图查看器 — Android APK 构建脚本
基于 pyside6-android-deploy

用法:
    python build_apk.py              # 默认 debug 构建
    python build_apk.py --release     # release 构建
    python build_apk.py --help        # 查看所有选项

前提条件:
    - Python 3.10+ with PySide6
    - 首次运行会自动下载 Android SDK/NDK/JDK (~5GB)
"""

import os
import sys
import subprocess
import shutil
import argparse
from pathlib import Path

# ── 项目配置 ──────────────────────────────────

PROJECT_DIR = Path(__file__).parent.resolve()
MAIN_SCRIPT = PROJECT_DIR / "map_viewer_qt.py"
APP_NAME = "三角洲地图助手"
PACKAGE_NAME = "com.deltaforce.mapviewer"
ORIENTATION = "landscape"  # 强制横屏
VERSION = "1.1"

# ── 颜色输出 ──────────────────────────────────

class Colors:
    GREEN  = "\033[92m"
    YELLOW = "\033[93m"
    RED    = "\033[91m"
    CYAN   = "\033[96m"
    BOLD   = "\033[1m"
    RESET  = "\033[0m"

def ok(msg):    print(f"    {Colors.GREEN}✓{Colors.RESET} {msg}")
def warn(msg):  print(f"    {Colors.YELLOW}⚠{Colors.RESET} {msg}")
def fail(msg):  print(f"    {Colors.RED}✗{Colors.RESET} {msg}")
def info(msg):  print(f"    {Colors.CYAN}→{Colors.RESET} {msg}")
def title(msg): print(f"\n{Colors.BOLD}{Colors.CYAN}{msg}{Colors.RESET}")

# ── 检查工具 ──────────────────────────────────

def find_python():
    """找到合适的 Python 解释器"""
    # 优先使用当前运行的解释器
    py = sys.executable
    if py and Path(py).exists():
        return py
    # 回退策略
    for p in ["python3", "python"]:
        which = shutil.which(p)
        if which:
            return which
    return None

def check_pyside6(python_exe):
    """检查 PySide6 是否安装"""
    try:
        result = subprocess.run(
            [python_exe, "-c", "import PySide6; print(PySide6.__version__)"],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return None

def check_android_deploy(python_exe):
    """检查 Android 部署工具是否可用 (PySide6 内置模块)"""
    try:
        result = subprocess.run(
            [python_exe, "-c", "import pyside6_android_deploy; print('ok')"],
            capture_output=True, text=True, timeout=10
        )
        return result.returncode == 0
    except Exception:
        return False

def check_project_structure():
    """验证项目文件完整性"""
    required = [
        (MAIN_SCRIPT, "主程序 map_viewer_qt.py"),
        (PROJECT_DIR / "df_maps", "df_maps 目录"),
        (PROJECT_DIR / "df_maps" / "config", "df_maps/config (配置文件)"),
        (PROJECT_DIR / "df_maps" / "icons", "df_maps/icons (图标文件)"),
        (PROJECT_DIR / "df_maps" / "maps", "df_maps/maps (地图底图)"),
    ]
    all_ok = True
    for path, desc in required:
        if not path.exists():
            fail(f"缺少 {desc}: {path}")
            all_ok = False
        else:
            ok(desc)
    return all_ok

def find_android_sdk():
    """查找 Android SDK"""
    for var in ["ANDROID_HOME", "ANDROID_SDK_ROOT"]:
        val = os.environ.get(var)
        if val and Path(val).exists():
            return val

    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk",
        Path.home() / "Android" / "Sdk",
        Path("C:/Android/Sdk"),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return None

def find_java():
    """查找 JDK"""
    java_home = os.environ.get("JAVA_HOME")
    if java_home and (Path(java_home) / "bin" / "javac.exe").exists():
        return java_home
    javac = shutil.which("javac")
    if javac:
        return str(Path(javac).parent.parent)
    return None

# ── 构建主流程 ────────────────────────────────

def build_apk(args):
    """执行 APK 构建"""
    os.chdir(PROJECT_DIR)

    print()
    print(f"{Colors.BOLD}╔{'═' * 54}╗{Colors.RESET}")
    print(f"{Colors.BOLD}║{'三角洲行动 · 地图查看器 APK 构建工具':^46}║{Colors.RESET}")
    print(f"{Colors.BOLD}╚{'═' * 54}╝{Colors.RESET}")

    # 1. 环境检查
    title("[1/5] 检查 Python 环境")
    python_exe = find_python()
    if not python_exe:
        fail("未找到 Python 解释器")
        return False

    result = subprocess.run([python_exe, "--version"], capture_output=True, text=True)
    ok(f"Python: {result.stdout.strip()} ({python_exe})")

    pyside6_ver = check_pyside6(python_exe)
    if pyside6_ver:
        ok(f"PySide6: {pyside6_ver}")
    else:
        fail("未安装 PySide6，请运行: pip install PySide6")
        return False

    # 2. 检查 Android 部署工具 (PySide6 内置)
    title("[2/5] 检查构建工具")
    if not check_android_deploy(python_exe):
        fail("PySide6 中未检测到 Android 部署模块 (pyside6_android_deploy)")
        fail("请确保 PySide6 >= 6.5 已安装: pip install PySide6 --upgrade")
        return False
    ok("Android 部署模块就绪")

    # 3. 验证项目
    title("[3/5] 验证项目结构")
    if not check_project_structure():
        fail("项目文件不完整，请检查目录结构")
        return False

    # 4. 检查 Android 环境
    title("[4/5] 检查 Android 构建环境")

    sdk = find_android_sdk()
    if sdk:
        ok(f"Android SDK: {sdk}")
    else:
        warn("未检测到 Android SDK (首次构建将自动下载)")

    java = find_java()
    if java:
        ok(f"JDK: {java}")
    else:
        warn("未检测到 JDK (首次构建将自动下载)")

    # 5. 构建
    title("[5/5] 开始构建 APK")

    build_type = "release" if args.release else "debug"
    info(f"构建类型: {build_type}")
    info(f"包名: {PACKAGE_NAME}")
    info(f"应用名: {APP_NAME}")
    info(f"屏幕方向: {ORIENTATION}")

    cmd = [
        python_exe, "-m", "pyside6_android_deploy",
        str(MAIN_SCRIPT),
        "--name", APP_NAME,
        "--package", PACKAGE_NAME,
        "--orientation", ORIENTATION,
    ]

    if args.release:
        cmd.append("--release")

    # 仅在指定时传递 SDK/NDK/JDK 路径
    if sdk:
        cmd.extend(["--android-sdk", sdk])
    if java:
        cmd.extend(["--jdk", java])

    print(f"\n    执行: {' '.join(cmd)}\n")

    try:
        result = subprocess.run(cmd, check=False)
        if result.returncode != 0:
            fail("构建失败")
            print(f"\n{Colors.YELLOW}常见问题排查:{Colors.RESET}")
            print("  1. 磁盘空间不足 (需 ~5GB 空闲空间)")
            print("  2. 网络问题导致工具链下载超时")
            print("  3. 地图 PNG 过大导致 Gradle 内存溢出")
            print(f"\n  帮助文档: https://doc.qt.io/qtforpython-6/deployment-android.html")
            return False
    except KeyboardInterrupt:
        warn("构建被用户中断")
        return False

    # 6. 查找生成的 APK
    apk_paths = list(PROJECT_DIR.glob("build/**/*.apk"))
    print()
    if apk_paths:
        apk = apk_paths[0]
        size_mb = apk.stat().st_size / (1024 * 1024)
        ok(f"APK 已生成!")
        print(f"\n    📦 文件: {apk}")
        print(f"    📏 大小: {size_mb:.1f} MB")
    else:
        warn("未找到 APK 文件，构建可能未完全成功")

    print(f"\n{Colors.GREEN}{'═' * 58}{Colors.RESET}")
    print(f"{Colors.GREEN}  构建完成 ✓{Colors.RESET}")
    print(f"{Colors.GREEN}{'═' * 58}{Colors.RESET}")

    return True


# ── 入口 ──────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="三角洲行动地图查看器 Android APK 构建工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python build_apk.py              默认 debug 构建
  python build_apk.py --release    release 构建 (需签名)
        """
    )
    parser.add_argument("--release", action="store_true", help="构建 release 版本 (需签名)")
    parser.add_argument("--clean", action="store_true", help="构建前清理缓存")

    args = parser.parse_args()

    if args.clean:
        build_dirs = [
            PROJECT_DIR / "build",
            PROJECT_DIR / ".gradle",
        ]
        for d in build_dirs:
            if d.exists():
                info(f"清理: {d}")
                shutil.rmtree(d, ignore_errors=True)

    success = build_apk(args)
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()
