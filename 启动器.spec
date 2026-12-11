# -*- mode: python ; coding: utf-8 -*-
"""DayZ 启动器打包 spec（精简版）。

体积优化点（相对原 spec 38.2 MB）：
  1. 去掉 opengl32sw.dll（19.7 MB，纯软件 OpenGL 回退，QtWidgets 光栅渲染不需要）
  2. Qt 翻译只留 qtbase_zh_CN / qtbase_en（其余 ~11.5 MB 全丢）
  3. 不打包 QtNetwork / TLS 插件（本程序用 Python urllib，不走 Qt 网络）
  4. 丢弃 imageformats / iconengines / Qt6Svg / qdirect2d
     （只保留 qpng：窗口图标从 ICO 内的 PNG 帧加载，Qt 内置 PNG 读取走它）
  5. optimize=2（去 docstring / 断言，pyc 更小）
保留：libcrypto-3-x64.dll / libssl-3-x64.dll —— Python 的 _ssl.pyd 直接导入它们，
      删了「检查更新」的 HTTPS 就废。
"""
import os

# PyInstaller 执行 spec 时注入 SPECPATH（spec 文件所在目录），__file__ 不可用
_SPEC_DIR = os.path.abspath(SPECPATH)
# 仓库结构：源码在 data/dayz_launcher.py，可用环境变量 DAYZ_LAUNCHER_SRC 覆盖
DATA_SRC = os.environ.get("DAYZ_LAUNCHER_SRC", os.path.join(_SPEC_DIR, "data", "dayz_launcher.py"))
ICON = os.environ.get("DAYZ_LAUNCHER_ICON", os.path.join(_SPEC_DIR, "启动器.ico"))

EXCLUDES = [
    # Qt 里明确没用到的模块
    "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets",
    "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtXml", "PySide6.QtDBus",
    "PySide6.QtPrintSupport", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
    "PySide6.QtSvg", "PySide6.QtSvgWidgets", "PySide6.QtMultimedia",
    "PySide6.QtWebSockets", "PySide6.QtUiTools", "PySide6.QtConcurrent",
    "PySide6.QtHttpServer", "PySide6.QtGraphs", "PySide6.QtCharts",
    # 标准库里没用到的（注意：http / email 不能删，urllib 会间接用到）
    "tkinter", "unittest", "pydoc", "doctest", "pdb", "xmlrpc",
    "lib2to3", "distutils", "setuptools", "pkg_resources",
    "numpy", "PIL",
]

# 按文件名黑名单丢二进制/插件（小写子串匹配）
DROP_BIN = (
    "opengl32sw", "qdirect2d", "qt6network", "qtnetwork",
    "qopensslbackend", "qschannelbackend", "qcertonlybackend",
    "qt6svg", "qsvgicon", "qsvg",
    "imageformats\\qjpeg", "imageformats\\qwebp", "imageformats\\qtiff",
    "imageformats\\qgif", "imageformats\\qicns", "imageformats\\qtga",
    "imageformats\\qwbmp",
)
KEEP_TRANS = ("qtbase_zh_cn.qm", "qtbase_en.qm")

a = Analysis(
    [DATA_SRC],
    pathex=[],
    binaries=[],
    datas=[(ICON, ".")],          # 窗口图标：onefile 解包到 _MEIPASS 根后由 QIcon 读取
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=2,
)

a.binaries = [b for b in a.binaries if not any(k in b[0].lower() for k in DROP_BIN)]
a.datas = [d for d in a.datas
           if ("translations" not in d[0].lower()) or d[0].lower().endswith(KEEP_TRANS)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="BM整合包启动器",
    icon=ICON,                    # 资源管理器 / 任务栏 / Alt-Tab 用多尺寸 ICO
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
