# -*- coding: utf-8 -*-
"""
DayZ 1.30 整合包图形启动器 (PySide6) - 黑客终端风格
- 启动/停止服务端，启动客户端
- MOD 两类：模组（双端同步 -mod）、服务端模组（-serverMod）
- Steam64 ID：只扫 C 盘 Goldberg 生成器（启动后才产生），未生成时提醒先运行服务端
- 玩家名：-name 参数 + C 盘 GSE 账号名
- CFG 设置标签页：可视化渲染 serverDZ.cfg（复用 DayZServerConsole 的字段表与解析器）
- 更换地图会同步 CFG 的 template 字段，并弹提醒
- 所有设置保存到 data/launcher_config.json（根目录配置首次运行会自动迁移过去）
"""
import os
import re
import sys
import copy
import json
import time
import ctypes
import base64
import fnmatch
import hashlib
import shutil
import socket
import sqlite3
import ssl
import tempfile
import unicodedata
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSize, QThread, Signal, QRectF
from PySide6.QtGui import (
    QFont, QGuiApplication, QColor, QBrush, QIcon, QAction,
    QPainter, QPen, QPainterPath,
)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QLineEdit, QPushButton,
    QComboBox, QListWidget, QListWidgetItem, QFileDialog, QMessageBox,
    QVBoxLayout, QHBoxLayout, QGroupBox, QTextEdit, QPlainTextEdit,
    QAbstractItemView, QAbstractSpinBox, QFrame, QSizePolicy,
    QTabWidget, QScrollArea, QCheckBox, QSpinBox, QDoubleSpinBox,
    QDialog, QDialogButtonBox, QFormLayout, QStackedWidget, QGridLayout,
    QButtonGroup, QListView, QTreeView, QMenu,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QTreeWidget, QTreeWidgetItem, QSystemTrayIcon,
)
from PySide6.QtWidgets import QMessageBox as _QtMessageBox  # noqa: F401  (保留原类名供替换)

APP_TITLE = "BM整合包启动器"
CONFIG_NAME = "launcher_config.json"


def app_icon_path():
    """应用图标路径：源码模式读 data/，onefile 打包后读 _MEIPASS 解包目录。"""
    base = (Path(getattr(sys, "_MEIPASS", ".")) if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent)
    p = base / "启动器.ico"
    return p if p.is_file() else None

# ---------- 黑客终端风格 ----------
STYLE = """
/* ============================================================
   博铭整合包启动器 / DAYZ // LAUNCHER   ——   design tokens
   ------------------------------------------------------------
   surface   0 #0a0b0e   窗口底（最深）
             1 #101219   面板 / 卡片
             2 #161a23   面板头 / 控件底
             3 #1e232e   悬停
   line      1 #242a36   常规 1px
             2 #333b4a   强调 1px
   text      0 #e8ebf2   主（近白，略冷）
             1 #a0a8ba   次
             2 #7b8399   弱（≥4.5:1）
   accent    main #f0b429 · hover #ffd24d · dim #8a6a16
   data      #35c2d4（次要强调 / 数值 / 链接）
   state     ok  #3fbf8f · warn #f0b429 · bad #e5484d
   ------------------------------------------------------------
   规则（踩过的坑，别回退）：
   1. 层次靠「表面明度阶梯」建立，不靠亮边框；边框一律 ≤ #333b4a。
   2. 参考色只出现在 选中条 / 左栏竖条 / 主按钮 / 关键数值 / 状态点，
      绝不做大面积填充，否则整屏全是重点 = 没有重点。
   3. 危险操作常态低权重（灰字 + 暗红竖条），只有 hover/pressed 才显红。
   4. 不用 QGraphicsDropShadowEffect 做霓虹辉光（暗底上只会糊成毛边，
      并被 impeccable 的检测器判为 2022 式 AI slop）。
   5. 悬停不改 padding：文字位移会被感知为「抖动」。
   6. 中英混排正文用雅黑，等宽只留给日志 / 数值 / 标题。
   ============================================================ */

/* ---------- 基础字体分层 ---------- */
QLabel, QPushButton, QCheckBox, QComboBox, QGroupBox, QMenu,
QListWidget, QTableWidget, QLineEdit, QSpinBox, QDoubleSpinBox {
    font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', 'Segoe UI', sans-serif;
}

QMainWindow, QWidget#central, QWidget#cfgHolder {
    background: #0a0b0e;
    color: #a0a8ba;
}

/* ---------- 顶栏：平坦表面 + 一条发丝线 ---------- */
QWidget#hackerbar {
    background: #0d0f15;
    border: none;
    /* 全窗口唯一一条「电源条」：左侧 4px 琥珀竖条，标题栏的签名元素。
       只此一处，别处不再重复满高色块，否则整屏开始互相抢注意力。 */
    border-left: 4px solid #f0b429;
    border-bottom: 1px solid #2a3140;
}

QLabel {
    color: #a0a8ba;
    font-size: 10pt;
    background: transparent;
}
QLabel#header {
    color: #e8ebf2;
    font-family: Consolas, 'Microsoft YaHei UI';
    font-size: 13pt;
    font-weight: bold;
}
QLabel#sub { color: #7b8399; font-size: 9pt; }
QLabel#tag { color: #f0b429; font-size: 9pt; font-weight: bold; }
QLabel#idval { color: #35c2d4; font-size: 11pt; font-weight: bold; }
QLabel#warn { color: #f0b429; font-size: 9pt; }

/* ---------- 分组框 ---------- */
QGroupBox {
    background: #101219;
    border: 1px solid #242a36;
    border-radius: 4px;
    margin-top: 24px;
    padding: 20px 12px 10px 12px;
    font-size: 10pt;
    color: #e8ebf2;
}
QGroupBox#modBox { margin-top: 18px; padding: 14px 8px 6px 8px; }
QGroupBox#modBox::title { left: 10px; }
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 14px;
    top: 6px;
    padding: 0;
    color: #e8ebf2;
    font-weight: bold;
}

/* ---------- 输入控件 ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: #0d1017;
    border: 1px solid #242a36;
    border-radius: 3px;
    padding: 5px 8px;
    color: #e8ebf2;
    selection-background-color: #3d2f0d;
    selection-color: #ffd24d;
}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {
    border: 1px solid #333b4a;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #f0b429;
    background: #12151d;
}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
    background: #0b0d12; border: 1px solid #1b1f28; color: #545b6b;
}
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: #161a23; color: #d5dae6; border: 1px solid #333b4a;
    selection-background-color: #2a220c; selection-color: #ffd24d;
    outline: none;
}

QCheckBox { color: #a0a8ba; spacing: 8px; }
QCheckBox::indicator {
    width: 14px; height: 14px;
    background: #0d1017; border: 1px solid #333b4a; border-radius: 2px;
}
QCheckBox::indicator:hover { border: 1px solid #f0b429; }
QCheckBox::indicator:checked { background: #f0b429; border: 1px solid #ffd24d; }

/* ---------- 列表 / 表格 / 文本区 ---------- */
QListWidget, QTableWidget, QTextEdit, QPlainTextEdit {
    background: #0c0e14;
    border: 1px solid #242a36;
    border-radius: 3px;
    padding: 4px;
    color: #d5dae6;
}
QTextEdit, QPlainTextEdit {
    padding: 8px 10px;
    color: #98a2b3;
    font-family: Consolas, 'Microsoft YaHei UI';
    font-size: 9pt;
}
QTableWidget {
    alternate-background-color: #11151d;
    gridline-color: #1b1f28;
    selection-background-color: #1e232e;
    selection-color: #ffd24d;
}
QListWidget::item {
    padding: 5px 8px;
    border-left: 2px solid transparent;
    border-bottom: 1px solid #1b2029;
}
QListWidget::item:hover { background: #161a23; }
QListWidget::item:selected {
    background: #1e232e; color: #ffd24d; border-left: 2px solid #f0b429;
}
QTableWidget::item { padding: 3px 6px; }
QTableWidget::item:selected { background: #1e232e; color: #ffd24d; }
QHeaderView::section {
    background: #161a23;
    color: #7b8399;
    border: none;
    border-right: 1px solid #1b1f28;
    border-bottom: 1px solid #242a36;
    padding: 6px 6px;
    font-weight: bold;
}
QTableCornerButton::section { background: #161a23; border: none; }

/* ---------- 通用按钮 ---------- */
QPushButton {
    background: #161a23;
    border: 1px solid #2b3240;
    border-radius: 3px;
    padding: 7px 14px;
    color: #c9d0de;
    font-size: 10pt;
}
QPushButton:hover { background: #1e232e; border: 1px solid #3d4657; color: #e8ebf2; }
QPushButton:pressed { background: #f0b429; border: 1px solid #ffd24d; color: #14100a; }
QPushButton:disabled { background: #0b0d12; border: 1px solid #1b1f28; color: #4e5565; }

QPushButton#primary {
    background: #f0b429; border: 1px solid #ffd24d; color: #14100a; font-weight: bold;
}
QPushButton#primary:hover { background: #ffd24d; border: 1px solid #ffe680; }
QPushButton#primary:pressed { background: #c9941f; border: 1px solid #ffd24d; }
QPushButton#primary:disabled { background: #1b1f28; border: 1px solid #242a36; color: #4e5565; }

QPushButton#danger {
    background: #1a0e10; border: 1px solid #4a2126; color: #d8a8ac;
}
QPushButton#danger:hover { background: #241216; border: 1px solid #e5484d; color: #ffb3b7; }
QPushButton#danger:pressed { background: #e5484d; border: 1px solid #ff7a7e; color: #1a0507; }

QPushButton#scan {
    background: #1c1708; border: 1px solid #4a3a10; color: #f0b429;
}
QPushButton#scan:hover { background: #2a220c; border: 1px solid #f0b429; color: #ffd24d; }
QPushButton#scan:pressed { background: #f0b429; border: 1px solid #ffd24d; color: #14100a; }

QPushButton#cfg {
    background: #161a23; border: 1px solid #2b3240; color: #8fd8e2;
}
QPushButton#cfg:hover { background: #1e232e; border: 1px solid #35c2d4; color: #c9f2f7; }
QPushButton#cfg:pressed { background: #35c2d4; border: 1px solid #7fe3ef; color: #04181c; }

QPushButton:checked { background: #2a220c; border: 1px solid #f0b429; color: #ffd24d; }

/* ---------- 标签页 ---------- */
QTabWidget::pane { border: 1px solid #242a36; background: #0c0e14; top: -1px; }
QTabBar::tab {
    background: transparent; color: #7b8399;
    border: none; border-bottom: 2px solid transparent;
    padding: 8px 18px; font-size: 10pt;
}
QTabBar::tab:hover { color: #c9d0de; }
QTabBar::tab:selected {
    color: #f0b429; border-bottom: 2px solid #f0b429; font-weight: bold;
}

/* ---------- 滚动条 ---------- */
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical {
    background: #2b3240; min-height: 28px; border-radius: 5px;
}
QScrollBar::handle:vertical:hover { background: #3d4657; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal {
    background: #2b3240; min-width: 28px; border-radius: 5px;
}
QScrollBar::handle:horizontal:hover { background: #3d4657; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* ---------- 分组导航 / 字段 ---------- */
QListWidget#groupList { background: #0c0e14; border: 1px solid #242a36; }
QListWidget#groupList::item {
    padding: 8px 10px; color: #7b8399; border-bottom: 1px solid #171b23;
}
QListWidget#groupList::item:hover { background: #161a23; color: #c9d0de; }
QListWidget#groupList::item:selected {
    background: #1e232e; color: #ffd24d; border-left: 3px solid #f0b429; font-weight: bold;
}
QLabel#fieldLabel { color: #7b8399; font-size: 9pt; }
QLabel#fieldLabel:disabled { color: #4e5565; }
QTextEdit#docView {
    font-family: Consolas, 'Microsoft YaHei UI'; font-size: 9pt; color: #98a2b3;
}

/* ---------- 弹窗 ---------- */
QDialog#hackerDlg { background: #101219; border: 1px solid #333b4a; }
QLabel#dlgTitle { color: #e8ebf2; font-size: 11.5pt; font-weight: bold; }
QLabel#dlgBody { color: #a0a8ba; font-size: 10pt; }
QFrame#dlgLine { color: #242a36; background: #242a36; max-height: 1px; border: none; }
QMessageBox { background: #101219; }
QMessageBox QLabel { color: #a0a8ba; }
QToolTip {
    background: #161a23; color: #d5dae6; border: 1px solid #333b4a;
    padding: 6px 8px;
}

QMenu {
    background: #161a23; color: #c9d0de; border: 1px solid #333b4a; padding: 4px;
}
QMenu::item { padding: 6px 20px; border-radius: 2px; }
QMenu::item:selected { background: #2a220c; color: #ffd24d; }
QMenu::item:checked { color: #f0b429; }
QMenu::separator { height: 1px; background: #242a36; margin: 4px 8px; }

/* ---------- 面板（Panel 组件） ---------- */
QFrame#panel { background: #101219; border: 1px solid #242a36; border-radius: 4px; }
QFrame#panel:hover { border: 1px solid #242a36; }
QFrame#panelHead {
    background: #161a23;
    border: none;
    border-bottom: 1px solid #242a36;
}
QLabel#panelTitle { color: #e8ebf2; font-weight: bold; font-size: 10pt; }
QLabel#panelHint { color: #7b8399; font-size: 8.5pt; }
QFrame#panelBody { background: transparent; border: 0px; }

/* ---------- 左栏三大键 ---------- */
QPushButton#railBtn {
    text-align: left;
    padding: 0 14px 0 16px;
    border: 1px solid #242a36;
    border-left: 3px solid #333b4a;
    border-radius: 3px;
    background: #131620;
    color: #e8ebf2;
    font-weight: bold;
    font-size: 10.5pt;
}
QPushButton#railBtn:hover {
    background: #1e232e; border: 1px solid #3d4657; border-left: 3px solid #f0b429;
    color: #ffffff;
}
QPushButton#railBtn:pressed {
    background: #f0b429; border: 1px solid #ffd24d; border-left: 3px solid #ffd24d;
    color: #14100a;
}
QPushButton#railBtn[variant="primary"] {
    border-left: 3px solid #f0b429;
    color: #ffd24d;
}
QPushButton#railBtn[variant="danger"] {
    border-left: 3px solid #6d2a2f;
    color: #d8c7c9;
}
QPushButton#railBtn:disabled {
    background: #0c0e13;
    border: 1px solid #1b1f28;
    border-left: 3px solid #1b1f28;
    color: #4e5565;
}
/* 悬停 / 按下必须写在 variant 之后：QSS 同位优先级靠「后写的赢」，
   否则 primary/danger 会把 hover 整条盖掉（表现就是「点了没反应」）。 */
QPushButton#railBtn[variant="primary"]:hover {
    background: #1e232e; border: 1px solid #3d4657; border-left: 3px solid #ffd24d;
    color: #ffffff;
}
QPushButton#railBtn[variant="primary"]:pressed {
    background: #f0b429; border: 1px solid #ffd24d; border-left: 3px solid #ffd24d;
    color: #14100a;
}
QPushButton#railBtn[variant="danger"]:hover {
    background: #241216; border: 1px solid #4a2126; border-left: 3px solid #e5484d;
    color: #ffb3b7;
}
QPushButton#railBtn[variant="danger"]:pressed {
    background: #e5484d; border: 1px solid #ff7a7e; border-left: 3px solid #ff7a7e;
    color: #1a0507;
}

QPushButton#railRefresh {
    text-align: left; padding: 5px 14px; border: 1px solid #242a36;
    background: #131620; color: #a0a8ba; font-weight: bold; font-size: 10pt;
}
QPushButton#railRefresh:hover { background: #1e232e; border: 1px solid #3d4657; color: #e8ebf2; }

/* 面板标题栏里的小方按钮（服务器状态 → 扫描局域网） */
QPushButton#panelMini {
    border: 1px solid #2b3240; background: #1e232e; color: #c9d0de;
    font-size: 11pt; font-weight: bold; padding: 0; border-radius: 3px;
}
QPushButton#panelMini:hover { background: #f0b429; border: 1px solid #ffd24d; color: #14100a; }
QPushButton#panelMini:pressed { background: #c9941f; border: 1px solid #ffd24d; color: #14100a; }
QPushButton#panelMini:disabled { background: #0b0d12; border: 1px solid #1b1f28; color: #4e5565; }

/* 服务器状态下方的局域网服务器下拉 */
QComboBox#statCombo {
    background: #0d1017; border: 1px solid #242a36; color: #a0a8ba;
    font-size: 9pt; padding: 1px 4px; min-height: 18px; max-height: 20px;
    border-radius: 3px;
}
QComboBox#statCombo:hover { border: 1px solid #333b4a; }
QComboBox#statCombo:focus { border: 1px solid #f0b429; }
QComboBox#statCombo QAbstractItemView {
    background: #161a23; color: #d5dae6; border: 1px solid #333b4a;
    selection-background-color: #2a220c; selection-color: #ffd24d;
}

/* 客户端模式开关（标题栏右侧） */
QPushButton#modeToggle {
    text-align: left; padding: 0 10px; border: 1px solid #2b3240;
    background: #161a23; color: #a0a8ba; font-weight: bold; font-size: 10pt;
}
QPushButton#modeToggle:hover { background: #1e232e; border: 1px solid #3d4657; color: #e8ebf2; }
QPushButton#modeToggle:checked {
    background: #1c1708; border: 1px solid #f0b429; color: #ffd24d;
}
QPushButton#modeToggle:checked:hover { background: #2a220c; border: 1px solid #ffd24d; color: #ffe680; }
QPushButton#modeToggle:checked:pressed { background: #f0b429; border: 1px solid #ffd24d; color: #14100a; }
QPushButton#modeToggle[place="top"] {
    text-align: center; padding: 0 12px; font-size: 9pt;
    border: 1px solid #2b3240; background: #161a23; color: #a0a8ba;
}
QPushButton#modeToggle[place="top"]:hover {
    background: #1e232e; border: 1px solid #3d4657; color: #e8ebf2;
}
QPushButton#modeToggle[place="top"]:pressed {
    background: #333b4a; border: 1px solid #55607a; color: #ffffff;
}
QPushButton#modeToggle[place="top"]:checked {
    background: #1c1708; border: 1px solid #f0b429; color: #ffd24d; font-weight: bold;
}
QPushButton#modeToggle[place="top"]:checked:hover {
    background: #2a220c; border: 1px solid #ffd24d; color: #ffe680;
}
QPushButton#modeToggle[place="top"]:checked:pressed {
    background: #f0b429; border: 1px solid #ffd24d; color: #14100a;
}

/* 标题栏功能键 */
QPushButton#topBtn {
    border: 1px solid #2b3240; background: #161a23; color: #c9d0de;
    font-size: 9pt; padding: 0 12px; border-radius: 3px;
}
QPushButton#topBtn:hover { background: #1e232e; border: 1px solid #3d4657; color: #e8ebf2; }
QPushButton#topBtn:pressed { background: #f0b429; border: 1px solid #ffd24d; color: #14100a; }
QPushButton#topBtn:disabled { background: #0b0d12; border: 1px solid #1b1f28; color: #4e5565; }
QPushButton#topBtn[new="1"] {
    border: 1px solid #f0b429; background: #1c1708; color: #ffd24d; font-weight: bold;
}
QPushButton#topBtn[new="1"]:hover { background: #2a220c; border: 1px solid #ffd24d; color: #ffe680; }
QPushButton#topBtn[new="1"]:pressed { background: #f0b429; color: #14100a; }

/* 子页签 */
QPushButton#subTab {
    background: transparent; border: 1px solid #242a36; color: #7b8399;
    padding: 6px 16px; border-radius: 3px;
}
QPushButton#subTab:hover { color: #c9d0de; border: 1px solid #3d4657; background: #161a23; }
QPushButton#subTab:checked {
    background: #2a220c; border: 1px solid #f0b429; color: #ffd24d; font-weight: bold;
}

/* 功能列表（可折叠树） */
QTreeWidget#funcList { background: #0c0e14; border: 1px solid #242a36; padding: 4px; }
QTreeWidget#funcList::branch { image: none; }          /* 折叠箭头用文字三角，去掉系统箭头 */
/* 注意：这里不能写 color —— QSS 的 color 会覆盖 item 的 setForeground，
   导致分类标题的琥珀黄被冲成白灰。文字颜色统一由 item.setForeground 控制。 */
QTreeWidget#funcList::item {
    padding: 8px 10px; border-left: 2px solid transparent;
}
QTreeWidget#funcList::item:hover { background: #161a23; }
QTreeWidget#funcList::item:selected {
    background: #1e232e; color: #ffd24d; border-left: 2px solid #f0b429; font-weight: bold;
}
/* 客户端模式下用不到的服务端功能：置灰且不吃 hover */
QTreeWidget#funcList::item:disabled { color: #3b4250; background: transparent; }
QTreeWidget#funcList::item:disabled:hover { background: transparent; color: #3b4250; }

/* 状态行 */
QLabel#statLabel { color: #7b8399; font-size: 9pt; }
QLabel#statValue { color: #d5dae6; font-size: 9pt; }
QLineEdit#statEdit {
    background: #0d1017; border: 1px solid #242a36; color: #35c2d4;
    padding: 2px 6px; font-size: 9pt; max-height: 22px; border-radius: 3px;
}
QLineEdit#statEdit:focus { border: 1px solid #f0b429; background: #12151d; }

/* CFG 页 */
QLabel#cfgGroup { color: #f0b429; font-weight: bold; font-size: 10pt; }
QLabel#cfgLabel { color: #c9d0de; font-size: 9pt; }
QLabel#cfgKey { color: #7b8399; font-size: 9pt; }
QLabel#cfgUnit { color: #7b8399; font-size: 9pt; padding-left: 2px; }
QWidget#cfgHolder { background: #0a0b0e; }
QLineEdit#cfgInput, QSpinBox#cfgInput, QDoubleSpinBox#cfgInput, QComboBox#cfgInput {
    background: #0d1017; border: 1px solid #242a36; color: #e8ebf2;
    padding: 2px 8px; min-height: 20px; border-radius: 3px;
}
QLineEdit#cfgInput:focus, QSpinBox#cfgInput:focus, QDoubleSpinBox#cfgInput:focus, QComboBox#cfgInput:focus {
    border: 1px solid #f0b429; background: #12151d;
}
QLineEdit#cfgSearch {
    background: #0d1017; border: 1px solid #242a36; color: #e8ebf2;
    padding: 0 10px; border-radius: 3px;
}
QLineEdit#cfgSearch:focus { border: 1px solid #f0b429; background: #12151d; }
QLabel#docState { color: #7b8399; font-size: 9pt; }

/* Inedia 难度卡片 */
QFrame#inediaCard { background: #101219; border: 1px solid #242a36; border-radius: 4px; }
QFrame#inediaCard:hover { border: 1px solid #333b4a; }
QFrame#inediaCard[on="1"] { background: #1a1608; border: 1px solid #f0b429; }
QLabel#inediaTitle { color: #e8ebf2; font-size: 12pt; font-weight: bold; }
QLabel#inediaDesc { color: #7b8399; font-size: 9pt; }
QLabel#inediaKey { color: #c9d0de; font-size: 9pt; }
QLabel#inediaBadge { color: #f0b429; font-size: 9pt; font-weight: bold; }
QPushButton#inediaApply {
    border: 1px solid #4a3a10; background: #1c1708; color: #f0b429;
    padding: 5px 0; border-radius: 3px;
}
QPushButton#inediaApply:hover { background: #2a220c; border: 1px solid #f0b429; color: #ffd24d; }
QPushButton#inediaApply:disabled { border: 1px solid #1b1f28; background: #0b0d12; color: #4e5565; }
QTableWidget#inediaTable { font-size: 9pt; }
"""

# ---------- 黑客风弹窗（统一替换原生白底 QMessageBox） ----------
class HackerDialog(QDialog):
    """深色终端风格消息框；result_index: 0=第一个按钮, 1=第二个..."""

    def __init__(self, parent, title, body, buttons, default_index=None):
        super().__init__(parent)
        self.setObjectName("hackerDlg")
        self.setWindowTitle(title)
        self.setMinimumWidth(520)
        self.result_index = None
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 12)
        v.setSpacing(10)
        head = QLabel('<span style="color:#f0b429;">&#9654;</span>&nbsp; ' + title)
        head.setTextFormat(Qt.TextFormat.RichText)
        head.setObjectName("dlgTitle")
        v.addWidget(head)
        line = QFrame()
        line.setObjectName("dlgLine")
        line.setFrameShape(QFrame.HLine)
        v.addWidget(line)
        text = QLabel(body)
        text.setObjectName("dlgBody")
        text.setWordWrap(True)
        text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(text)
        h = QHBoxLayout()
        h.addStretch()
        self._buttons = []
        for i, label in enumerate(buttons):
            b = QPushButton(label)
            if label in ("OK", "Yes", "确定", "是") or (i == 0 and default_index == 0):
                b.setObjectName("primary")      # 默认动作 = 青色实心主按钮
            elif label in ("No", "Cancel", "否", "取消"):
                b.setObjectName("danger")
            b.clicked.connect(lambda _, idx=i: self._choose(idx))
            h.addWidget(b)
            self._buttons.append(b)
        v.addLayout(h)
        if default_index is not None and 0 <= default_index < len(self._buttons):
            self._buttons[default_index].setDefault(True)

    def _choose(self, idx):
        self.result_index = idx
        self.accept()


class CloseActionDialog(QDialog):
    """点窗口 X 时的选择框：最小化到系统托盘 / 直接退出，并勾选是否记住。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("hackerDlg")
        self.setWindowTitle("关闭启动器")
        self.setMinimumWidth(540)
        self.choice = None          # "tray" / "exit" / None(取消)
        self.remember = True
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 12)
        v.setSpacing(10)

        head = QLabel('<span style="color:#f0b429;">&#9654;</span>&nbsp; 关闭启动器')
        head.setTextFormat(Qt.TextFormat.RichText)
        head.setObjectName("dlgTitle")
        v.addWidget(head)

        line = QFrame()
        line.setObjectName("dlgLine")
        line.setFrameShape(QFrame.HLine)
        v.addWidget(line)

        body = QLabel(
            "要退出程序，还是退出到系统托盘继续在后台运行？\n\n"
            "· 退出到系统托盘：窗口隐藏，托盘图标仍在；左键点图标可恢复窗口，右键菜单点「退出」才完全结束。\n"
            "· 直接关闭：启动器进程立即完全退出。")
        body.setObjectName("dlgBody")
        body.setWordWrap(True)
        v.addWidget(body)

        self.chk_remember = QCheckBox("记住我的选择，下次不再询问")
        self.chk_remember.setChecked(True)
        v.addWidget(self.chk_remember)

        h = QHBoxLayout()
        h.addStretch()
        b_cancel = QPushButton("取消")
        b_cancel.clicked.connect(self.reject)
        h.addWidget(b_cancel)
        b_exit = QPushButton("直接关闭")
        b_exit.setObjectName("danger")
        b_exit.clicked.connect(lambda: self._pick("exit"))
        h.addWidget(b_exit)
        b_tray = QPushButton("退出到系统托盘")
        b_tray.setObjectName("primary")
        b_tray.setDefault(True)
        b_tray.clicked.connect(lambda: self._pick("tray"))
        h.addWidget(b_tray)
        v.addLayout(h)

    def _pick(self, choice):
        self.choice = choice
        self.remember = bool(self.chk_remember.isChecked())
        self.accept()


class QMessageBox:
    """与原生 QMessageBox 静态调用兼容，但弹出深色黑客风对话框。"""
    Yes, No, Ok, Cancel = 1, 0, 1, 0

    @staticmethod
    def question(parent, title, text, *args, **kwargs):
        d = HackerDialog(parent, title, text, ["Yes", "No"], default_index=1)
        d.exec()
        return QMessageBox.Yes if d.result_index == 0 else QMessageBox.No

    @staticmethod
    def information(parent, title, text, *args, **kwargs):
        HackerDialog(parent, title, text, ["OK"]).exec()

    @staticmethod
    def warning(parent, title, text, *args, **kwargs):
        HackerDialog(parent, "⚠ " + title, text, ["OK"]).exec()

    @staticmethod
    def critical(parent, title, text, *args, **kwargs):
        HackerDialog(parent, "✖ " + title, text, ["OK"]).exec()


class ModCopyWorker(QThread):
    """后台线程：把一批模组复制到客户端/服务端两端，避免大目录卡死 GUI。"""
    progress = Signal(str)                       # 实时日志
    one_done = Signal(str, str, list, list)      # name, record, copied, skipped
    all_done = Signal(list, list)                # items[(name,record,copied,skipped)], errors[]

    def __init__(self, jobs, parent=None):
        # jobs: [(src_str, name, [target_path, ...], record_str), ...]
        super().__init__(parent)
        self.jobs = jobs

    def run(self):
        items, errors = [], []
        total = len(self.jobs)
        for idx, (src_str, name, targets, record) in enumerate(self.jobs, 1):
            self.progress.emit("COPY :: [%d/%d] %s" % (idx, total, name))
            src = Path(src_str)
            copied, skipped, made = [], [], []
            failed = None
            for t in targets:
                if t.resolve() == src.resolve():
                    skipped.append("%s（源即目标）" % t.name)
                    continue
                if t.exists():
                    skipped.append("%s（已存在，未覆盖）" % t.name)
                    continue
                try:
                    self.progress.emit("     ↳ 正在复制到 %s ..." % t.name)
                    shutil.copytree(src, t)
                    made.append(t)
                    copied.append(t.name)
                except Exception as e:
                    failed = "复制 %s → %s 失败：%s" % (name, t, e)
                    break
            if failed:
                # 回滚本次已复制目录，避免半安装
                for t in made:
                    shutil.rmtree(t, ignore_errors=True)
                errors.append(failed)
                self.progress.emit("     ✖ %s" % failed)
                continue
            items.append((name, record, copied, skipped))
            self.one_done.emit(name, record, copied, skipped)
        self.all_done.emit(items, errors)


# ---------- 局域网服务器扫描（Source A2S_INFO / Steam 查询协议） ----------
# DayZ 服务端在 Steam 查询端口上应答 A2S_INFO（SteamGameServer），
# 返回 appid=221100，名字/地图/人数都能读到——用它判定“这一格是不是 DayZ 服”。
A2S_INFO = b"\xFF\xFF\xFF\xFFTSource Engine Query\x00"
DAYZ_APPID = 221100


def _a2s_cstr(buf, i):
    """读一个 \x00 结尾的字符串，返回 (bytes 或 None, 新偏移)。"""
    end = buf.find(b"\x00", i)
    if end < 0:
        return None, len(buf)
    return buf[i:end], end + 1


def a2s_info(ip, port, timeout=0.32):
    """向 ip:port 发一次 A2S_INFO；是 DayZ 服就返回 dict，否则 None。

    部分服务端首次只回 challenge(0x41)，必须带 challenge 重发一次。
    任何网络异常都吞掉返回 None（扫描时大量主机本来就不应答）。
    """
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(timeout)
        try:
            s.connect((ip, int(port)))
            s.send(A2S_INFO)
            data = s.recv(2048)
            if len(data) >= 9 and data[:4] == b"\xFF\xFF\xFF\xFF" and data[4:5] == b"A":
                s.send(A2S_INFO + data[5:9])
                data = s.recv(2048)
        finally:
            s.close()
    except Exception:
        return None
    if len(data) < 6 or data[:4] != b"\xFF\xFF\xFF\xFF" or data[4:5] != b"I":
        return None
    i = 6                       # 4 头 + 'I' + protocol
    name, i = _a2s_cstr(data, i)
    gmap, i = _a2s_cstr(data, i)
    _folder, i = _a2s_cstr(data, i)
    game, i = _a2s_cstr(data, i)
    if name is None or game is None or i + 2 > len(data):
        return None
    appid = int.from_bytes(data[i:i + 2], "little")
    i += 2
    players = data[i] if i < len(data) else 0
    maxp = data[i + 1] if i + 1 < len(data) else 0
    # A2S_INFO 里 appid 只有 2 字节，221100 落成 0x5FAC(=24492)；完整 appid 在 EDF 的 GameID 里。
    # 所以两路判定：低位 appid 命中，或 game 字段里带 dayz。
    if appid != (DAYZ_APPID & 0xFFFF) and b"dayz" not in game.lower():
        return None
    return {
        "ip": ip,
        "qport": int(port),
        "name": name.decode("utf-8", "replace").strip() or "(无名称)",
        "map": (gmap or b"").decode("utf-8", "replace").strip(),
        "game": game.decode("utf-8", "replace").strip(),
        "appid": appid,
        "players": players,
        "maxplayers": maxp,
    }


def local_ipv4_list():
    """本机所有 IPv4（排除 127.*）：解析 ipconfig，拿不到就问 socket。"""
    out, seen = [], set()
    try:
        txt = subprocess.run(["ipconfig"], capture_output=True, text=True,
                             timeout=6, errors="ignore",
                             creationflags=0x08000000).stdout
        for line in txt.splitlines():
            if "IPv4" not in line and "IP Address" not in line:
                continue
            m = re.search(r"(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})", line)
            if m and not m.group(1).startswith("127.") and m.group(1) not in seen:
                seen.add(m.group(1))
                out.append(m.group(1))
    except Exception:
        pass
    if not out:
        try:
            out.append(socket.gethostbyname(socket.gethostname()))
        except Exception:
            pass
    return out


def arp_ipv4_list():
    """ARP 表里的 IPv4（覆盖最近通信过的其它网段/虚拟网卡主机）。"""
    out = []
    try:
        txt = subprocess.run(["arp", "-a"], capture_output=True, text=True,
                             timeout=6, errors="ignore",
                             creationflags=0x08000000).stdout
        for line in txt.splitlines():
            m = re.match(r"\s*(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\s+([0-9a-fA-F-]{11,17})", line)
            if not m:
                continue
            ip = m.group(1)
            if ip.startswith("127.") or ip.endswith(".255") or m.group(2).lower().startswith("ff-"):
                continue
            out.append(ip)
    except Exception:
        pass
    return out


def ping_ok(ip, timeout_ms=300):
    """ICMP ping 判断主机是否在线（返回码 0=通）。只看返回码，不解析输出编码。"""
    try:
        r = subprocess.run(["ping", "-n", "1", "-w", str(int(timeout_ms)), str(ip)],
                           capture_output=True, timeout=4, errors="ignore",
                           creationflags=0x08000000)
        return r.returncode == 0
    except Exception:
        return False


def udp_port_open(ip, port, timeout=0.4):
    """UDP 探测端口是否监听：无 ICMP 不可达（超时）= 端口监听中(开放)；
    ICMP 不可达(10054)= 端口关闭。必须先用 ping_ok 过滤掉不存在的主机，
    否则「不存在的主机」也会超时被误判为开放。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.connect((ip, int(port)))
        s.send(b"\x00")
        s.recv(1024)
        return True
    except socket.timeout:
        return True
    except OSError:
        return False
    finally:
        s.close()


def udp_dayz_probe(ip, game_port, timeout=0.4):
    """DayZ 服务端特征探测：game_port 与 game_port+2 两个 UDP 端口同时监听。
    双端口是 DayZ 专服的特征（路由器/手机/普通设备不会同时开两个连续 UDP 端口），
    用它代替单端口探测，能大幅压掉「防火墙静默丢弃」造成的误报。"""
    try:
        gp = int(game_port)
    except (TypeError, ValueError):
        gp = 2302
    return udp_port_open(ip, gp, timeout) and udp_port_open(ip, gp + 2, timeout)


def verify_dayz_server(ip, game_port, timeout=0.5):
    """验证 ip:game_port 是否为在线 DayZ 服务器（不依赖 A2S 查询端口）。
    返回 (status, detail)：
      online          → 主机在线且 DayZ 特征端口开放，可直连
      host_up_no_port → 主机在线但端口没开（服务器可能没启动）
      offline         → 主机离线/不可达
    """
    try:
        gp = int(game_port)
    except (TypeError, ValueError):
        gp = 2302
    if not ping_ok(ip):
        return "offline", "主机 %s 离线或不可达" % ip
    g1 = udp_port_open(ip, gp, timeout)
    g2 = udp_port_open(ip, gp + 2, timeout)
    if g1 and g2:
        return "online", "DayZ 服务器在线（特征端口 %d / %d 均开放）" % (gp, gp + 2)
    if g1:
        return "online", "游戏端口 %d 开放，服务器很可能在线" % gp
    return "host_up_no_port", "主机在线，但端口 %d / %d 未开放（服务器可能未启动）" % (gp, gp + 2)


class VerifyWorker(QThread):
    """后台线程：优先局域网互联查询，失败回退 UDP 端口探测。"""
    done = Signal(dict)                         # {source: interop|probe, ...}

    def __init__(self, ip, port, parent=None):
        super().__init__(parent)
        self.ip = ip
        self.port = int(port)

    def run(self):
        info = lan_query_server(self.ip)
        if info:
            self.done.emit({"source": "interop", "info": info})
            return
        st, detail = verify_dayz_server(self.ip, self.port)
        self.done.emit({"source": "probe", "status": st, "detail": detail})


# ---------- 局域网互联（服务端启动器 ↔ 客户端启动器 直接通信，不依赖 Steam/A2S） ----------
LAN_INTEROP_PORT = 2305            # 服务端启动器监听的互联端口（避开 DayZ 的 2302/2304）
LAN_QUERY = b"BM_QUERY"            # 客户端 → 服务端：查询就绪状态
LAN_RESP_PREFIX = "BM_RESP|"       # 服务端 → 客户端：状态快照前缀


def _parse_lan_resp(data):
    """解析服务端启动器的 BM_RESP 应答，返回 dict 或 None。"""
    txt = data.decode("utf-8", "replace")
    if not txt.startswith(LAN_RESP_PREFIX):
        return None
    parts = txt[len(LAN_RESP_PREFIX):].split("|")
    if len(parts) < 6:
        return None
    return {
        "verdict": parts[0], "hostname": parts[1], "ip": parts[2],
        "game_port": parts[3], "map": parts[4], "maxplayers": parts[5],
    }


def lan_query_server(ip, port=LAN_INTEROP_PORT, timeout=1.2):
    """客户端侧：向服务端启动器发一次互联查询，返回 dict 或 None。
    返回键：verdict(ready/loading/failed/corrupt/stopped)、hostname、ip、game_port、map、maxplayers。
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(LAN_QUERY, (ip, int(port)))
        data, _ = s.recvfrom(2048)
    except Exception:
        return None
    finally:
        s.close()
    return _parse_lan_resp(data)


def lan_broadcast_discover(timeout=1.2):
    """UDP 广播发现：向 255.255.255.255 与各子网广播地址发 BM_QUERY，
    收集服务端启动器的应答。返回 [{"ip": ip, "info": {...}}, ...]，
    自动过滤本机与 verdict=client（其它客户端机）的应答。"""
    out, seen = [], set()
    mine = set(local_ipv4_list())
    targets = set()
    for ip in mine:
        p = ip.split(".")
        if len(p) == 4 and all(x.isdigit() for x in p):
            targets.add("%s.%s.%s.255" % (p[0], p[1], p[2]))
    targets.add("255.255.255.255")
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(timeout)
    try:
        for t in targets:
            try:
                s.sendto(LAN_QUERY, (t, LAN_INTEROP_PORT))
            except Exception:
                pass
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                data, addr = s.recvfrom(2048)
            except socket.timeout:
                break
            except OSError:
                break
            ip = addr[0]
            if ip in seen or ip in mine:
                continue
            info = _parse_lan_resp(data)
            if not info or info.get("verdict") == "client":
                continue
            seen.add(ip)
            info = dict(info)
            info["ip"] = ip
            out.append({"ip": ip, "info": info})
    finally:
        try:
            s.close()
        except Exception:
            pass
    return out


def _lan_subnet_hosts():
    """本机私有网段 /24 全段主机（跳过本机）。"""
    mine = set(local_ipv4_list())
    hosts, seen = [], set()
    for ip in mine:
        if not re.match(r"^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)", ip):
            continue
        pre = ip.rsplit(".", 1)[0]
        for n in range(1, 255):
            h = "%s.%d" % (pre, n)
            if h in mine or h in seen:
                continue
            seen.add(h)
            hosts.append(h)
    return hosts


def _lan_subnet_discover(timeout=0.5):
    """网段扫描兜底：并发向 /24 每台主机发互联查询，谁应答谁是服务端启动器。"""
    hosts = _lan_subnet_hosts()
    out, seen = [], set()
    if not hosts:
        return out
    with ThreadPoolExecutor(max_workers=96) as ex:
        jobs = {ex.submit(lan_query_server, h, LAN_INTEROP_PORT, timeout): h for h in hosts}
        for fut in as_completed(jobs):
            h = jobs[fut]
            try:
                info = fut.result()
                if info and h not in seen and info.get("verdict") != "client":
                    seen.add(h)
                    info = dict(info)
                    info["ip"] = h
                    out.append({"ip": h, "info": info})
            except Exception:
                pass
    return out


def lan_discover_servers(timeout=1.8):
    """自动发现局域网服务端启动器：广播优先，无果则扫 /24 网段兜底。
    返回 [{"ip": ip, "info": {...}}, ...]，按就绪程度排序（ready 最前）。"""
    found = lan_broadcast_discover(timeout=0.9)
    if not found:
        found = _lan_subnet_discover(timeout=0.5)
    order = {"ready": 0, "loading": 1, "stopped": 2, "failed": 3, "corrupt": 4}
    found.sort(key=lambda d: order.get(d["info"].get("verdict"), 9))
    return found


class LanInteropServer(QThread):
    """服务端侧：监听互联端口，应答客户端启动器的就绪状态查询。
    只读主线程周期更新的快照字符串，绝不做任何 UI 操作（保证线程安全）。"""

    def __init__(self, status_provider, port=LAN_INTEROP_PORT, parent=None):
        super().__init__(parent)
        self.port = int(port)
        self._get = status_provider
        self._stop = False

    def run(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", self.port))
            s.settimeout(0.4)
        except OSError:
            return
        while not self._stop:
            try:
                data, addr = s.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            if data != LAN_QUERY:
                continue
            try:
                payload = self._get()
                if payload:
                    s.sendto(payload.encode("utf-8", "replace"), addr)
            except Exception:
                pass
        try:
            s.close()
        except Exception:
            pass

    def stop(self):
        self._stop = True


class LanDiscoverWorker(QThread):
    """后台线程：自动发现局域网里的服务端启动器（广播 + 网段扫描）。"""
    done = Signal(list)                         # [{"ip": ip, "info": {...}}, ...]

    def run(self):
        self.done.emit(lan_discover_servers())


class LanScanWorker(QThread):
    """后台线程：按 /24 扫一遍局域网，找应答 A2S_INFO 的 DayZ 服务器。"""
    progress = Signal(str)
    done = Signal(list, str)                     # servers[], error

    def __init__(self, hosts, ports, parent=None, game_port=2302):
        super().__init__(parent)
        self.hosts = list(hosts)
        self.ports = list(ports)
        self.game_port = int(game_port)

    def run(self):
        found, seen, errors = [], set(), []
        total = max(1, len(self.hosts) * len(self.ports))
        finished = 0
        try:
            with ThreadPoolExecutor(max_workers=96) as ex:
                jobs = {ex.submit(a2s_info, h, p): (h, p)
                        for h in self.hosts for p in self.ports}
                for fut in as_completed(jobs):
                    finished += 1
                    try:
                        info = fut.result()
                    except Exception:
                        info = None
                    if info:
                        key = (info["ip"], info["qport"])
                        if key not in seen:
                            seen.add(key)
                            found.append(info)
                    if finished % 200 == 0:
                        self.progress.emit("LAN :: 已探测 %d/%d 个地址端口 …（已发现 %d 台）"
                                           % (finished, total, len(found)))
        except Exception as e:
            errors.append(str(e))
        # 阶段2：A2S 未命中 → ping 过滤在线主机 → UDP 探测 2302 端口兜底。
        # 局域网私服通常不开放 steamQueryPort（A2S 扫不到），但游戏端口 2302 一定在监听；
        # 用「ping 确认在线 + UDP 2302 端口开放」把这类服务器揪出来。
        a2s_ips = {info["ip"] for info in found}
        probe_hosts = [h for h in self.hosts if h not in a2s_ips]
        if probe_hosts:
            self.progress.emit("LAN :: A2S 未命中，ping 探测 %d 台主机…" % len(probe_hosts))
            alive = []
            try:
                with ThreadPoolExecutor(max_workers=96) as ex:
                    pjobs = {ex.submit(ping_ok, h): h for h in probe_hosts}
                    for fut in as_completed(pjobs):
                        h = pjobs[fut]
                        try:
                            if fut.result():
                                alive.append(h)
                        except Exception:
                            pass
            except Exception as e:
                errors.append(str(e))
            if alive:
                self.progress.emit("LAN :: 在线主机 %d 台，双端口探测 %d/%d …"
                                   % (len(alive), self.game_port, self.game_port + 2))
                try:
                    with ThreadPoolExecutor(max_workers=96) as ex:
                        ujobs = {ex.submit(udp_dayz_probe, h, self.game_port): h for h in alive}
                        for fut in as_completed(ujobs):
                            h = ujobs[fut]
                            try:
                                if fut.result():
                                    key = (h, self.game_port)
                                    if key not in seen:
                                        seen.add(key)
                                        found.append({
                                            "ip": h, "qport": self.game_port, "game_port": self.game_port,
                                            "name": "(端口探测)", "map": "", "game": "",
                                            "appid": 0, "players": 0, "maxplayers": 0,
                                            "probe_only": True,
                                        })
                            except Exception:
                                pass
                except Exception as e:
                    errors.append(str(e))
        found.sort(key=lambda d: (-d["players"], d["ip"]))
        self.done.emit(found, "；".join(errors))


# ---------- 路径自动探测 ----------
if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent
_env_root = os.environ.get("DAYZ_PACKAGE_ROOT")
if _env_root and Path(_env_root).is_dir():
    ROOT = Path(_env_root)

DATA_DIR = ROOT / "data"                      # 运行期数据统一放 <根>/data，根目录只留 exe 与游戏目录
CONFIG_PATH = DATA_DIR / CONFIG_NAME


def resolve_config_path():
    """返回配置文件路径。

    优先 <根>/data/launcher_config.json；若首次运行只在根目录发现旧配置，
    自动迁移到 data/ 后继续使用。迁移失败则退回旧位置，绝不丢挂载列表。
    """
    if CONFIG_PATH.is_file():
        return CONFIG_PATH
    legacy = ROOT / CONFIG_NAME
    if legacy.is_file():
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            shutil.move(str(legacy), str(CONFIG_PATH))
            return CONFIG_PATH
        except Exception:
            return legacy
    return CONFIG_PATH


CLIENT_DIR = ROOT / "DayZ"
SERVER_DIR = ROOT / "DayZServer"
CLIENT_EXE = CLIENT_DIR / "DayZ_x64.exe"
SERVER_EXE = SERVER_DIR / "DayZServer_x64.exe"
SERVER_CFG = SERVER_DIR / "serverDZ.cfg"


# ---------- 版本与自动更新 ----------
APP_VERSION = "1.30.12"
UPDATE_OWNER = "1049857372-droid"
UPDATE_REPO = "dayz-launcher"
UPDATE_PAGE = "https://github.com/%s/%s/releases/latest" % (UPDATE_OWNER, UPDATE_REPO)

# version.json 多源轮询：jsDelivr CDN 国内最快 → raw 直连 → 两个加速代理
VER_SOURCES = (
    "https://cdn.jsdelivr.net/gh/%s/%s@main/version.json" % (UPDATE_OWNER, UPDATE_REPO),
    "https://raw.githubusercontent.com/%s/%s/main/version.json" % (UPDATE_OWNER, UPDATE_REPO),
    "https://ghproxy.net/https://raw.githubusercontent.com/%s/%s/main/version.json"
    % (UPDATE_OWNER, UPDATE_REPO),
    "https://gh-proxy.com/https://raw.githubusercontent.com/%s/%s/main/version.json"
    % (UPDATE_OWNER, UPDATE_REPO),
)
# ★ 主源走 Releases API：实时、权威，没有 CDN 缓存滞后问题
#   （jsDelivr 的 @main 会缓存十几小时，发完新版老用户查不到，只能降级做备源）
GITHUB_API_LATEST = "https://api.github.com/repos/%s/%s/releases/latest" % (
    UPDATE_OWNER, UPDATE_REPO)
# exe 下载镜像前缀，空串 = 直连
DL_MIRRORS = ("", "https://ghproxy.net/", "https://gh-proxy.com/", "https://ghfast.top/")


def ver_tuple(s):
    """'v1.30.2' → (1, 30, 2)；解析不出返回 ()。"""
    s = str(s or "").strip().lstrip("vV")
    out = []
    for part in s.split("."):
        m = re.match(r"\d+", part)
        if not m:
            break
        out.append(int(m.group()))
    return tuple(out)


def ver_newer(remote, local=None):
    """remote 是否比 local（默认当前版本）新。"""
    r = ver_tuple(remote)
    l = ver_tuple(local if local is not None else APP_VERSION)
    return bool(r) and r > l


def launcher_exe_path():
    """当前运行的 exe 路径；源码态返回 None。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return None


def _url_opener():
    """尊重 Windows 系统代理（Clash / Steam++ 等）；环境变量有值时优先。

    环境变量 DAYZ_LAUNCHER_INSECURE=1 时跳过证书校验（本机走自签反代调试用）。
    """
    proxies = {}
    try:
        proxies = {k: v for k, v in urllib.request.getproxies().items() if v}
    except Exception:
        proxies = {}
    if not proxies.get("https"):
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
            try:
                enable, _ = winreg.QueryValueEx(key, "ProxyEnable")
                srv, _ = winreg.QueryValueEx(key, "ProxyServer")
            finally:
                winreg.CloseKey(key)
            if enable and srv:
                if "=" in srv:                       # http=1.2.3.4:8080;https=...
                    for seg in srv.split(";"):
                        if "=" in seg:
                            name, addr = seg.split("=", 1)
                            name = name.strip().lower()
                            if name in ("http", "https"):
                                proxies[name] = "http://" + addr.strip()
                else:                                # 单地址，http/https 同用
                    proxies["http"] = "http://" + srv.strip()
                    proxies["https"] = "http://" + srv.strip()
        except Exception:
            pass
    handlers = [urllib.request.ProxyHandler(proxies)]
    if os.environ.get("DAYZ_LAUNCHER_INSECURE") == "1":
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        handlers.append(urllib.request.HTTPSHandler(context=ctx))
    return urllib.request.build_opener(*handlers)


def http_get(url, timeout=8, max_bytes=1 << 20, extra_headers=None):
    """GET 并返回 bytes。非 200 抛异常。"""
    headers = {
        "User-Agent": "DayZLauncher/%s" % APP_VERSION,
        "Accept": "*/*",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with _url_opener().open(req, timeout=timeout) as r:
        code = getattr(r, "status", 200) or 200
        if code != 200:
            raise RuntimeError("HTTP %s" % code)
        return r.read(max_bytes)


def _manifest_from_api(timeout=8):
    """从 Releases API 组装清单：实时无缓存，sha256 从 Release 说明里提取。"""
    raw = http_get(GITHUB_API_LATEST, timeout=timeout, max_bytes=512 * 1024,
                   extra_headers={"Accept": "application/vnd.github+json"})
    d = json.loads(raw.decode("utf-8"))
    tag = str(d.get("tag_name") or "").strip().lstrip("vV")
    if not tag:
        raise RuntimeError("Release 没有 tag_name")
    asset = None
    for a in (d.get("assets") or []):
        if str(a.get("name", "")).lower().endswith(".exe"):
            asset = a
            break
    if not asset:
        raise RuntimeError("Release 没有 exe 附件")
    body = d.get("body") or ""
    m = re.search(r"SHA256[:\s]+([0-9a-fA-F]{64})", body)
    notes = []
    for ln in body.splitlines():
        s = ln.strip().lstrip("-*·> ").strip()
        if not s or s.startswith("#") or s.startswith("```"):
            continue
        if s.upper().startswith("SHA256") or s.startswith("大小"):
            continue
        notes.append(s)
    return {
        "version": tag,
        "tag": "v" + tag,
        "url": asset.get("browser_download_url", ""),
        "asset_name": asset.get("name", ""),
        "size": asset.get("size") or 0,
        "sha256": (m.group(1).lower() if m else ""),
        "notes": "\n".join(notes)[:1200],
        "_source": GITHUB_API_LATEST,
    }


def fetch_manifest(timeout=6):
    """先试 Releases API（实时），再按 VER_SOURCES 取静态清单。全失败抛最后一个异常。"""
    last = None
    try:
        return _manifest_from_api(timeout=max(timeout, 8))
    except Exception as e:
        last = e
    for url in VER_SOURCES:
        try:
            raw = http_get(url, timeout=timeout, max_bytes=256 * 1024)
            data = json.loads(raw.decode("utf-8-sig"))
            if isinstance(data, dict) and data.get("version"):
                data["_source"] = url
                return data
            last = RuntimeError("清单缺 version 字段：%s" % url)
        except Exception as e:
            last = e
    raise last or RuntimeError("没有可用的更新源")


class UpdateCheckWorker(QThread):
    """后台取版本清单，避免 UI 卡住。"""
    done = Signal(bool, object)          # (ok, manifest | 错误文本)

    def run(self):
        try:
            self.done.emit(True, fetch_manifest())
        except Exception as e:
            self.done.emit(False, "%s: %s" % (type(e).__name__, e))


class UpdateDownloadWorker(QThread):
    """下载新 exe，逐个镜像重试，边下边报进度。"""
    progress = Signal(int, int)          # 已下载, 总字节（0 表示未知）
    done = Signal(bool, str)             # (ok, 本地路径 | 错误文本)

    def __init__(self, url, dest, sha256="", mirrors=DL_MIRRORS):
        super().__init__()
        self.url = url
        self.dest = Path(dest)
        self.sha256 = (sha256 or "").strip().lower()
        self.mirrors = mirrors

    def run(self):
        last = "无可用下载地址"
        for prefix in self.mirrors:
            target = self.url
            if prefix:
                if prefix.endswith("/") and target.startswith("https://"):
                    target = prefix + target
                else:
                    target = prefix + target
            try:
                self.dest.parent.mkdir(parents=True, exist_ok=True)
                req = urllib.request.Request(target, headers={
                    "User-Agent": "DayZLauncher/%s" % APP_VERSION,
                    "Accept": "*/*",
                })
                h = hashlib.sha256()
                got = 0
                tmp = self.dest.with_suffix(".part")
                with _url_opener().open(req, timeout=30) as r:
                    total = int(r.headers.get("Content-Length") or 0)
                    with open(tmp, "wb") as f:
                        while True:
                            chunk = r.read(256 * 1024)
                            if not chunk:
                                break
                            f.write(chunk)
                            h.update(chunk)
                            got += len(chunk)
                            self.progress.emit(got, total)
                if total and got != total:
                    last = "下载不完整（%d/%d）" % (got, total)
                    tmp.unlink(missing_ok=True)
                    continue
                if self.sha256 and h.hexdigest().lower() != self.sha256:
                    last = "SHA256 不匹配（得到 %s）" % h.hexdigest()[:16]
                    tmp.unlink(missing_ok=True)
                    continue
                tmp.replace(self.dest)
                self.done.emit(True, str(self.dest))
                return
            except Exception as e:
                last = "%s: %s" % (type(e).__name__, e)
                try:
                    self.dest.with_suffix(".part").unlink(missing_ok=True)
                except Exception:
                    pass
                continue
        self.done.emit(False, last)


def install_update(new_exe, exe_path):
    """写一个等待本进程退出的 bat，替换 exe 后自动重启。返回 bat 路径。"""
    new_exe = Path(new_exe)
    exe_path = Path(exe_path)
    name = exe_path.name
    bak = exe_path.with_name(name + ".old")
    bat = exe_path.with_name("_self_update.bat")
    script = (
        "@echo off\r\n"
        "chcp 936 >nul\r\n"
        "title DayZ Launcher Update\r\n"
        ":wait\r\n"
        'tasklist /fi "imagename eq %s" 2>nul | find /i "%s" >nul\r\n'
        "if errorlevel 1 goto go\r\n"
        "timeout /t 1 /nobreak >nul\r\n"
        "goto wait\r\n"
        ":go\r\n"
        'move /y "%s" "%s" >nul 2>nul\r\n'
        'copy /y "%s" "%s" >nul 2>nul\r\n'
        'if errorlevel 1 goto rollback\r\n'
        'start "" "%s"\r\n'
        'del "%%~f0" >nul 2>nul\r\n'
        "exit /b 0\r\n"
        ":rollback\r\n"
        'move /y "%s" "%s" >nul 2>nul\r\n'
        "echo 替换失败，已回滚到旧版本。\r\n"
        "pause\r\n"
        "exit /b 1\r\n"
    ) % (name, name, exe_path, bak, new_exe, exe_path, exe_path, bak, exe_path)
    bat.write_bytes(script.encode("gbk", "replace"))
    subprocess.Popen(["cmd", "/c", str(bat)],
                     creationflags=0x00000008,          # DETACHED_PROCESS
                     close_fds=True,
                     cwd=str(exe_path.parent))
    return bat

DEFAULT_PROFILE = "A_Profiles"
SERVER_PROFILES = SERVER_DIR / DEFAULT_PROFILE
MISSION_DIR = SERVER_DIR / "mpmissions"


def env_missing():
    """返回缺失的关键路径 [(标签, 路径)]；空列表表示整合包环境完整。"""
    checks = (
        ("客户端目录", CLIENT_DIR),
        ("客户端程序 DayZ_x64.exe", CLIENT_EXE),
        ("服务端目录", SERVER_DIR),
        ("服务端程序 DayZServer_x64.exe", SERVER_EXE),
        ("服务端配置 serverDZ.cfg", SERVER_CFG),
        ("地图目录 mpmissions", MISSION_DIR),
    )
    return [(name, path) for name, path in checks if not path.exists()]


def env_summary():
    """把 env_missing() 归纳成一句话，用于左侧状态行。"""
    missing = env_missing()
    if not missing:
        return "完整", True
    names = {n for n, _ in missing}
    has_client = any(n.startswith("客户端") for n in names)
    has_server = any(n.startswith("服务端") or n.startswith("地图") for n in names)
    if has_client and has_server:
        return "双端缺失", False
    if has_client:
        return "缺客户端", False
    if has_server:
        return "缺服务端", False
    return "配置缺失", False


def missions_root():
    """地图根目录：标准包是 <根>/DayZServer/mpmissions；老包（如 dayz1.30 解压结构）直接是 <根>/mpmissions。"""
    if MISSION_DIR.is_dir():
        return MISSION_DIR
    alt = ROOT / "mpmissions"
    return alt if alt.is_dir() else MISSION_DIR


def detect_missions():
    d = missions_root()
    if not d.is_dir():
        return []
    return sorted(p.name for p in d.iterdir() if p.is_dir())


def detect_existing_profiles():
    """扫描服务端目录下已有的 -profiles 文件夹，返回名字列表（A_Profiles 优先）。

    删除 data / 首次启动时用：磁盘上已有 A_Profiles 就直接读取，绝不另建
    !Server-Profiles；一个都没有时由调用方回落到 DEFAULT_PROFILE 新建。
    排除 PROFILE_SKIP（系统目录）和 @ 模组包。
    """
    base = SERVER_EXE.parent
    if not base.is_dir():
        return []
    found = []
    try:
        for p in base.iterdir():
            n = p.name
            if not p.is_dir() or n.startswith((".", "@")) or n in PROFILE_SKIP:
                continue
            if n.lower().endswith("profiles"):
                found.append(n)
    except OSError:
        return []
    found.sort(key=lambda n: (n != DEFAULT_PROFILE, n.lower()))
    return found


def pick_default_profile():
    """启动时决定默认 -profiles 目录名：已有 A_Profiles 优先，否则用 A_Profiles 待新建。"""
    found = detect_existing_profiles()
    return found[0] if found else DEFAULT_PROFILE


# ---------- 玩家存档（地图 storage_*/players.db） ----------
# ★ DayZ 1.24+ 的 players.db：Players(Id INTEGER PK, Alive INTEGER, UID CHAR(64), Data BLOB)。
#   UID 并不是明文 Steam64，而是 base64(sha256(steamID 十进制字符串))——已用实测存档验证。
#   所以「UID → SteamID」不可逆，只能靠 RPT 日志里 `steamID=7000...` 正向算回来匹配。
PLAYER_DB_NAME = "players.db"

RPT_FILE_RE = re.compile(
    r"^DayZServer_x64_(\d{4})-(\d{2})-(\d{2})_(\d{2})-(\d{2})-(\d{2})\.RPT$", re.I)
# 16:44:08.447 Player Player (id=NnQk... pos=<6013.0, 2031.9, 4.6>) has connected.
RPT_LINE_ID = re.compile(
    r"^\s*(\d{2}):(\d{2}):(\d{2})\.(\d{3})\s+Player\s+(.+?)\s+\(id=([A-Za-z0-9+/=]{8,})\s+pos=")
# 16:44:08.447 Player "Player" (steamID=76561199090540661 pos=<6013.0, 2031.9, 4.6>) is connected
RPT_LINE_STEAM = re.compile(
    r'^\s*(\d{2}):(\d{2}):(\d{2})\.(\d{3})\s+Player\s+"?(.*?)"?\s+\(steamID=(\d{10,})')


def steam_to_uid(steam_id):
    """Steam64 → players.db 的 UID（base64(sha256(steamID))）；非数字返回空串。"""
    s = str(steam_id or "").strip()
    if not s.isdigit():
        return ""
    return base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode()


def player_storage_dirs(mission_dir):
    """列出 <地图>/storage_*/players.db，返回 [(storage 名, db 路径)]，按序号排序。"""
    out = []
    mission_dir = Path(mission_dir)
    if not mission_dir.is_dir():
        return out
    for d in sorted(mission_dir.iterdir(), key=lambda p: p.name):
        if not d.is_dir() or not d.name.startswith("storage_"):
            continue
        db = d / PLAYER_DB_NAME
        if db.is_file():
            out.append((d.name, db))
    return out


def read_player_rows(db_path):
    """读取 players.db 的玩家行：[{'row_id','uid','alive','size'}]。

    兼容两种 schema：新版 Players(Id, Alive, UID, Data) 与旧版 PlayerData(UID, PlayerData, ...)。
    读不到（占用/损坏/无表）返回空列表，绝不抛异常打断界面。
    """
    rows = []
    db_path = Path(db_path)
    if not db_path.is_file():
        return rows
    uri = db_path.resolve().as_uri() + "?mode=ro"
    con = None
    try:
        con = sqlite3.connect(uri, uri=True, timeout=2.0)
        tables = {r[0].lower() for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "players" in tables:
            for rid, alive, uid, size in con.execute(
                    "SELECT Id, Alive, UID, length(Data) FROM Players ORDER BY Id"):
                rows.append({"row_id": int(rid), "alive": int(alive or 0),
                             "uid": str(uid or ""), "size": int(size or 0)})
        elif "playerdata" in tables:
            cols = {r[1].lower() for r in con.execute("PRAGMA table_info(PlayerData)")}
            size_col = "length(PlayerData)" if "playerdata" in cols else "0"
            for n, (uid, size) in enumerate(con.execute(
                    "SELECT UID, %s FROM PlayerData ORDER BY rowid" % size_col), start=1):
                rows.append({"row_id": n, "alive": 0, "uid": str(uid or ""),
                             "size": int(size or 0)})
    except Exception:
        return rows
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass
    return rows


def parse_rpt_players(profiles_dir, max_files=40):
    """从历史 RPT 里提取 uid → {name, steam, last}。

    RPT 同时打两种行：`Player 名字 (id=UID pos=...)` 与
    `Player "名字" (steamID=7656... pos=...)`。前者给 UID，后者给 Steam64；
    用 steam_to_uid() 把两者对齐，比只按名字匹配可靠。
    """
    info = {}
    d = Path(profiles_dir)
    if not d.is_dir():
        return info
    files = []
    for p in d.iterdir():
        if p.is_file() and p.suffix.lower() == ".rpt":
            m = RPT_FILE_RE.match(p.name)
            if m:
                try:
                    base = datetime(*[int(x) for x in m.groups()])
                except ValueError:
                    continue
                try:
                    mt = p.stat().st_mtime
                except OSError:
                    mt = 0
                files.append((mt, base, p))
    files.sort(key=lambda t: t[0], reverse=True)

    def bump(uid, name, steam, when):
        cur = info.get(uid)
        if cur is None:
            info[uid] = {"name": (name or "").strip(), "steam": steam,
                         "last": when, "log": log_name}
            return
        if not cur["name"] and name:
            cur["name"] = name.strip()
        if not cur["steam"] and steam:
            cur["steam"] = steam
        if when and (cur["last"] is None or when > cur["last"]):
            cur["last"] = when

    for _, base, p in files[:max_files]:
        log_name = p.name
        try:
            with p.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    m = RPT_LINE_ID.match(line)
                    if m:
                        hh, mm, ss, ms = (int(m.group(i)) for i in range(1, 5))
                        try:
                            when = base.replace(hour=hh, minute=mm, second=ss,
                                                microsecond=ms * 1000)
                        except ValueError:
                            when = None
                        bump(m.group(6), m.group(5), "", when)
                        continue
                    m = RPT_LINE_STEAM.match(line)
                    if m:
                        hh, mm, ss, ms = (int(m.group(i)) for i in range(1, 5))
                        try:
                            when = base.replace(hour=hh, minute=mm, second=ss,
                                                microsecond=ms * 1000)
                        except ValueError:
                            when = None
                        steam = m.group(6)
                        uid = steam_to_uid(steam)
                        if uid:
                            bump(uid, m.group(5), steam, when)
        except OSError:
            continue
    return info


MOD_STORAGE_DIRS = ("communityframework", "expansion", "inedia", "cf", "sGunplay")


def storage_roots():
    """所有可能放地图的根：标准包 <根>/DayZServer/mpmissions，老包 <根>/mpmissions（两者都扫）。"""
    out = []
    for d in (MISSION_DIR, ROOT / "mpmissions"):
        if d.is_dir() and d not in out:
            out.append(d)
    return out


def rpt_profile_dirs():
    """找所有含 RPT 的 profiles 目录：标准位置与整合包根目录下的一级子目录。"""
    out = []
    for base in (SERVER_DIR, ROOT):
        if not base.is_dir():
            continue
        try:
            for d in base.iterdir():
                if not d.is_dir() or d in out:
                    continue
                if next(d.glob("DayZServer_x64_*.RPT"), None) is not None:
                    out.append(d)
        except OSError:
            pass
    return out


def parse_rpt_players_many(dirs):
    """合并多个 profiles 目录的玩家信息（后扫到的只补空缺 / 更新时间）。"""
    merged = {}
    for d in dirs:
        for uid, v in parse_rpt_players(d).items():
            cur = merged.get(uid)
            if cur is None:
                merged[uid] = dict(v)
                continue
            if not cur.get("name") and v.get("name"):
                cur["name"] = v["name"]
            if not cur.get("steam") and v.get("steam"):
                cur["steam"] = v["steam"]
            if v.get("last") and (cur.get("last") is None or v["last"] > cur["last"]):
                cur["last"] = v["last"]
                cur["log"] = v.get("log") or cur.get("log")
    return merged


def scan_storage_slots(roots, mission_filter=None):
    """列出 <地图根>/<地图>/storage_* 世界存档，并统计大小 / 文件数 / 玩家数 / 含哪些模组数据。

    一个 storage_N 目录 = 一份完整存档：data（世界实体）+ players.db（玩家）+ 各模组侧数据。
    roots 可传单个路径或路径列表（老包的地图可能直接放在整合包根目录）。
    """
    out = []
    if isinstance(roots, (str, Path)):
        roots = [roots]
    for missions_root in roots:
        out.extend(_scan_slots_one_root(Path(missions_root), mission_filter))
    return out


def _scan_slots_one_root(missions_root, mission_filter=None):
    out = []
    if not missions_root.is_dir():
        return out
    for mdir in sorted(missions_root.iterdir(), key=lambda p: p.name):
        if not mdir.is_dir():
            continue
        if mission_filter and mdir.name != mission_filter:
            continue
        for d in sorted(mdir.iterdir(), key=lambda p: p.name):
            if not d.is_dir() or not d.name.startswith("storage_"):
                continue
            size = files = 0
            newest = 0.0
            for f in d.rglob("*"):
                if not f.is_file():
                    continue
                try:
                    st = f.stat()
                except OSError:
                    continue
                size += st.st_size
                files += 1
                if st.st_mtime > newest:
                    newest = st.st_mtime
            db = d / PLAYER_DB_NAME
            players = len(read_player_rows(db)) if db.is_file() else 0
            mods = [n for n in MOD_STORAGE_DIRS if (d / n).is_dir()]
            out.append({"map": mdir.name, "name": d.name, "path": d, "db": db,
                        "root": missions_root,
                        "size": size, "files": files, "players": players,
                        "mods": mods,
                        "mtime": datetime.fromtimestamp(newest) if newest else None})
    return out


def backup_player_db(db_path, dest_dir):
    """用 sqlite 在线备份 API 复制一份 players.db（服务端没跑时等价于逐字节拷贝）。"""
    db_path = Path(db_path)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = dest_dir / ("%s.%s.bak" % (db_path.parent.name + "_" + db_path.stem, stamp))
    n = 1
    while dest.exists():
        dest = dest_dir / ("%s.%s_%d.bak" % (db_path.parent.name + "_" + db_path.stem, stamp, n))
        n += 1
    src = sqlite3.connect(str(db_path))
    try:
        out = sqlite3.connect(str(dest))
        try:
            with out:
                src.backup(out)
        finally:
            out.close()
    finally:
        src.close()
    # 玩家库备份同样只留前一版
    prune_matching(dest_dir, r"^%s\.\d{8}_\d{6}(?:_\d+)?\.bak$"
                   % re.escape(db_path.parent.name + "_" + db_path.stem), keep=1)
    return dest


def delete_player_rows(db_path, row_ids):
    """按 Id 删除玩家行（调用前必须先备份）；返回实际删除条数。"""
    ids = [int(x) for x in row_ids]
    if not ids:
        return 0
    con = sqlite3.connect(str(db_path))
    try:
        with con:
            cur = con.execute(
                "DELETE FROM Players WHERE Id IN (%s)" % ",".join("?" * len(ids)), ids)
            return cur.rowcount if cur.rowcount and cur.rowcount > 0 else len(ids)
    finally:
        con.close()


# ---------- 清理功能（仅作用于整合包内 DayZ / DayZServer，绝不出界） ----------
# ★ 只按扩展名白名单匹配，绝不用名字通配符：scripts.pbo / CrashReporter.exe
#   名字含 script/crash 但是游戏核心文件，用通配符会误删。
# ★ 边界锁定：每个待删文件必须位于对应根目录内（resolve 后判定）。
CLEANUP_KINDS = {
    "client_cache": {
        "title": "清理客户端缓存",
        "root": "DayZ",
        "globs": ("*.mdmp", "*.tmp", "KillFeedClient.json"),
        "dirs": ("DataCache", "cache"),
        "skip": frozenset({"addons", "battleye", "dta", "launcher", "steam_settings",
                           "emptysteamdepot", "mainmenu.enoch", "nasdara", "sakhal"}),
        "hint": ("范围：仅 DayZ 客户端目录。清理崩溃转储(*.mdmp)、临时文件(*.tmp)、"
                 "击杀缓存(KillFeedClient.json)，以及 DataCache/cache 缓存目录内的文件"
                 "（保留目录本身）。不碰 Addons/dta/steam_settings 等核心目录。"),
    },
    "server_log": {
        "title": "清理服务器日志",
        "root": "DayZServer",
        "globs": ("*.log", "*.rpt", "*.adm", "*.mdmp"),
        "dirs": (),
        "skip": frozenset({"addons", "dta", "keys", "mpmissions", "steam_settings",
                           "battleye", "docs", "server_manager", "nasdara", "sakhal"}),
        "hint": ("范围：仅 DayZServer 目录（含 A_Profiles 等 profiles 子目录）。"
                 "清理 *.log / *.rpt / *.adm / *.mdmp。不碰 addons/dta/keys/mpmissions/"
                 "serverDZ.cfg 等游戏与配置核心文件。"),
    },
    "client_log": {
        "title": "清理客户端日志",
        "root": "DayZ",
        "globs": ("*.log", "*.rpt", "*.adm"),
        "dirs": (),
        "skip": frozenset({"addons", "battleye", "dta", "launcher", "steam_settings",
                           "emptysteamdepot", "mainmenu.enoch", "nasdara", "sakhal"}),
        "hint": ("范围：仅 DayZ 客户端目录。清理文本日志 *.log / *.rpt / *.adm"
                 "（含子目录）。不碰任何 .pbo / .exe / .dll / .cfg 核心文件。"),
    },
}

# 核心文件保护（双保险：即使扩展名规则变化也绝不删这些）
CLEANUP_PROTECT = frozenset({
    "scripts.pbo", "crashreporter.exe", "dayz_x64.exe", "dayzdiag_x64.exe",
    "dayzserver_x64.exe", "serverdz.cfg", "ban.txt", "whitelist.txt",
})


# ---------- Inedia Infected AI 丧尸难度预设 ----------
# 归属：模组\@BMWF\addons\InediaInfectedAI.pbo
# 目标：<DayZServer>\<profiles>\Inedia\InediaInfectedAIConfig.json（约 55 KB / 400+ 参数）
# 策略：不重写整份配置，只覆盖真正影响体感的 28 个键的 "all" 槽；
#       highstr / mediumstr / lowstr 这些按丧尸类型细分的槽一个字都不动。
INEDIA_SUBDIR = "Inedia"
INEDIA_FILE = "InediaInfectedAIConfig.json"
INEDIA_PRESET_DIR = DATA_DIR / "inedia_presets"
# 玩家疼痛总闸：Players.PainSystemIsActive（int 0/1，非 Zombies 段的 dict+all 槽）
# 独立于三档丧尸难度，作为"叠加层"同步写进当前配置/base/三档预设，避免被整份覆盖冲掉。
INEDIA_PAIN_SECTION = "Players"
INEDIA_PAIN_KEY = "PainSystemIsActive"

# 扫描模组配置文件夹时排除的系统目录（它们不是 -profiles 目标）
PROFILE_SKIP = frozenset({
    "addons", "battleye", "dta", "keys", "mpmissions", "docs",
    "steam_settings", "server_manager", "logs", "$logs", "old", "backup",
})

# (键名, 中文说明, 休闲值, 硬核值)；「中等」列取基准配置里的真实值，不做任何覆盖
INEDIA_TUNING = (
    ("VisionRangeMultiplierDay", "视野倍率·白天", 0.75, 1.80),
    ("VisionRangeMultiplierNight", "视野倍率·夜晚", 0.30, 0.90),
    ("LongVisionMetersInSearchModeDay", "长视距·白天(米)", 30, 90),
    ("LongVisionMetersInSearchModeNight", "长视距·夜晚(米)", 0, 10),
    ("LongVisionPersistAfterIrritationSeconds", "锁定后保持追踪(秒)", 120, 480),
    ("SearchSphereRadiusMax", "索敌半径上限(米)", 14, 30),
    ("SearchSphereRadiusBurst", "冲刺索敌半径(米)", 18, 40),
    ("SpeedLimitInCalmMode", "巡逻速度", 2.4, 3.4),
    ("SpeedLimitInSearchMode", "搜索速度", 2.5, 3.5),
    ("SpeedLimitInChaseMode", "追击速度", 2.8, 3.4),
    ("SmellsSphereRadiusInCalmMode", "嗅觉半径·巡逻", 0.6, 1.5),
    ("SmellsSphereRadiusInSearchMode", "嗅觉半径·搜索", 1.2, 3.0),
    ("DamageToPlayerHealthMultiplier", "对玩家血量倍率", 0.45, 1.10),
    ("DamageToPlayerShockMultiplier", "对玩家休克倍率", 0.45, 1.10),
    ("DamageToPlayerInBlockHealthMultiplier", "格挡时血量倍率", 0.35, 0.85),
    ("DamageToPlayerStaminaPercent", "每次攻击扣体力(%)", 6, 18),
    ("MeleeAttacksDodgeChance", "近战闪避几率(%)", 0, 30),
    ("MeleeAttacksDodgeCooldownSeconds", "闪避冷却(秒)", 20, 6),
    ("JumpAttackChance", "跳扑几率(%)", 0, 8),
    ("UpJumpChancePercent", "翻越障碍几率(%)", 35, 100),
    ("UpJumpHeightMax", "翻越高度上限(米)", 1.2, 2.0),
    ("BreakingDoorsOpenChancePercent", "破门几率(%)", 0, 30),
    ("BreakingDoorsDestroyAfterOpenChancePercent", "破门后直接损毁(%)", 5, 25),
    ("ThrowingProjectilesHandlerIsActive", "丧尸投掷物品(1开/0关)", 0, 1),
    ("StunToPlayerChancePercent", "击晕玩家几率(%)", 4, 18),
    ("FastAttackToPlayerChancePercent", "快攻几率(%)", 15, 45),
    ("ScreamChancePercent", "嚎叫几率(%)", 3, 14),
    ("ScreamAttractsZombiesInRadius", "嚎叫引怪半径(米)", 12, 45),
    ("AttackPlayersUnconsciousHealthDamageLimit", "倒地后继续伤害上限", 10, 35),
)

# 「中等」档的独立参数组（介于休闲 ev 与硬核 hv 之间）。
# 早先中等=原样，导致当前配置恰为休闲时 easy/medium 内容重叠、切换无感，
# 现在三档各自固定，切换任意一档都有明确难度变化。
INEDIA_MEDIUM = {
    "VisionRangeMultiplierDay": 1.20,
    "VisionRangeMultiplierNight": 0.55,
    "LongVisionMetersInSearchModeDay": 55,
    "LongVisionMetersInSearchModeNight": 5,
    "LongVisionPersistAfterIrritationSeconds": 270,
    "SearchSphereRadiusMax": 21,
    "SearchSphereRadiusBurst": 27,
    "SpeedLimitInCalmMode": 2.8,
    "SpeedLimitInSearchMode": 2.9,
    "SpeedLimitInChaseMode": 3.1,
    "SmellsSphereRadiusInCalmMode": 1.0,
    "SmellsSphereRadiusInSearchMode": 2.0,
    "DamageToPlayerHealthMultiplier": 0.75,
    "DamageToPlayerShockMultiplier": 0.75,
    "DamageToPlayerInBlockHealthMultiplier": 0.60,
    "DamageToPlayerStaminaPercent": 11,
    "MeleeAttacksDodgeChance": 15,
    "MeleeAttacksDodgeCooldownSeconds": 13,
    "JumpAttackChance": 4,
    "UpJumpChancePercent": 65,
    "UpJumpHeightMax": 1.6,
    "BreakingDoorsOpenChancePercent": 20,
    "BreakingDoorsDestroyAfterOpenChancePercent": 14,
    "ThrowingProjectilesHandlerIsActive": 1,
    "StunToPlayerChancePercent": 10,
    "FastAttackToPlayerChancePercent": 28,
    "ScreamChancePercent": 8,
    "ScreamAttractsZombiesInRadius": 26,
    "AttackPlayersUnconsciousHealthDamageLimit": 20,
}

INEDIA_LEVELS = (
    ("hard", "硬核", "视野长、追得死、破门狠，适合老手抱团"),
    ("medium", "中等", "视野、速度、伤害居中，适合组队开荒"),
    ("easy", "休闲", "视野短、反应慢、伤害低，单人跑图不窒息"),
)

# 多槽开关类参数：配置里是 map<string,bool>（如 {"all":0,"SurvivorBase":0}），
# 套档时必须把所有槽统一写成本档值，否则 SurvivorBase 等细分槽残留旧值 → 关了还在扔。
INEDIA_MULTI_SLOT_KEYS = frozenset({"ThrowingProjectilesHandlerIsActive"})

# 卡片上摘要展示的 5 个代表参数（其余 24 项看下方对照表）
INEDIA_CARD_KEYS = frozenset({
    "VisionRangeMultiplierDay", "SpeedLimitInChaseMode",
    "DamageToPlayerHealthMultiplier", "BreakingDoorsOpenChancePercent",
    "ThrowingProjectilesHandlerIsActive",
})


def inedia_target_path(prof_name):
    """Inedia 配置的真实落点（跟随 -profiles 切换，不写死 A_Profiles）。"""
    return SERVER_EXE.parent / (prof_name or DEFAULT_PROFILE) / INEDIA_SUBDIR / INEDIA_FILE


# ---------- 钓鱼难度三档（NY FunFishing / FC FishEquip / Terje Skills） ----------
# 三份配置都在 <DayZServer>\<profiles>\ 下，跟随 -profiles 切换，不写死 A_Profiles：
#   NY_FunFishing/NY_FunFishing.json   — 咬钩后绿区小游戏难度（命中次数/扫描时长/绿区宽度）
#   FC_Mods/FC_Fish_Equip_config.json  — 鱼种出现概率 + 鱼竿损耗（只改 damageRod）
#   TerjeSettings/Skills.cfg           — Terje 渔猎技能参数（基础钓中率/损耗/剖鱼时间等）
# 策略：只覆盖三档表列出的键；鱼种概率、其它技能参数、配置注释一律不动。
FISH_REL = {
    "ny":    "NY_FunFishing/NY_FunFishing.json",
    "fc":    "FC_Mods/FC_Fish_Equip_config.json",
    "terje": "TerjeSettings/Skills.cfg",
}
FISH_LEVELS = (
    ("hard",   "硬核", "接近原版：3 次命中 · 绿区 20% · 1.8 秒，鱼竿正常损耗"),
    ("medium", "中等", "适中：2 次命中 · 绿区 45% · 4 秒，鱼竿损耗减半"),
    ("easy",   "休闲", "极简：1 次命中 · 绿区 80% · 8 秒，鱼竿几乎不坏"),
)
FISH_LABEL = {k: l for k, l, _d in FISH_LEVELS}

# NY 趣味钓鱼小游戏（脚本 clamp：命中≥1，扫描≤10000ms，绿区≤80）
FISH_NY = {
    "hard":   {"PerfectStrikes":3,"SweepDurationMs":1800,"GreenZoneWidthPercent":20.0,
               "ZoneWidthOffsetPercent":5.0,"ImprovisedRodDifficultyPercent":15.0},
    "medium": {"PerfectStrikes":2,"SweepDurationMs":4000,"GreenZoneWidthPercent":45.0,
               "ZoneWidthOffsetPercent":3.0,"ImprovisedRodDifficultyPercent":8.0},
    "easy":   {"PerfectStrikes":1,"SweepDurationMs":8000,"GreenZoneWidthPercent":80.0,
               "ZoneWidthOffsetPercent":0.0,"ImprovisedRodDifficultyPercent":0.0},
}
# Terje 钓鱼技能：只列三档需要变化的键，其余（经验倍率等）保持原样
FISH_TERJE = {
    "hard":   {"FishingOverrideBaseCatchChance":0.25,"FishingOverrideRodDamage":5,
               "FishingOverrideHookDamage":5,"FishingOverrideKnifeDamage":50,
               "FishingOverrideFilletMinQuantity":0.2,"FishingOverrideSkinningTime":30},
    "medium": {"FishingOverrideBaseCatchChance":0.5,"FishingOverrideRodDamage":3,
               "FishingOverrideHookDamage":3,"FishingOverrideKnifeDamage":30,
               "FishingOverrideFilletMinQuantity":0.35,"FishingOverrideSkinningTime":15},
    "easy":   {"FishingOverrideBaseCatchChance":0.9,"FishingOverrideRodDamage":1,
               "FishingOverrideHookDamage":1,"FishingOverrideKnifeDamage":10,
               "FishingOverrideFilletMinQuantity":0.5,"FishingOverrideSkinningTime":5},
}

# 参数中文名（对照表第一列显示中文，英文键名放 tooltip，与丧尸难度一致）
FISH_PARAM_LABEL = {
    "PerfectStrikes": "完美命中次数",
    "SweepDurationMs": "扫描时长(毫秒)",
    "GreenZoneWidthPercent": "绿区宽度(%)",
    "ZoneWidthOffsetPercent": "绿区浮动(%)",
    "ImprovisedRodDifficultyPercent": "简易鱼竿难度(%)",
    "FishingOverrideBaseCatchChance": "基础钓中率",
    "FishingOverrideRodDamage": "鱼竿损耗",
    "FishingOverrideHookDamage": "鱼钩损耗",
    "FishingOverrideKnifeDamage": "刀具损耗",
    "FishingOverrideFilletMinQuantity": "鱼片产量",
    "FishingOverrideSkinningTime": "剖鱼耗时(秒)",
    "damageRod": "鱼竿损耗(50种鱼)",
}
# 50 种鱼的原始鱼竿损耗（硬核基准；中等=减半最低2，休闲=全1）
FISH_FC_DAMAGE = {
    "Mackerel":5,"Carp":5,"Sardines":3,"Bitterlings":3,"WalleyePollock":7,
    "SteelheadTrout":7,"Shrimp":1,"FC_Fish_Anchous":3,"FC_Fish_Angel":5,
    "FC_Fish_Angelfish":7,"FC_Fish_Barracuda":10,"FC_Fish_Blow":7,
    "FC_Fish_Bluegill":5,"FC_Fish_Bocachico":5,"FC_Fish_Rouch":5,
    "FC_Fish_Butterfly":5,"FC_Fish_Carp":5,"FC_Fish_Catfish":7,"FC_Fish_Clown":5,
    "FC_Fish_Demon":50,"FC_Fish_Forel":7,"FC_Fish_Gold":1,"FC_Fish_Mojarra":5,
    "FC_Fish_Perch":5,"FC_Fish_PerchBass":7,"FC_Fish_PerchRed":5,
    "FC_Fish_Pearlscale":5,"FC_Fish_Pirahna":6,"FC_Fish_Pikeperch":7,
    "FC_Fish_Pike":15,"FC_Fish_Plecostomus":7,"FC_Fish_Scalar":3,
    "FC_Fish_Snapper":5,"FC_Fish_Sunfish":5,"FC_Fish_Sword":7,
    "FC_Fish_Other_Cucumber":1,"FC_Fish_Other_Krill":1,"FC_Fish_Stigray":7,
    "FC_Fish_Shark_Corrupted":50,"FC_Fish_Sturgeon":15,"FC_Fish_Shark_Hammer":50,
    "FC_Fish_Shark_Saw":50,"FC_Fish_Shark_Whale":50,"FC_Fish_Shark_White":50,
    "FC_Fish_Other_Seastar":1,"FC_Fish_Other_Shell1":1,"FC_Fish_Other_Shell2":1,
    "FC_Fish_Other_Shell3":1,"FC_Fish_Other_Skeleton":1,"Pot":1,
}


def fish_base(prof_name):
    """钓鱼配置的档案根目录（跟随 -profiles）。"""
    return SERVER_EXE.parent / (prof_name or DEFAULT_PROFILE)


def fish_files(prof_name):
    b = fish_base(prof_name)
    return {k: b / v for k, v in FISH_REL.items()}


def fish_missing(prof_name):
    return [k for k, p in fish_files(prof_name).items() if not p.is_file()]


def fish_probe(prof_name):
    """按 NY 文件当前值推断档位；返回 hard/medium/easy 或 'custom'，缺失返回 None。"""
    f = fish_files(prof_name)["ny"]
    if not f.is_file():
        return None
    try:
        ny = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None
    sig = (ny.get("PerfectStrikes"), ny.get("SweepDurationMs"), ny.get("GreenZoneWidthPercent"))
    for k, p in FISH_NY.items():
        if sig == (p["PerfectStrikes"], p["SweepDurationMs"], p["GreenZoneWidthPercent"]):
            return k
    return "custom"


def fish_init(prof_name, from_profile=None):
    """从模板档案复制三个钓鱼配置到目标档案（含父目录），返回复制的键列表。"""
    src_prof = from_profile or DEFAULT_PROFILE
    done = []
    for k, rel in FISH_REL.items():
        src = SERVER_EXE.parent / src_prof / rel
        dst = SERVER_EXE.parent / prof_name / rel
        if not src.is_file():
            raise RuntimeError("模板缺少文件：%s" % src)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(src), str(dst))
        done.append(k)
    return done


def _fish_fc_damage(level, orig):
    if level == "easy":
        return 1
    if level == "hard":
        return orig
    return max(2, min(8, round(orig / 2)))   # 中等：原值减半，最低 2 最高 8


def fish_apply(prof_name, level, do_backup=True):
    """把档位写入目标档案三个文件；返回 (备份路径列表, 影响项数)。"""
    if level not in FISH_NY:
        raise RuntimeError("未知档位：%s" % level)
    miss = fish_missing(prof_name)
    if miss:
        raise RuntimeError("目标档案缺少文件：%s（请先从模板初始化）" % ", ".join(miss))
    files = fish_files(prof_name)
    backed = []

    # 1) NY_FunFishing.json
    if do_backup and files["ny"].is_file():
        backed.append(safe_backup(files["ny"]))
    ny = json.loads(files["ny"].read_text(encoding="utf-8"))
    for k, v in FISH_NY[level].items():
        ny[k] = v
    files["ny"].write_text(json.dumps(ny, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")

    # 2) FC_Fish_Equip_config.json —— 只改 damageRod
    if do_backup and files["fc"].is_file():
        backed.append(safe_backup(files["fc"]))
    fc = json.loads(files["fc"].read_text(encoding="utf-8"))
    for item in fc.get("items", []):
        name = item.get("name")
        orig = FISH_FC_DAMAGE.get(name)
        if orig is None:
            item["damageRod"] = 1 if level == "easy" else (2 if level == "medium"
                                                          else item.get("damageRod", 1))
        else:
            item["damageRod"] = _fish_fc_damage(level, orig)
    files["fc"].write_text(json.dumps(fc, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")

    # 3) TerjeSettings/Skills.cfg —— 逐行替换数值，保留注释
    if do_backup and files["terje"].is_file():
        backed.append(safe_backup(files["terje"]))
    txt = files["terje"].read_text(encoding="utf-8")
    fields = FISH_TERJE[level]
    for key, val in fields.items():
        pat = re.compile(r"(Skills\." + re.escape(key) + r"\s*=\s*)([^;]+)(;)")
        def repl(m):
            vstr = format(val, "g")
            if isinstance(val, float) and "." not in vstr:
                vstr += ".0"
            return m.group(1) + vstr + m.group(3)
        txt, n = pat.subn(repl, txt)
        if n == 0:
            raise RuntimeError("Terje 配置中未找到字段：%s" % key)
    files["terje"].write_text(txt, encoding="utf-8")

    impacted = len(FISH_NY[level]) + len(fc.get("items", [])) + len(fields)
    return backed, impacted


def fish_restore(prof_name):
    """把三个文件从各自最新的 .bak 还原，返回还原的键列表。"""
    done = []
    for k, p in fish_files(prof_name).items():
        baks = sorted(p.parent.glob(p.name + ".bak_*"), key=lambda x: x.stat().st_mtime)
        if baks:
            shutil.copy2(str(baks[-1]), str(p))
            done.append(k)
    return done


# ---------- Terje 设置三档（Core / Skills / Medicine） ----------
# 配置文件在 <DayZServer>/<profiles>/TerjeSettings/ 下：
#   Core.cfg / Skills.cfg / Medicine.cfg
# 每行形如：Skills.ExperienceGainModifier = 1;   // [type: float; default: 1] 说明…
# 三档：休闲 / 标准 / 硬核；「标准」= 全部关键项恢复行尾 [default] 默认值；
# 只覆盖关键项，未列出的设置项任何档位都不改动；
# 写盘只替换值这一段，缩进/等号空格/行尾注释/换行风格/BOM 全部原样保留。
TERJE_DIR = "TerjeSettings"
TERJE_FILES = ("Core.cfg", "Skills.cfg", "Medicine.cfg")
TERJE_LINE_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?P<key>[A-Za-z][A-Za-z0-9_]*\.[A-Za-z0-9_]+)"
    r"(?P<eq>[ \t]*=[ \t]*)(?P<val>[^;]*?)(?P<end>[ \t]*;)(?P<tail>.*)$")
TERJE_META_RE = re.compile(r"\[type:\s*([A-Za-z]+)\s*;\s*default:\s*([^\]]+?)\s*\]")

TERJE_G_CORE = "核心 · Core"
TERJE_G_SKILL = "技能 · 经验与规则"
TERJE_G_SKILL2 = "技能 · 各系参数"
TERJE_G_MED1 = "医疗 · 外伤与手术"
TERJE_G_MED2 = "医疗 · 感染与脓毒症"
TERJE_G_MED3 = "医疗 · 丧尸 / 状态与昏迷"
TERJE_GROUPS = (TERJE_G_CORE, TERJE_G_SKILL, TERJE_G_SKILL2,
                TERJE_G_MED1, TERJE_G_MED2, TERJE_G_MED3)


@dataclass(frozen=True)
class TerjeItem:
    """一个关键设置项（页面展示 + 三档覆盖的最小单元）。"""
    key: str
    file: str
    group: str
    label: str
    desc: str = ""
    lo: float = 0.0
    hi: float = 1.0
    step: float = 0.05
    decimals: int = 2
    is_bool: bool = False


def _tc(key, label, desc="", lo=0.0, hi=1.0, step=0.05, dec=2, b=False):
    return TerjeItem(key, "Core.cfg", TERJE_G_CORE, label, desc, lo, hi, step, dec, b)


def _ts(key, label, desc="", lo=0.1, hi=10.0, step=0.1, dec=2, b=False):
    return TerjeItem(key, "Skills.cfg", TERJE_G_SKILL, label, desc, lo, hi, step, dec, b)


def _ts2(key, label, desc="", lo=0.1, hi=5.0, step=0.1, dec=2, b=False):
    return TerjeItem(key, "Skills.cfg", TERJE_G_SKILL2, label, desc, lo, hi, step, int(dec), b)


def _tm(key, label, group, desc="", lo=0.0, hi=1.0, step=0.01, dec=3, b=False):
    return TerjeItem(key, "Medicine.cfg", group, label, desc, lo, hi, step, dec, b)


TERJE_ITEMS = (
    # ---- 核心 -----------------------------------------------------------
    _tc("Core.WaterDrainFromVomit", "呕吐掉水", "呕吐一次损失的水分", 0, 200, 5, 0),
    _tc("Core.EnergyDrainFromVomit", "呕吐掉能量", "呕吐一次损失的能量", 0, 200, 5, 0),
    _tc("Core.DetailedHealingHudBadges", "区分药物 HUD 图标", "开启后每种药物显示独立图标（休闲向）", b=True),
    _tc("Core.DetailedDiseaseHudBadges", "区分疾病 HUD 图标", "开启后每种疾病显示独立图标", b=True),
    _tc("Core.PersistBloodType", "血型持久化", "开启后玩家每次复活都是同一血型", b=True),
    _tc("Core.FixKillOnDisconnect", "断线击杀昏迷者", "昏迷/被束缚时拔线直接判定死亡，防止逃惩罚", b=True),
    # ---- 技能 · 经验与规则 ------------------------------------------------
    _ts("Skills.AllowSkillsReset", "允许洗点", "玩家可在界面里重置技能点", b=True),
    _ts("Skills.ResetAllOnDeath", "死亡清空技能", "死亡后技能与 perk 全部归零", b=True),
    _ts("Skills.ExperienceGainModifier", "经验获取倍率", "全局技能经验倍率，2.5 = 2.5 倍"),
    _ts("Skills.ExperienceLoseModifier", "死亡掉经验倍率", "死亡时扣除的经验倍率，0 = 不掉"),
    _ts("Skills.ExperienceLoseOnResetPerks", "洗点经验返还比例", "洗点时返还多少已投入经验（0~1）", 0, 1, 0.05, 2),
    _ts("Skills.AllowCraftingWithoutPerks", "无技能可制作", "开启后没学对应 perk 也能做，只是品质差", b=True),
    _ts("Skills.SingleSkillbookReading", "技能书只读一次", "同一本书只能给同一技能加一次经验", b=True),
    _ts("Skills.DeleteSkillbookAfterReading", "读完销毁技能书", "读完书后物品消失", b=True),
    _ts("Skills.SkillbookExpModifier", "技能书经验倍率", "读书获得的经验倍率", 0.1, 10, 0.1, 2),
    _ts("Skills.CraftingExpGain", "制作经验", "每次制作技能物品获得的经验", 0, 100, 1, 0),
    # ---- 技能 · 各系参数 ------------------------------------------------
    _ts2("Skills.AthleticCooldownModifier", "体力恢复冷却倍率", "越小体力回得越快（1.0 = 原版）", 1, 20, 0.5, 1),
    _ts2("Skills.StealthZombiesVisibilityModifier", "丧尸发现倍率", "越小越难被丧尸盯上", 0.2, 5, 0.1, 2),
    _ts2("Skills.StealthWolvesVisibilityModifier", "狼发现倍率", "越小越难被狼盯上", 0.2, 5, 0.1, 2),
    _ts2("Skills.StealthBearsVisibilityModifier", "熊发现倍率", "越小越难被熊盯上", 0.2, 5, 0.1, 2),
    _ts2("Skills.StealthPlayerNoiseModifier", "玩家噪音倍率", "越大越容易被丧尸/动物听到", 0.2, 5, 0.1, 2),
    _ts2("Skills.SurvTemperatureModifier", "体温倍率", "越小越耐寒（降低环境温度影响）", 0, 2, 0.05, 2),
    _ts2("Skills.FishingFishSizeModifier", "鱼获尺寸倍率", "影响可钓到的鱼的体型档位", 0, 2, 0.05, 2),
    # ---- 医疗 · 外伤与手术 ------------------------------------------------
    _tm("Medicine.VisceraEnabled", "启内脏损伤机制", TERJE_G_MED1, "关闭则没有内脏（器官）伤", b=True),
    _tm("Medicine.VisceraHealthLose", "内脏每秒掉血", TERJE_G_MED1, "内脏受损时每秒损失的生命", 0, 1, 0.01, 3),
    _tm("Medicine.VisceraBloodLose", "内脏每秒失血", TERJE_G_MED1, "内脏受损时每秒流失的血液", 0, 30, 0.5, 2),
    _tm("Medicine.StubsEnabled", "启大出血机制", TERJE_G_MED1, "关闭则没有大出血（stub wound）", b=True),
    _tm("Medicine.StubsBloodLose", "大出血每秒失血", TERJE_G_MED1, "大出血时每秒流失的血液", 0, 40, 1, 1),
    _tm("Medicine.FirearmDammageVisceraChance", "枪伤致内脏概率", TERJE_G_MED1, "躯干中弹时触发内脏伤的概率", 0, 1, 0.01, 3),
    _tm("Medicine.FirearmDammageSepsisChance", "枪伤致脓毒症概率", TERJE_G_MED1, "枪伤后引发脓毒症的概率", 0, 1, 0.01, 3),
    _tm("Medicine.FirearmBulletThroughChance", "子弹贯穿概率", TERJE_G_MED1, "中弹后出现贯通伤的概率", 0, 1, 0.01, 3),
    _tm("Medicine.FirearmArmorModifier", "护甲穿透倍率", TERJE_G_MED1, "弹道计算里的护甲穿透系数", 0, 3, 0.1, 2),
    _tm("Medicine.ExplosionDammageContusionChance", "爆炸致脑震荡概率", TERJE_G_MED1, "受爆炸伤害时触发脑震荡的概率", 0, 1, 0.05, 2),
    # ---- 医疗 · 感染与脓毒症 ----------------------------------------------
    _tm("Medicine.DirtyBandageInfectionChance", "脏绷带感染率", TERJE_G_MED2, "用脏绷带包扎伤口的感染概率", 0, 1, 0.001, 4),
    _tm("Medicine.DirtySutureInfectionChance", "脏缝合感染率", TERJE_G_MED2, "用脏缝合针处理伤口的感染概率", 0, 1, 0.001, 4),
    _tm("Medicine.DirtySutureBandagedInfectionChance", "脏缝合+绷带感染率", TERJE_G_MED2, "缝合后再用脏绷带包扎的感染概率", 0, 1, 0.001, 4),
    _tm("Medicine.BandagingSepsisChanceDH", "脏手包扎 → 脓毒症", TERJE_G_MED2, "未消毒的手包扎时的脓毒症概率", 0, 1, 0.01, 3),
    _tm("Medicine.BandagingSepsisChanceDG", "脏手套包扎 → 脓毒症", TERJE_G_MED2, "未消毒的医用手套包扎时的脓毒症概率", 0, 1, 0.01, 3),
    _tm("Medicine.SurgerySepsisChanceDH", "脏手手术 → 脓毒症", TERJE_G_MED2, "未消毒的手做手术时的脓毒症概率", 0, 1, 0.01, 3),
    _tm("Medicine.SurgerySepsisChanceDG", "脏手套手术 → 脓毒症", TERJE_G_MED2, "未消毒的医用手套手术时的脓毒症概率", 0, 1, 0.01, 3),
    _tm("Medicine.DirtySyringeSepsisChance", "脏针筒 → 脓毒症", TERJE_G_MED2, "用脏注射器注射的感染概率", 0, 1, 0.01, 3),
    _tm("Medicine.BearTrapSepsisChance", "捕兽夹 → 脓毒症", TERJE_G_MED2, "被捕兽夹夹伤后的脓毒症概率", 0, 1, 0.01, 3),
    _tm("Medicine.RabiesWolfInfectedChance", "狼携带狂犬比例", TERJE_G_MED2, "狼生成时带狂犬病的概率", 0, 1, 0.01, 3),
    _tm("Medicine.PoisonDirtyHandsConsumeChance", "脏手进食中毒率", TERJE_G_MED2, "脏手吃东西引发食物中毒的概率", 0, 1, 0.05, 2),
    # ---- 医疗 · 丧尸 / 状态与昏迷 ------------------------------------------
    _tm("Medicine.ZombieDammageBleedChance", "丧尸致出血概率", TERJE_G_MED3, "丧尸未格挡攻击造成出血的概率", 0, 1, 0.01, 3),
    _tm("Medicine.ZombieDammageContusionChance", "丧尸致脑震荡概率", TERJE_G_MED3, "丧尸爆头伤害造成脑震荡的概率", 0, 1, 0.01, 3),
    _tm("Medicine.ZombieDammageStubWoundChance", "丧尸致大出血概率", TERJE_G_MED3, "丧尸攻击造成大出血伤口的概率", 0, 1, 0.005, 3),
    _tm("Medicine.ZombieDammageHematomaChance", "丧尸致瘀伤概率", TERJE_G_MED3, "丧尸攻击造成瘀伤的概率", 0, 1, 0.05, 2),
    _tm("Medicine.ZombieDammageBleedVirusChance", "出血传丧尸病毒概率", TERJE_G_MED3, "因丧尸造成的出血而感染丧尸病毒的概率", 0, 1, 0.01, 3),
    _tm("Medicine.ZombieDammageStubWoundVirusChance", "大出血传丧尸病毒概率", TERJE_G_MED3, "因丧尸造成的大出血而感染丧尸病毒的概率", 0, 1, 0.01, 3),
    _tm("Medicine.WaterLowDamageModifier", "缺水伤害倍率", TERJE_G_MED3, "缺水掉血的强度倍率", 0, 1, 0.05, 2),
    _tm("Medicine.EnergyLowDamageModifier", "饥饿伤害倍率", TERJE_G_MED3, "饥饿掉血的强度倍率", 0, 1, 0.05, 2),
    _tm("Medicine.OverdoseUnconsciousChance", "药物过量昏迷率", TERJE_G_MED3, "过量服药 2 级时昏迷的概率", 0, 1, 0.005, 3),
    _tm("Medicine.PainLevel3UncouncionChance", "剧痛昏迷率", TERJE_G_MED3, "3 级疼痛每秒昏迷的概率", 0, 1, 0.005, 3),
    _tm("Medicine.KnockoutReviveByCPR", "CPR 可救昏迷", TERJE_G_MED3, "允许用 CPR 唤醒昏迷的玩家", b=True),
    _tm("Medicine.KnockoutReviveByAdrnl", "肾上腺素可救昏迷", TERJE_G_MED3, "允许用肾上腺素针唤醒昏迷的玩家", b=True),
    _tm("Medicine.KnockoutReviveByDefib", "除颤器可救昏迷", TERJE_G_MED3, "允许用除颤器唤醒昏迷的玩家", b=True),
    _tm("Medicine.KnockoutFinisherCount", "击倒终结次数", TERJE_G_MED3, "昏迷时被终结击杀所需的攻击次数", 1, 10, 1, 0),
)

# 三档：(id, 名称, 副标题, 说明)
TERJE_TIERS = (
    ("hardcore", "硬核", "生存压迫",
     "经验 ×0.5、死亡掉经验 ×2、洗点返还降到 0.2；感染/脓毒症/丧尸病毒概率上调，"
     "外伤持续掉血更快；肾上腺素救不了昏迷，击倒终结只需 2 下。"),
    ("standard", "标准", "模组默认",
     "全部关键项恢复成 Terje 模组默认参数（行尾注释里的 [default] 值），平衡体验。"),
    ("casual", "休闲", "轻松探索",
     "经验 ×3、死亡掉经验 ×0.25、无技能也可制作；感染/脓毒症/丧尸病毒概率大幅下调，"
     "外伤掉血变慢；击倒后更容易被拉起来。"),
)
TERJE_LABEL = {tid: label for tid, label, _sub, _desc in TERJE_TIERS}

# 休闲 / 硬核只写「与默认不同」的项；标准档不写任何覆盖（= 全部回默认）
TERJE_CASUAL = {
    "Core.WaterDrainFromVomit": 30,
    "Core.EnergyDrainFromVomit": 20,
    "Core.DetailedHealingHudBadges": True,
    "Skills.ExperienceGainModifier": 3,
    "Skills.ExperienceLoseModifier": 0.25,
    "Skills.ExperienceLoseOnResetPerks": 0.8,
    "Skills.AllowCraftingWithoutPerks": True,
    "Skills.SkillbookExpModifier": 2,
    "Skills.AthleticCooldownModifier": 6,
    "Skills.StealthZombiesVisibilityModifier": 1,
    "Skills.StealthWolvesVisibilityModifier": 0.7,
    "Skills.StealthBearsVisibilityModifier": 0.7,
    "Skills.StealthPlayerNoiseModifier": 1,
    "Medicine.VisceraHealthLose": 0.05,
    "Medicine.VisceraBloodLose": 2,
    "Medicine.StubsBloodLose": 6,
    "Medicine.FirearmDammageVisceraChance": 0.08,
    "Medicine.FirearmDammageSepsisChance": 0.01,
    "Medicine.DirtyBandageInfectionChance": 0.001,
    "Medicine.DirtySutureInfectionChance": 0.002,
    "Medicine.DirtySutureBandagedInfectionChance": 0.001,
    "Medicine.BandagingSepsisChanceDH": 0.08,
    "Medicine.BandagingSepsisChanceDG": 0.05,
    "Medicine.SurgerySepsisChanceDH": 0.3,
    "Medicine.SurgerySepsisChanceDG": 0.3,
    "Medicine.DirtySyringeSepsisChance": 0.05,
    "Medicine.BearTrapSepsisChance": 0.05,
    "Medicine.RabiesWolfInfectedChance": 0.08,
    "Medicine.ZombieDammageBleedChance": 0.02,
    "Medicine.ZombieDammageStubWoundChance": 0.002,
    "Medicine.ZombieDammageBleedVirusChance": 0.1,
    "Medicine.ZombieDammageStubWoundVirusChance": 0.3,
    "Medicine.WaterLowDamageModifier": 0.1,
    "Medicine.EnergyLowDamageModifier": 0.1,
    "Medicine.OverdoseUnconsciousChance": 0.005,
    "Medicine.PainLevel3UncouncionChance": 0.002,
    "Medicine.KnockoutFinisherCount": 5,
}
TERJE_HARDCORE = {
    "Core.WaterDrainFromVomit": 90,
    "Core.EnergyDrainFromVomit": 70,
    "Core.PersistBloodType": True,
    "Core.DetailedHealingHudBadges": False,
    "Skills.ExperienceGainModifier": 0.5,
    "Skills.ExperienceLoseModifier": 2,
    "Skills.ExperienceLoseOnResetPerks": 0.2,
    "Skills.AllowCraftingWithoutPerks": False,
    "Skills.SkillbookExpModifier": 0.5,
    "Skills.AthleticCooldownModifier": 14,
    "Skills.StealthZombiesVisibilityModifier": 2,
    "Skills.StealthWolvesVisibilityModifier": 1.3,
    "Skills.StealthBearsVisibilityModifier": 1.3,
    "Skills.StealthPlayerNoiseModifier": 2,
    "Medicine.VisceraHealthLose": 0.2,
    "Medicine.VisceraBloodLose": 8,
    "Medicine.StubsBloodLose": 18,
    "Medicine.FirearmDammageVisceraChance": 0.35,
    "Medicine.FirearmDammageSepsisChance": 0.1,
    "Medicine.DirtyBandageInfectionChance": 0.012,
    "Medicine.DirtySutureInfectionChance": 0.02,
    "Medicine.DirtySutureBandagedInfectionChance": 0.012,
    "Medicine.BandagingSepsisChanceDH": 0.4,
    "Medicine.BandagingSepsisChanceDG": 0.25,
    "Medicine.SurgerySepsisChanceDH": 0.9,
    "Medicine.SurgerySepsisChanceDG": 0.9,
    "Medicine.DirtySyringeSepsisChance": 0.35,
    "Medicine.BearTrapSepsisChance": 0.35,
    "Medicine.RabiesWolfInfectedChance": 0.45,
    "Medicine.ZombieDammageBleedChance": 0.08,
    "Medicine.ZombieDammageStubWoundChance": 0.02,
    "Medicine.ZombieDammageBleedVirusChance": 0.4,
    "Medicine.ZombieDammageStubWoundVirusChance": 0.95,
    "Medicine.WaterLowDamageModifier": 0.35,
    "Medicine.EnergyLowDamageModifier": 0.35,
    "Medicine.OverdoseUnconsciousChance": 0.06,
    "Medicine.PainLevel3UncouncionChance": 0.025,
    "Medicine.KnockoutReviveByAdrnl": False,
    "Medicine.KnockoutFinisherCount": 2,
}
TERJE_OVERRIDES = {"casual": TERJE_CASUAL, "standard": {}, "hardcore": TERJE_HARDCORE}
TERJE_BY_KEY = {it.key: it for it in TERJE_ITEMS}
for _tid, _ov in TERJE_OVERRIDES.items():
    for _k in _ov:
        if _k not in TERJE_BY_KEY:
            raise RuntimeError("Terje 档位 %s 覆盖了表外的键：%s" % (_tid, _k))


def terje_fmt_value(v, kind=""):
    """把值格式化成 cfg 里的写法（true / false / 数字）。"""
    if isinstance(v, bool) or kind == "bool":
        return "true" if v else "false"
    if isinstance(v, str):
        return v.strip()
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if abs(f - round(f)) < 1e-9:
        return str(int(round(f)))
    s = ("%.6f" % f).rstrip("0").rstrip(".")
    return s or "0"


def _terje_num(s):
    try:
        return float(str(s).strip())
    except (TypeError, ValueError):
        return None


def terje_same(a, b):
    """bool / 数字 / 字符串按语义比较（1 与 1.0 算相同）。"""
    sa, sb = str(a).strip().lower(), str(b).strip().lower()
    if sa == sb:
        return True
    na, nb = _terje_num(sa), _terje_num(sb)
    if na is not None and nb is not None:
        return abs(na - nb) < 1e-9
    return False


def terje_base(prof_name):
    """TerjeSettings 目录（跟随 -profiles）。"""
    return SERVER_EXE.parent / (prof_name or DEFAULT_PROFILE) / TERJE_DIR


def terje_missing(prof_name):
    d = terje_base(prof_name)
    return [f for f in TERJE_FILES if not (d / f).is_file()]


def terje_read_file(path, fname):
    """解析一份 .cfg，返回 {key: {file, value, kind, default, lineno}}。"""
    out = {}
    if not path.is_file():
        return out
    text = path.read_text(encoding="utf-8", errors="replace")
    for i, line in enumerate(text.splitlines()):
        m = TERJE_LINE_RE.match(line.rstrip("\r\n"))
        if not m:
            continue
        key = m.group("key")
        val = m.group("val").strip()
        mm = TERJE_META_RE.search(m.group("tail"))
        kind = mm.group(1).strip().lower() if mm else ""
        dflt = mm.group(2).strip() if mm else val
        out[key] = {"file": fname, "value": val, "kind": kind, "default": dflt, "lineno": i}
    return out


def terje_read_all(settings_dir):
    """读三份 cfg，合并成 {key: entry}。"""
    d = Path(settings_dir)
    all_e = {}
    for f in TERJE_FILES:
        all_e.update(terje_read_file(d / f, f))
    return all_e


def terje_target(tier, key, dflt, kind=""):
    """某一档下某键的目标值（未覆盖 = 默认）。"""
    ov = TERJE_OVERRIDES.get(tier, {})
    if key in ov:
        v = ov[key]
        return terje_fmt_value(v, kind or ("bool" if isinstance(v, bool) else ""))
    return dflt


def terje_value_map(tier, entries):
    out = {}
    for it in TERJE_ITEMS:
        e = entries.get(it.key)
        if e is None:
            continue
        out[it.key] = terje_target(tier, it.key, e["default"], e["kind"])
    return out


def terje_detect(entries):
    """当前文件对应哪一档：三档全匹配返回档位 id，都不匹配返回 custom；一个都没读到返回空串。"""
    have = [it for it in TERJE_ITEMS if it.key in entries]
    if not have:
        return ""
    for tid, _label, _sub, _desc in TERJE_TIERS:
        ok = True
        for it in have:
            e = entries[it.key]
            if not terje_same(e["value"], terje_target(tid, it.key, e["default"], e["kind"])):
                ok = False
                break
        if ok:
            return tid
    return "custom"


def terje_apply(settings_dir, values):
    """把 values（键 → 目标值字符串）写进三份 cfg。

    只改值有变化的那一行，保留缩进/等号空格/分号/行尾注释/换行风格/BOM；
    写前对要改的文件留 .bak 备份（只保留最新一份）；没变化的文件不写也不备份。
    返回 (changes, missing, backups, written)。
    """
    d = Path(settings_dir)
    if not d.is_dir():
        raise RuntimeError("目录不存在：%s" % d)
    changes, missing, backups, written = [], [], [], []
    for fname in TERJE_FILES:
        path = d / fname
        if not path.is_file():
            continue
        raw = path.read_bytes()
        bom = raw[:3] == b"\xef\xbb\xbf"
        body = raw[3:] if bom else raw
        text = body.decode("utf-8", errors="replace")
        lines = text.splitlines(keepends=True)
        touched = False
        for i, line in enumerate(lines):
            bare = line.rstrip("\r\n")
            ending = line[len(bare):]
            m = TERJE_LINE_RE.match(bare)
            if not m:
                continue
            key = m.group("key")
            if key not in values:
                continue
            old = m.group("val").strip()
            new = str(values[key]).strip()
            if terje_same(old, new):
                continue
            lines[i] = (m.group("indent") + key + m.group("eq") + new
                        + m.group("end") + m.group("tail") + ending)
            changes.append((key, old, new, fname))
            touched = True
        if touched:
            bk = safe_backup(path)
            if bk is not None:
                backups.append(bk)
            out = (b"\xef\xbb\xbf" if bom else b"") + "".join(lines).encode("utf-8")
            path.write_bytes(out)
            written.append(path)
    all_keys = set()
    for fname in TERJE_FILES:
        all_keys.update(terje_read_file(d / fname, fname).keys())
    for k in values:
        if k not in all_keys and k not in missing:
            missing.append(k)
    return changes, missing, backups, written


def terje_restore(prof_name):
    """把三份配置从各自最新的 .bak 备份还原，返回还原的文件名列表。"""
    done = []
    d = terje_base(prof_name)
    for f in TERJE_FILES:
        p = d / f
        baks = [b for b in d.glob(f + ".bak_*") if b.is_file()]
        baks.sort(key=lambda x: x.stat().st_mtime)
        if baks:
            shutil.copy2(str(baks[-1]), str(p))
            done.append(f)
    return done


def inedia_read(path):
    """读 Inedia 配置；失败返回 (None, 错误信息)。"""
    try:
        raw = path.read_bytes()
    except Exception as e:
        return None, "读取失败：%s" % e
    try:
        return json.loads(raw.decode("utf-8")), None
    except Exception as e:
        return None, "JSON 解析失败：%s" % e


def inedia_serialize(cfg):
    """按模组原始风格序列化：indent=4 + 不转义中文 + 末尾换行。

    实测该组合对原文件往返逐字节一致，写回不会产生无意义 diff。
    """
    return (json.dumps(cfg, indent=4, ensure_ascii=False) + "\n").encode("utf-8")


def inedia_pain_state(cfg):
    """读玩家疼痛总闸；返回 1/0，缺段或缺键时返回 None（不擅自补键）。"""
    if not isinstance(cfg, dict):
        return None
    sec = cfg.get(INEDIA_PAIN_SECTION)
    if not isinstance(sec, dict) or INEDIA_PAIN_KEY not in sec:
        return None
    v = sec[INEDIA_PAIN_KEY]
    return 1 if v else 0


def inedia_with_pain(cfg, enabled):
    """在配置副本上设置玩家疼痛总闸，保持 int 0/1 与原始类型一致。"""
    out = copy.deepcopy(cfg)
    sec = out.setdefault(INEDIA_PAIN_SECTION, {})
    if not isinstance(sec, dict):
        sec = {}
        out[INEDIA_PAIN_SECTION] = sec
    sec[INEDIA_PAIN_KEY] = 1 if enabled else 0
    return out


def inedia_apply(cfg, level):
    """在配置副本上套用某一档；level ∈ hard / medium / easy。"""
    out = copy.deepcopy(cfg)
    z = out.get("Zombies")
    if not isinstance(z, dict):
        return out
    for row in INEDIA_TUNING:
        key = row[0]
        slot = z.get(key)
        if not (isinstance(slot, dict) and "all" in slot):
            continue
        if level == "easy":
            val = row[2]
        elif level == "hard":
            val = row[3]
        else:  # medium
            val = INEDIA_MEDIUM.get(key, row[2])
        if key in INEDIA_MULTI_SLOT_KEYS:
            # 开关类：所有细分槽（all / SurvivorBase / 各 zombie 类型）统一设成本档值
            for k2 in list(slot.keys()):
                slot[k2] = val
            slot["all"] = val
        else:
            slot["all"] = val
    return out


def inedia_build_presets(base_cfg):
    """由基准配置派生三档完整配置。"""
    return {name: inedia_apply(base_cfg, name) for name, _l, _d in INEDIA_LEVELS}


def inedia_snapshot(level, base_cfg):
    """把某档写入预设目录，返回预设文件路径。

    三档都套用各自固定的 28 项参数（easy/medium/hard），base 只作为
    结构骨架与其余键的来源，28 项之外的部分随 base 保留。
    """
    INEDIA_PRESET_DIR.mkdir(parents=True, exist_ok=True)
    dst = INEDIA_PRESET_DIR / ("%s.json" % level)
    dst.write_bytes(inedia_serialize(inedia_apply(base_cfg, level)))
    return dst


def inedia_probe(path):
    """把当前配置与三档预设逐字节比对，返回 easy / normal / hard / None(自定义)。"""
    try:
        raw = path.read_bytes()
    except Exception:
        return None
    for name, _l, _d in INEDIA_LEVELS:
        f = INEDIA_PRESET_DIR / ("%s.json" % name)
        try:
            if f.is_file() and f.read_bytes() == raw:
                return name
        except Exception:
            continue
    return None


def tuning_signature():
    """28 项参数表的指纹；参数改动后用它判断预设是否需要重建。"""
    s = "|".join("%s:%s:%s:%s" % (r[0], r[2], INEDIA_MEDIUM.get(r[0], r[2]), r[3])
                 for r in INEDIA_TUNING)
    return hashlib.md5(s.encode("utf-8")).hexdigest()


BAK_TS_RE = re.compile(r"^\d{8}_\d{6}(?:_\d+)?$")


def _prune_entries(cand, keep, include_dirs=False):
    """按修改时间倒序，保留最新 keep 个，其余删除。返回被删列表（失败静默跳过）。"""
    if keep < 0:
        return []
    cand = [p for p in cand if include_dirs or not p.is_dir()]
    cand.sort(key=lambda p: (p.stat().st_mtime if p.exists() else 0, p.name), reverse=True)
    removed = []
    for p in cand[keep:]:
        try:
            if p.is_dir():
                shutil.rmtree(str(p))
            else:
                p.unlink()
            removed.append(p)
        except OSError:
            pass
    return removed


def prune_backups(target, keep=1, include_dirs=False):
    """同名备份只留最新 keep 份（默认 1 份 = 上一版），更早的自动清理。

    命名约定：<原名>.bak、<原名>.bak_<YYYYmmdd_HHMMSS>[_n]。
    目录备份（如 storage_1.bak_20261211_0130）只有显式传 include_dirs=True 才会被删，
    且后缀必须是严格时间戳 —— 用户自己起名的目录一律不动。
    """
    target = Path(target)
    parent = target.parent
    head = target.name + ".bak"
    if not parent.is_dir():
        return []
    cand = []
    try:
        for e in parent.iterdir():
            n = e.name
            if n == head:
                cand.append(e)
            elif n.startswith(head + "_"):
                if e.is_dir() and not BAK_TS_RE.match(n[len(head) + 1:]):
                    continue
                cand.append(e)
    except OSError:
        return []
    return _prune_entries(cand, keep, include_dirs)


def prune_matching(folder, regex, keep=1, include_dirs=False):
    """按正则挑同一目录下的历史备份文件，只留最新 keep 份。"""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    pat = re.compile(regex)
    try:
        cand = [e for e in folder.iterdir() if pat.match(e.name)]
    except OSError:
        return []
    return _prune_entries(cand, keep, include_dirs)


def safe_backup(path):
    """留一份带时间戳的备份；同一秒内重名自动加序号，绝不覆盖已有备份。

    ★ 备份只保留前一版：写完新的就把更早的 .bak_* 全部清掉（用户要求），
      避免同一份配置在目录里堆出几十个历史副本。
    """
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak = Path(str(path) + ".bak_" + stamp)
    n = 1
    while bak.exists():
        bak = Path(str(path) + ".bak_%s_%d" % (stamp, n))
        n += 1
    shutil.copy2(str(path), str(bak))
    prune_backups(path, keep=1)
    return bak


def human_size(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return "%d %s" % (int(n), unit) if unit == "B" else "%.1f %s" % (n, unit)
        n /= 1024.0
    return "%.1f GB" % n


def _within(base, p):
    """边界锁定：p 必须位于 base 目录内（解析符号链接后判定）。"""
    try:
        return p.resolve().is_relative_to(base.resolve())
    except Exception:
        return False


def collect_cleanup(kind, report):
    """按白名单收集待清理文件，返回去重后的 Path 列表（零删除）。"""
    spec = CLEANUP_KINDS[kind]
    base = ROOT / spec["root"]
    if not base.is_dir():
        report("warn", "目录不存在：%s" % base)
        return []
    pats = [g.lower() for g in spec["globs"]]
    skip = spec.get("skip", frozenset())
    found = []
    # 1) 扩展名白名单：递归匹配，跳过核心目录
    for cur, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d.lower() not in skip]
        for name in files:
            if any(fnmatch.fnmatch(name.lower(), p) for p in pats):
                f = Path(cur) / name
                if _within(base, f) and f.is_file():
                    found.append(f)
    # 2) 缓存目录：递归清文件（保留目录本身）
    for dn in spec.get("dirs", ()):
        d = base / dn
        if d.is_dir():
            for cur, _dirs, files in os.walk(d):
                for name in files:
                    f = Path(cur) / name
                    if _within(base, f) and f.is_file():
                        found.append(f)
    # 去重 + 核心文件保护
    seen, uniq = set(), []
    for f in found:
        key = str(f.resolve()).lower()
        if key in seen or f.name.lower() in CLEANUP_PROTECT:
            continue
        seen.add(key)
        uniq.append(f)
    report("dim", "扫描 %s：匹配 %d 个文件" % (base, len(uniq)))
    return uniq


def cleanup_scan(files, report):
    """预演：只统计与列清单，零删除。返回 (数量, 合计字节)。"""
    total = 0
    for f in files:
        try:
            total += f.stat().st_size
        except OSError:
            pass
    report("dim", "预演：匹配 %d 个文件，合计 %s；未删除任何文件" % (len(files), human_size(total)))
    for f in files[:40]:
        report("dim", "· %s" % f)
    if len(files) > 40:
        report("dim", "… 其余 %d 个未逐条列出" % (len(files) - 40))
    return len(files), total


def cleanup_delete(files, report):
    """逐个移入回收站（可还原），返回 (成功数, 释放字节)。"""
    deleted = 0
    freed = 0
    for f in files:
        try:
            size = f.stat().st_size
        except OSError:
            size = 0
        ok, err = move_to_recycle_bin(f)
        if ok:
            deleted += 1
            freed += size
            report("ok", "已移入回收站 %s（%s）" % (f.name, human_size(size)))
        else:
            report("warn", "跳过 %s：%s" % (f.name, err))
    return deleted, freed


# ---------- 回收站（SHFileOperationW + FOF_ALLOWUNDO，实测可还原） ----------
class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


# ---------- 目录联接（Junction）：模组双端共享一份实体 ----------
FILE_ATTRIBUTE_REPARSE_POINT = 0x400


def is_junction(path):
    """是否为目录联接 / 符号链接（重解析点）。"""
    try:
        st = os.lstat(str(path))
    except OSError:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)


def junction_target(path):
    r"""读出链接指向的目标路径（失败返回空串）。

    注意：Windows 下 os.readlink 对目录联接返回带 \\?\ 前缀的形式，
    直接拿去做 Path.resolve() 比较会与实际路径不相等，必须过 junction_target_real。
    """
    try:
        return os.readlink(str(path))
    except OSError:
        return ""


def junction_target_real(path):
    r"""链接目标的规范化路径（剥掉 \\?\ 前缀），可直接与真实目录比较。"""
    t = junction_target(path)
    if not t:
        return ""
    if t.startswith("\\\\?\\UNC\\"):
        t = "\\\\" + t[8:]
    elif t.startswith("\\\\?\\"):
        t = t[4:]
    return t


def make_junction(link, target):
    """建立目录联接，返回 (是否成功, 输出信息)。普通用户权限即可，无需管理员。"""
    p = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       capture_output=True, creationflags=0x08000000)
    out = (p.stdout + p.stderr).decode("gbk", "ignore").strip()
    return (p.returncode == 0 and is_junction(link)), out


def remove_junction(path):
    """拆除目录联接：只删链接本身，绝不进入目标目录。返回 (是否成功, 输出信息)。"""
    p = subprocess.run(["cmd", "/c", "rmdir", str(path)], capture_output=True,
                       creationflags=0x08000000)
    out = (p.stdout + p.stderr).decode("gbk", "ignore").strip()
    return p.returncode == 0, out


def count_files(path):
    """递归统计文件数（只走目录项，不读文件内容，大目录也很快）。"""
    n = 0
    for _, _, fns in os.walk(str(path)):
        n += len(fns)
    return n


def move_to_recycle_bin(path):
    """把文件/文件夹移入回收站（可还原）。返回 (是否成功, 错误信息)。"""
    p = Path(path)
    if not p.exists():
        return False, "路径不存在：%s" % p
    op = _SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = 3                      # FO_DELETE
    op.pFrom = str(p.resolve()) + "\0\0"
    op.pTo = None
    op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400  # ALLOWUNDO|NOCONFIRM|SILENT|NOERRORUI
    try:
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    except Exception as e:
        return False, str(e)
    if res != 0 or op.fAnyOperationsAborted:
        return False, "SHFileOperationW 返回 %s（aborted=%s）" % (res, op.fAnyOperationsAborted)
    if p.exists():
        return False, "调用成功但源路径仍存在，未移入回收站"
    return True, ""


def mod_token(path_str):
    """-mod= 单个条目：游戏根目录内用 @目录名，外部用绝对路径。"""
    p = Path(path_str)
    parent = p.parent.resolve()
    if parent == (ROOT / "DayZ").resolve() or parent == (ROOT / "DayZServer").resolve():
        return p.name
    return str(p.resolve())


def join_mods(paths):
    return ";".join(mod_token(x) for x in paths if x)


# ---------- 模组签名密钥（serverDZ.cfg 里 verifySignatures = 2 时必需） ----------
def mod_key_files(mod_dir):
    """返回模组目录下 keys/ 里的所有 .bikey（目录名大小写混用，Keys/keys 都认）。"""
    d = Path(mod_dir)
    if not d.is_dir():
        return []
    found = {}
    try:
        for sub in d.iterdir():
            if not sub.is_dir() or sub.name.lower() not in ("keys", "key"):
                continue
            for f in sub.iterdir():
                if f.is_file() and f.suffix.lower() == ".bikey":
                    found.setdefault(f.name.lower(), f)
    except OSError:
        return []
    return list(found.values())


def cfg_verify_signatures():
    """读 serverDZ.cfg 的 verifySignatures 值；文件不存在/没这一行返回 None。

    0 = 不校验签名（单机离线整合包的正解，模组不需要任何 .bikey）
    1 = 校验但只写日志（部分版本忽略）
    2 = 校验失败直接踢人（官方默认）
    """
    try:
        text = SERVER_CFG.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    m = re.search(r"^[ \t]*verifySignatures[ \t]*=[ \t]*(-?\d+)", text, re.M)
    return int(m.group(1)) if m else None


def mod_has_signature(mod_dir):
    """模组里是否有 .bisign（有签名就必须让服务端拿到对应 .bikey，否则客户端会被踢）。"""
    d = Path(mod_dir) / "addons"
    if not d.is_dir():
        return False
    try:
        return any(p.suffix.lower() == ".bisign" for p in d.iterdir())
    except OSError:
        return False


# ---------- C 盘 GSE 用户目录 ----------
def gse_user_base():
    """返回实际存在的 Goldberg 存档根目录；都不存在则返回默认路径。"""
    home = Path.home()
    for name in ("Goldberg SteamEmu Saves", "Goldberg SteamEmu Saves (Root)"):
        base = home / "AppData" / "Roaming" / name
        if base.is_dir():
            return base
    return home / "AppData" / "Roaming" / "Goldberg SteamEmu Saves"


def scan_steam_id():
    """只扫 C 盘 Goldberg 生成器生成的 ID（启动游戏后才产生）。
    返回 (id, 来源路径)；未生成返回 (None, None)。不读整合包内的占位配置。
    """
    id17 = re.compile(r"\b(\d{17})\b")
    sdir = gse_user_base() / "settings"
    if not sdir.is_dir():
        return None, None
    # 优先 user_steam_id.txt，其次 settings 下任意 txt
    cands = [sdir / "user_steam_id.txt"]
    cands += [p for p in sorted(sdir.glob("*.txt")) if p not in cands]
    for p in cands:
        try:
            txt = p.read_bytes()[:4096].decode("utf-8", "ignore")
            m = id17.search(txt)
            if m:
                return m.group(1), str(p)
        except Exception:
            continue
    return None, None


def read_gse_account():
    """读 C 盘 GSE 账号名；不存在返回空串。"""
    p = gse_user_base() / "settings" / "account_name.txt"
    try:
        if p.is_file():
            return p.read_bytes()[:1024].decode("utf-8", "ignore").strip()
    except Exception:
        pass
    return ""


def write_gse_account(name):
    """写 C 盘 GSE 账号名（改后需重启游戏生效）。"""
    p = gse_user_base() / "settings" / "account_name.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes((name.strip() + "\n").encode("utf-8"))
    return p


# ==================================================================
# serverDZ.cfg 结构化读写（移植自 DayZServerConsole/app/cfg_doc.py）
# ==================================================================
def _disp_width(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


_LINE_RE = re.compile(
    r"^(?P<indent>[ \t]*)"
    r"(?P<key>[A-Za-z_]\w*)[ \t]*=[ \t]*"
    r"(?P<raw>[^;]*?)[ \t]*;"
    r"(?P<gap>[ \t]*)"
    r"(?P<comment>//.*?)?"
    r"[ \t]*$"
)


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    group: str
    kind: str = "text"          # bool | int | float | text | choice
    unit: str = ""
    hint: str = ""
    options: tuple = ()         # choice: (写入值, 显示文本)
    minimum: float = 0
    maximum: float = 999999


G_BASE, G_CONN, G_AUDIO, G_TIME = "基础", "连接与校验", "语音与视角", "游戏时间"
G_PLAYER, G_SAVE, G_LOG = "玩家与重生", "存档与实例", "日志"
G_NET, G_RULE, G_MISSION = "网络与性能", "规则与调试", "任务与地图"
GROUP_ORDER = [G_BASE, G_CONN, G_AUDIO, G_TIME, G_PLAYER, G_SAVE, G_LOG, G_NET, G_RULE, G_MISSION]

# 地图 → profiles 代号默认映射（用字母代号区分不同地图的模组配置/坐标）
DEFAULT_PROFILE_MAP = {
    "dayzOffline.chernarusplus": "A_Profiles",
    "dayzOffline.enoch": "B_Profiles",
    "dayzOffline.nasdara": "C_Profiles",
    "dayzOffline.sakhal": "D_Profiles",
}


def suggest_profile(mission):
    """给地图推荐一个 profiles 代号：先查默认表，否则按地图名生成。"""
    if mission in DEFAULT_PROFILE_MAP:
        return DEFAULT_PROFILE_MAP[mission]
    # 兜底：从 mission 里取地形名做代号，如 empty.deerisle → DeerIsle_Profiles
    terrain = mission.split(".")[-1]
    return (terrain[:1].upper() + terrain[1:] + "_Profiles") if terrain else "X_Profiles"


def _b(k, l, g, h=""):
    return FieldSpec(k, l, g, "bool", "", h)


def _i(k, l, g, lo, hi, u="", h=""):
    return FieldSpec(k, l, g, "int", u, h, (), lo, hi)


def _f(k, l, g, lo, hi, u="", h=""):
    return FieldSpec(k, l, g, "float", u, h, (), lo, hi)


def _t(k, l, g, u="", h=""):
    return FieldSpec(k, l, g, "text", u, h)


def _c(k, l, g, opts, h=""):
    return FieldSpec(k, l, g, "choice", "", h, opts)


FIELDS = [
    _t("hostname", "服务器名称", G_BASE, "", "显示在服务器浏览器里的名字，支持中文"),
    _t("password", "连接密码", G_BASE, "", "留空表示任何人可直接进入"),
    _t("passwordAdmin", "管理员密码", G_BASE, "", "游戏内 #login 用的密码"),
    _t("description", "服务器描述", G_BASE, "", "显示在服务器浏览器里的简介"),
    _t("shardId", "私服 Shard ID", G_BASE, "", "6 位字母数字，私服标识"),
    _i("maxPlayers", "最大玩家数", G_BASE, 1, 200, "人"),
    _b("enableWhitelist", "白名单", G_BASE, "开启后只允许白名单内的玩家进入"),
    _b("enableCfgGameplayFile", "使用 cfgGameplay.json", G_BASE),
    _b("BattlEye", "BattlEye 反作弊", G_BASE),
    _c("verifySignatures", "签名校验", G_CONN, (("0", "0 · 关闭"), ("2", "2 · 开启（官方值）"))),
    _b("forceSameBuild", "强制版本一致", G_CONN, "只允许同 .exe 版本客户端连接"),
    _b("allowFilePatching", "允许 filePatching", G_CONN),
    _c("guaranteedUpdates", "通信协议版本", G_CONN, (("1", "1 · 默认"), ("2", "2 · 实验"))),
    _b("disableVoN", "禁用语音", G_AUDIO),
    _i("vonCodecQuality", "语音质量", G_AUDIO, 0, 30, "0-30"),
    _b("disable3rdPerson", "禁用第三人称", G_AUDIO),
    _c("thirdPersonView", "第三人称视角", G_AUDIO,
       (("0", "0 · 禁用"), ("1", "1 · 启用"), ("2", "2 · 仅载具"))),
    _b("disableCrosshair", "禁用准星", G_AUDIO),
    _b("disablePersonalLight", "禁用个人光源", G_AUDIO),
    _c("lightingConfig", "夜间亮度", G_AUDIO, (("0", "0 · 较亮"), ("1", "1 · 较暗"))),
    _t("serverTime", "初始时间", G_TIME, "", '"YYYY/MM/DD/HH/MM" 或 "SystemTime"'),
    _i("serverTimeAcceleration", "时间加速", G_TIME, 0, 24, "×"),
    _f("serverNightTimeAcceleration", "夜间加速", G_TIME, 0.1, 64, "×"),
    _b("serverTimePersistent", "时间持久化", G_TIME),
    _i("loginQueueConcurrentPlayers", "并发登录数", G_PLAYER, 1, 200, "人"),
    _i("loginQueueMaxPlayers", "登录队列上限", G_PLAYER, 1, 500, "人"),
    _i("simulatedPlayersBatch", "每帧模拟玩家数", G_PLAYER, 1, 200, "人"),
    _i("respawnTime", "重生等待", G_PLAYER, 0, 300, "秒"),
    _i("maxPing", "最大延迟", G_PLAYER, 50, 1000, "ms"),
    _b("disableRespawnDialog", "禁用重生对话框", G_PLAYER),
    _i("instanceId", "实例 ID", G_SAVE, 1, 999, "", "决定存档文件夹"),
    _i("lootHistory", "持久化历史份数", G_SAVE, 0, 100, "份"),
    _b("storeHouseStateDisabled", "禁用房屋持久化", G_SAVE),
    _b("storageAutoFix", "存档自动修复", G_SAVE),
    _i("ActionRateLimit", "动作频率限制", G_SAVE, 0, 60, "次/秒"),
    _c("timeStampFormat", "时间戳格式", G_LOG, (("Short", "Short · 简短"), ("Full", "Full · 完整"))),
    _t("logFile", "控制台日志文件", G_LOG),
    _i("logAverageFps", "记录平均 FPS", G_LOG, 0, 600, "秒"),
    _i("logMemory", "记录内存", G_LOG, 0, 600, "秒"),
    _i("logPlayers", "记录在线人数", G_LOG, 0, 600, "秒"),
    _b("adminLogPlayerHitsOnly", "只记录玩家命中", G_LOG),
    _b("adminLogPlacement", "记录放置操作", G_LOG),
    _b("adminLogBuildActions", "记录建造操作", G_LOG),
    _b("adminLogPlayerList", "定期记录玩家列表", G_LOG),
    _i("networkRangeClose", "近距离气泡", G_NET, 0, 500, "米"),
    _i("networkRangeNear", "近距气泡", G_NET, 0, 1000, "米"),
    _i("networkRangeFar", "远距气泡", G_NET, 0, 5000, "米"),
    _i("networkRangeDistantEffect", "特效气泡", G_NET, 0, 10000, "米"),
    _i("defaultVisibility", "地形渲染距离", G_NET, 0, 10000, "米"),
    _i("defaultObjectViewDistance", "物件渲染距离", G_NET, 0, 10000, "米"),
    _b("multithreadedReplication", "多线程复制", G_NET),
    _f("speedhackDetection", "加速检测灵敏度", G_NET, 1, 10, "1-10"),
    _b("disableBaseDamage", "禁用基地破坏", G_RULE),
    _b("disableContainerDamage", "禁用容器破坏", G_RULE),
    _b("enableDebugMonitor", "调试监视器", G_RULE),
    _t("template", "地图任务", G_MISSION, "", "class Missions 里的 template，换图会同步此字段"),
]
SPECS = {s.key: s for s in FIELDS}


@dataclass
class Entry:
    key: str
    raw: str
    line: int
    indent: str
    comment: str
    comment_disp: int


class CfgDocument:
    """可增量改写的 serverDZ.cfg：只重建改动的那一行。"""

    def __init__(self, text=""):
        self._nl = "\r\n" if "\r\n" in text else "\n"
        self._lines = text.split(self._nl) if text else []
        self.entries = {}
        self._values = {}
        for idx, line in enumerate(self._lines):
            m = _LINE_RE.match(line)
            if not m:
                continue
            key = m.group("key")
            if key in self.entries:
                continue
            comment = m.group("comment") or ""
            col = m.start("comment") if comment else -1
            self.entries[key] = Entry(
                key, m.group("raw"), idx, m.group("indent"),
                comment, _disp_width(line[:col]) if col >= 0 else -1,
            )
            self._values[key] = m.group("raw")

    def keys(self):
        return list(self.entries.keys())

    def value(self, key):
        raw = self._values.get(key)
        if raw is None:
            return None
        if len(raw) >= 2 and raw.startswith('"') and raw.endswith('"'):
            return raw[1:-1]
        low = raw.lower()
        if low == "true":
            return True
        if low == "false":
            return False
        try:
            return int(raw)
        except ValueError:
            pass
        try:
            return float(raw)
        except ValueError:
            return raw

    def set_value(self, key, value):
        e = self.entries.get(key)
        if e is None:
            return False
        raw = self._format(e, value)
        if raw == self._values[key]:
            return False
        self._values[key] = raw
        self._lines[e.line] = self._build_line(e, raw)
        return True

    def text(self):
        return self._nl.join(self._lines)

    def _format(self, e, value):
        if e.raw.startswith('"') and e.raw.endswith('"'):
            return '"%s"' % value
        if isinstance(value, bool):
            if e.raw.lower() in ("true", "false"):
                return "true" if value else "false"
            return "1" if value else "0"
        if isinstance(value, float):
            return "%g" % value
        return str(value)

    def _build_line(self, e, raw):
        body = "%s%s = %s;" % (e.indent, e.key, raw)
        if not e.comment:
            return body
        gap = e.comment_disp - _disp_width(body)
        return body + " " * (gap if gap > 0 else 1) + e.comment


def load_cfg_doc(path):
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gbk", "cp1252"):
        try:
            return CfgDocument(data.decode(enc)), enc
        except UnicodeDecodeError:
            continue
    return CfgDocument(data.decode("latin-1")), "latin-1"


def save_cfg_doc(doc, path, enc, backup=True):
    """按原编码/换行符写回；可选 .bak 备份。"""
    data = doc.text().replace("\r\n", "\n")
    if doc._nl == "\r\n":
        data = data.replace("\n", "\r\n")
    payload = data.encode(enc)
    p = Path(path)
    if backup and p.exists():
        shutil.copy2(p, p.with_name(p.name + ".bak"))
        prune_backups(p, keep=1)
    p.write_bytes(payload)


# ==================================================================
# globals.xml 中央经济全局参数（db/globals.xml，与地图绑定）
# ==================================================================
GLOBALS_VAR_RE = re.compile(
    r'^\s*<var\s+name="(?P<name>[^"]+)"\s+type="(?P<type>[01])"\s+value="(?P<value>[^"]*)"\s*/>\s*$')

G_GEN, G_CLN, G_LOOT, G_TIME, G_IDLE, G_FLAG, G_WTH = (
    "生成与数量", "清理与留存", "战利品", "时间与切换", "空闲模式", "旗帜与领地", "天气")
GLOBALS_GROUP_ORDER = [G_GEN, G_CLN, G_LOOT, G_TIME, G_IDLE, G_FLAG, G_WTH]


def _gb(k, l, g, h=""):
    return FieldSpec(k, l, g, "bool", "", h, (), 0, 1)


def _gi(k, l, g, lo, hi, u="", h=""):
    return FieldSpec(k, l, g, "int", u, h, (), lo, hi)


def _gf(k, l, g, lo, hi, u="", h=""):
    return FieldSpec(k, l, g, "float", u, h, (), lo, hi)


GLOBALS_FIELDS = [
    _gi("ZombieMaxCount", "丧尸最大数量", G_GEN, 0, 100000, "只",
        "CE 原生丧尸全图上限（Inedia 独立 AI 不受此控制）"),
    _gi("AnimalMaxCount", "动物最大数量", G_GEN, 0, 100000, "只"),
    _gi("InitialSpawn", "初始生成数量", G_GEN, 0, 100000, "个", "服务器启动时预生成的基础物资数量"),
    _gi("SpawnInitial", "初始刷新总数", G_GEN, 0, 1000000, "个", "启动时 CE 刷新的物品总数"),
    _gi("RespawnTypes", "可重生类型数", G_GEN, 0, 1000, "类"),
    _gi("RespawnLimit", "重生次数上限", G_GEN, 0, 100000, "次"),
    _gi("RespawnAttempt", "每次尝试次数", G_GEN, 0, 100, "次"),
    _gb("RestartSpawn", "重启后立即生成", G_GEN, "1=重启后立即重新生成战利品"),

    _gi("CleanupLifetimeDefault", "掉落物留存", G_CLN, 0, 86400, "秒", "地面没人捡的物品多久消失"),
    _gi("CleanupLifetimeRuined", "损坏物品留存", G_CLN, 0, 86400, "秒"),
    _gi("CleanupLifetimeDeadInfected", "丧尸尸体留存", G_CLN, 0, 86400, "秒"),
    _gi("CleanupLifetimeDeadAnimal", "动物尸体留存", G_CLN, 0, 86400, "秒"),
    _gi("CleanupLifetimeDeadPlayer", "玩家尸体留存", G_CLN, 0, 86400, "秒"),
    _gi("CleanupLifetimeLimit", "清理触发阈值", G_CLN, 0, 10000, "个", "一个区域堆积物品超过此数才触发清理"),
    _gi("CleanupAvoidance", "清理避让半径", G_CLN, 0, 10000, "米", "玩家附近此范围内不清理"),

    _gb("LootProxyPlacement", "战利品代理放置", G_LOOT, "1=物品通过 proxy 实体生成"),
    _gf("LootDamageMin", "战利品最小损耗", G_LOOT, 0, 1, "0-1", "0=全新"),
    _gf("LootDamageMax", "战利品最大损耗", G_LOOT, 0, 1, "0-1", "0=全新"),
    _gi("LootSpawnAvoidance", "刷新避让玩家", G_LOOT, 0, 10000, "米"),
    _gi("ZoneSpawnDist", "区域生成距离", G_LOOT, 0, 10000, "米", "玩家周围多少米内活跃刷新"),
    _gb("FoodDecay", "食物腐烂", G_LOOT, "1=食物会腐烂"),

    _gi("TimeHopping", "换服冷却", G_TIME, 0, 3600, "秒", "防快速换服刷物资"),
    _gi("TimeLogin", "登录耗时", G_TIME, 0, 600, "秒"),
    _gi("TimeLogout", "登出耗时", G_TIME, 0, 600, "秒"),
    _gi("TimePenalty", "非法登出惩罚", G_TIME, 0, 3600, "秒"),

    _gb("IdleModeStartup", "启动即进空闲", G_IDLE, "1=启动时进入空闲模式"),
    _gi("IdleModeCountdown", "空闲倒计时", G_IDLE, 0, 3600, "秒", "无玩家多少秒后进入空闲模式"),

    _gi("FlagRefreshFrequency", "旗帜刷新频率", G_FLAG, 0, 31536000, "秒", "刷新领地物品的间隔"),
    _gi("FlagRefreshMaxDuration", "旗帜最大持续", G_FLAG, 0, 31536000, "秒", "旗帜刷新物品的最长持续"),

    _gb("WorldWetTempUpdate", "湿度温度更新", G_WTH, "1=世界湿度/温度实时更新"),
]
GLOBALS_SPECS = {s.key: s for s in GLOBALS_FIELDS}


def load_globals(path):
    """解析 db/globals.xml → (values: dict name→value_str, types: dict name→'0'/'1', text)。"""
    p = Path(path)
    raw = p.read_bytes()
    text = raw.decode("utf-8-sig", "replace")
    values, types = {}, {}
    for line in text.splitlines():
        m = GLOBALS_VAR_RE.match(line)
        if m:
            values[m.group("name")] = m.group("value")
            types[m.group("name")] = m.group("type")
    return values, types, text


def save_globals(path, updates, backup=True):
    """updates: {name: 新 value 字符串}。逐行只替换 value 属性，其余字节原样保留。"""
    p = Path(path)
    text = p.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    out = []
    for line in text.split("\n"):
        line = line.rstrip("\r")
        m = GLOBALS_VAR_RE.match(line)
        if m and m.group("name") in updates:
            old = m.group("value")
            new = str(updates[m.group("name")])
            line = line.replace('value="%s"' % old, 'value="%s"' % new, 1)
        out.append(line)
    payload = nl.join(out).encode("utf-8")
    if backup and p.exists():
        shutil.copy2(p, p.with_name(p.name + ".bak"))
        prune_backups(p, keep=1)
    p.write_bytes(payload)


def ts():
    return datetime.now().strftime("[%H:%M:%S]")


# ---------- VPPAdminTools 管理员凭证（纯逻辑，可单测） ----------
# 两份文件都在 <profiles>/VPPAdminTools/Permissions/ 下：
#   credentials.txt          第一行是管理员密码（明文，≤32 字符），其余 // 行是 VPP 自带说明
#   SuperAdmins/SuperAdmins.txt  每行一个 Steam64 ID（17 位、7656119 开头）
VPP_PERM = "Permissions"
VPP_CRED = "credentials.txt"
VPP_ADMIN_DIR = "SuperAdmins"
VPP_ADMIN_FILE = "SuperAdmins.txt"
VPP_MAX_PW = 32
VPP_ID_RE = re.compile(r"7656119\d{10}\Z")
VPP_HEX64_RE = re.compile(r"[0-9a-fA-F]{64}\Z")
VPP_DROP_COMMENT = "REMOVE THIS LINE"      # 首次写入密码时应丢弃这行占位注释

VPP_MISSING = "missing"
VPP_EMPTY = "empty"
VPP_HASH = "hash"
VPP_PLAIN = "plain"
VPP_UNREADABLE = "unreadable"

VPP_STATE_CN = {
    VPP_MISSING: "文件尚未生成（服务器首次启动后由 VPP 创建）",
    VPP_EMPTY: "尚未设置（文件里还是 VPP 的占位说明）",
    VPP_HASH: "已设置（SHA256 摘要，无法回显；留空即不改）",
    VPP_PLAIN: "已设置（明文，服务器下次启动后自动转摘要）",
    VPP_UNREADABLE: "无法读取",
}


def vpp_cred_path(root):
    return Path(root) / VPP_PERM / VPP_CRED


def vpp_admin_path(root):
    return Path(root) / VPP_PERM / VPP_ADMIN_DIR / VPP_ADMIN_FILE


def _nl_of(raw):
    """沿用原文件的换行符；没有换行时按 Windows 习惯写 CRLF。"""
    if b"\r\n" in raw:
        return "\r\n"
    if b"\n" in raw:
        return "\n"
    return "\r\n"


def _read_vpp(path):
    raw = Path(path).read_bytes()
    return raw, raw.decode("utf-8-sig", "ignore")


def vpp_cred_state(path):
    """→ (状态, 首行内容)。摘要形态只返回摘要，明文照实返回。"""
    path = Path(path)
    if not path.is_file():
        return VPP_MISSING, ""
    try:
        _raw, text = _read_vpp(path)
    except OSError:
        return VPP_UNREADABLE, ""
    first = ""
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("//"):
            continue
        first = s
        break
    if not first:
        return VPP_EMPTY, ""
    if VPP_HEX64_RE.fullmatch(first):
        return VPP_HASH, first
    return VPP_PLAIN, first


def vpp_valid_id(value):
    return bool(VPP_ID_RE.fullmatch(str(value or "").strip()))


def vpp_split_ids(text):
    """多行文本 → ID 列表（去空、去重、保持顺序）。"""
    out = []
    for line in str(text or "").splitlines():
        s = line.strip()
        if s and s not in out:
            out.append(s)
    return out


def vpp_read_admins(path):
    """读 SuperAdmins.txt；跳过注释与 VPP 自带的占位说明（含空格的行）。"""
    path = Path(path)
    if not path.is_file():
        return []
    try:
        _raw, text = _read_vpp(path)
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("//") or " " in s:
            continue
        if s not in out:
            out.append(s)
    return out


def vpp_bad_ids(ids):
    return [x for x in ids if not vpp_valid_id(x)]


def _vpp_backup(path):
    path = Path(path)
    if not path.is_file():
        return ""
    bak = path.with_name(path.name + ".bak")
    try:
        shutil.copy2(path, bak)
    except OSError:
        return ""
    prune_backups(path, keep=1)
    return str(bak)


def vpp_write_credential(path, password):
    """把密码写到 credentials.txt 第一行（明文），保留 VPP 的 // 说明行。"""
    path = Path(path)
    pw = str(password or "").strip()
    if not pw:
        return False, "密码为空，未修改"
    if len(pw) > VPP_MAX_PW:
        return False, "密码最多 %d 个字符（当前 %d 个）" % (VPP_MAX_PW, len(pw))
    if any(ch in pw for ch in "\r\n"):
        return False, "密码不能换行"

    comments = []
    nl = "\r\n"
    if path.is_file():
        try:
            raw, text = _read_vpp(path)
        except OSError as e:
            return False, "读取失败：%s" % e
        nl = _nl_of(raw)
        comments = [ln.strip() for ln in text.splitlines()
                    if ln.strip().startswith("//")
                    and VPP_DROP_COMMENT.upper() not in ln.upper()]

    payload = (nl.join([pw] + comments) + nl).encode("utf-8")
    bak = _vpp_backup(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    except OSError as e:
        return False, "写入失败：%s" % e
    return True, "已写入密码（明文，服务器下次启动后自动转摘要）" + ("，原文件备份为 .bak" if bak else "")


def vpp_write_admins(path, ids):
    """ID 列表写回 SuperAdmins.txt（每行一个，先校验再写）。"""
    path = Path(path)
    clean = []
    for x in ids:
        s = str(x or "").strip()
        if s and s not in clean:
            clean.append(s)
    bad = vpp_bad_ids(clean)
    if bad:
        return False, "Steam64 ID 格式不对：" + "、".join(bad[:5])
    if not clean:
        return False, "管理员 ID 不能为空（清空会导致没人能进 VPP）"

    nl = "\r\n"
    if path.is_file():
        try:
            raw, _text = _read_vpp(path)
        except OSError as e:
            return False, "读取失败：%s" % e
        nl = _nl_of(raw)

    payload = (nl.join(clean) + nl).encode("utf-8")
    bak = _vpp_backup(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    except OSError as e:
        return False, "写入失败：%s" % e
    return True, "已写入 %d 个管理员 ID" % len(clean) + ("，原文件备份为 .bak" if bak else "")


def vpp_save_all(root, password, ids_text):
    """保存入口：密码留空则不动凭证；ID 必须先校验通过才允许写。"""
    root = Path(root)
    if not (root / VPP_PERM).is_dir():
        return False, "VPPAdminTools 目录不完整（缺 %s）：%s" % (VPP_PERM, root)

    ids = vpp_split_ids(ids_text)
    bad = vpp_bad_ids(ids)
    if bad:
        return False, "Steam64 ID 格式不对：" + "、".join(bad[:5])
    if not ids:
        return False, "✗ 管理员 ID 不能为空（清空会导致没人能进 VPP）"

    notes = []
    ok = True
    pw = str(password or "").strip()
    if pw:
        good, msg = vpp_write_credential(vpp_cred_path(root), pw)
        notes.append(("✓ " if good else "✗ ") + msg)
        ok = ok and good
    else:
        notes.append("· 密码未填写，保持原样")
    good, msg = vpp_write_admins(vpp_admin_path(root), ids)
    notes.append(("✓ " if good else "✗ ") + msg)
    ok = ok and good
    return ok, "；".join(notes)



class NotchButton(QPushButton):
    """右上角斜切：QSS 没有 clip-path，用窗口底色补一个三角，再描一条边线。

    斜边颜色跟随交互状态（常态很沉、悬停琥珀、按下深字底），
    避免出现一条「永远亮着」的装饰线——那种线会让整屏所有按钮同时抢注意力。
    """

    notch = 12

    def paintEvent(self, ev):
        super().paintEvent(ev)
        w, h = self.width(), self.height()
        if w < self.notch * 2 or h < self.notch * 2:
            return
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0x0a, 0x0b, 0x0e))     # 与窗口底同色 → 视觉上缺角
            path = QPainterPath()
            path.moveTo(w - self.notch, 0)
            path.lineTo(w, self.notch)
            path.lineTo(w, 0)
            path.closeSubpath()
            p.drawPath(path)
            if self.isDown():
                edge = QColor(0x14, 0x10, 0x0a)
            elif self.underMouse():
                edge = QColor(0xff, 0xd2, 0x4d)
            else:
                edge = QColor(0x4a, 0x3a, 0x10)
            p.setPen(QPen(edge, 1))
            p.drawLine(w - self.notch, 0, w - 1, self.notch - 1)
        finally:
            p.end()


class EmptyHintList(QListWidget):
    """空列表时在视口里给一段提示，避免面板留一大块死黑。

    直接重写 paintEvent 而不是塞占位 item：占位 item 会被 list_items() 当成数据读走。
    """

    def __init__(self, hint="", parent=None):
        super().__init__(parent)
        self._empty_hint = hint

    def setEmptyHint(self, text):
        self._empty_hint = text
        self.viewport().update()

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if self.count() or not self._empty_hint:
            return
        p = QPainter(self.viewport())
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            f = QFont(self.font())
            f.setPointSizeF(9.0)
            p.setFont(f)
            p.setPen(QColor(0x7b, 0x83, 0x99))
            r = self.viewport().rect().adjusted(12, 12, -12, -12)
            flags = int(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
                        | Qt.TextFlag.TextWordWrap)
            p.drawText(r, flags, self._empty_hint)
        finally:
            p.end()


class ElideLabel(QLabel):
    """宽度不够时按控件实际宽度省略文字。

    QLabel 原生的做法是硬裁切（"networkRangeDistan..." 直接被切掉尾巴，看不出被截断），
    这里改成「放得下就原样、放不下就 […] 省略」，并把完整文本挂到 tooltip 上。
    sizeHint 用**完整文本**的宽度，好让 QGridLayout 把列撑到内容真正需要的宽度。
    """

    def __init__(self, text="", mode=None, parent=None):
        super().__init__(parent)
        self._full = text
        self._mode = mode if mode is not None else Qt.TextElideMode.ElideRight
        self._sync()

    def fullText(self):
        return self._full

    def setText(self, text):                 # noqa: N802  (Qt 命名)
        self._full = text
        self._sync()

    def setElideMode(self, mode):
        self._mode = mode
        self._sync()

    def sizeHint(self):                      # noqa: N802
        s = super().sizeHint()
        need = self.fontMetrics().horizontalAdvance(self._full) + 2
        return QSize(max(s.width(), need), s.height())

    def minimumSizeHint(self):               # noqa: N802
        # 允许被压到很窄（压窄了会走省略号 + tooltip），否则窄窗口会让整行横向溢出
        return QSize(28, super().minimumSizeHint().height())

    def resizeEvent(self, ev):               # noqa: N802
        super().resizeEvent(ev)
        self._sync()

    def _sync(self):
        fm = self.fontMetrics()
        avail = max(0, self.width() - 2)
        if avail <= 0 or fm.horizontalAdvance(self._full) <= avail:
            super().setText(self._full)
        else:
            super().setText(fm.elidedText(self._full, self._mode, avail))


class RingSpinner(QWidget):
    """Uiverse galaxy「border-spin」loader 的 QPainter 移植。

    原组件（loaders/AbanoubMagdy1_hungry-elephant-87.html）靠
    `border: 7px solid <c>; border-top/bottom-color: transparent` + `@keyframes rotate`
    画出绕轴旋转的圆弧。QSS 没有 @keyframes，也没有可以用伪元素叠加的圆环，
    所以这里换成 QPainter 画 270° 圆弧 + QTimer 推进相位：视觉等价、可 60 fps、
    零图片资源、Dpi 无关。

    静止态画实心圆点，用来顶替原来纯文字的 "●" 状态灯。
    """

    SPAN = 270.0                     # 圆弧张角（度）；CSS 版是左右两段各 90° ≈ 180°

    def __init__(self, parent=None, size=14, thickness=2.0,
                 color="#f0b429", track="#2a3140", period=1.1):
        super().__init__(parent)
        self._px = int(size)
        self._thk = float(thickness)
        self._color = QColor(color)
        self._track = QColor(track)
        self._period = max(0.15, float(period))
        self._t0 = time.monotonic()
        self._spin = False
        self._timer = QTimer(self)
        self._timer.setInterval(16)          # ~60 fps
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(self._px, self._px)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    # ---- 对外 ----
    def setColor(self, color):
        c = QColor(color)
        if c.isValid() and c != self._color:
            self._color = c
            self.update()

    def setSpinning(self, on):
        on = bool(on)
        if on == self._spin:
            return
        self._spin = on
        if on:
            self._t0 = time.monotonic()      # 每次启动都从 0° 起转，避免跳角
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def isSpinning(self):
        return self._spin

    def set_state(self, color, spinning):
        """一次设完颜色 + 旋转态（状态灯每帧都会调，避免两次 repaint）。"""
        self.setColor(color)
        self.setSpinning(spinning)

    # ---- 内部 ----
    def _tick(self):
        self.update()

    def _angle(self):
        if not self._spin:
            return 0.0
        ph = (time.monotonic() - self._t0) % self._period
        return 360.0 * ph / self._period

    def paintEvent(self, ev):                    # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = self.width()
        h = self.height()
        pad = self._thk / 2.0 + 0.5
        box = QRectF(pad, pad, max(0.0, w - 2 * pad), max(0.0, h - 2 * pad))
        if self._spin:
            if self._track.alpha():
                p.setPen(QPen(self._track, self._thk))
                p.drawEllipse(box)
            pen = QPen(self._color, self._thk)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            # Qt: 0° 在 3 点钟、逆时针为正、单位 1/16°；CSS 顺时针旋转。
            start = (90.0 - self._angle()) * 16.0
            p.drawArc(box, int(start), int(-self.SPAN * 16.0))
        else:
            # 静止：实心点，直径按边框的 2.4 倍，视觉上比圆弧更「实」
            d = max(4.0, self._thk * 2.4)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(self._color))
            p.drawEllipse(QRectF((w - d) / 2.0, (h - d) / 2.0, d, d))
        p.end()


class SpinnerButton(QPushButton):
    """忙碌态在文字左侧显示转圈的按钮。

    不覆盖 paintEvent：QSS 已经把按钮背景/边框全接管，自己画容易盖掉文字。
    改成挂一个 RingSpinner 子控件 + raise_()，布局完全不动（按钮本来就是定宽 132）。
    """

    def __init__(self, text="", parent=None, spin_size=12, spin_x=9, busy_text=None):
        super().__init__(text, parent)
        self._idle_text = text
        self._busy_text = text if busy_text is None else busy_text
        self._spin_x = int(spin_x)
        self._spin = RingSpinner(self, size=spin_size, thickness=1.8,
                                 color="#ffd24d", track="#2a3140", period=1.0)
        self._spin.raise_()
        self._spin.hide()

    def setBusy(self, on, color="#ffd24d", switch_text=False):
        on = bool(on)
        if switch_text:                          # 小图标按钮用：忙碌时把 ⟳ 换成空串让位给转圈
            self.setText(self._busy_text if on else self._idle_text)
        if on:
            self._spin.setColor(color)
            self._spin.show()
            self._spin.raise_()
            self._spin.setSpinning(True)
        else:
            self._spin.setSpinning(False)
            self._spin.hide()

    def isBusy(self):
        return self._spin.isVisible()

    def resizeEvent(self, ev):                   # noqa: N802
        super().resizeEvent(ev)
        self._place()

    def _place(self):
        s = self._spin.width()
        x = self._spin_x
        if x < 0:                                # 负数表示居中
            x = (self.width() - s) // 2
        self._spin.move(x, max(0, (self.height() - s) // 2))


class FuncItem(QTreeWidgetItem):
    """树项 + QListWidgetItem 兼容签名：text()/setToolTip(msg)/data(role)/setData(role,v)
    等旧式无列号调用自动补第 0 列，让既有脚本与代码无需改写。"""

    def text(self, column=0):
        return super().text(column)

    def setToolTip(self, *args):
        super().setToolTip(0, args[0]) if len(args) == 1 else super().setToolTip(*args)

    def toolTip(self, column=0):
        return super().toolTip(column)

    def setForeground(self, *args):
        super().setForeground(0, args[0]) if len(args) == 1 else super().setForeground(*args)

    def setBackground(self, *args):
        super().setBackground(0, args[0]) if len(args) == 1 else super().setBackground(*args)

    def setData(self, *args):
        super().setData(0, args[0], args[1]) if len(args) == 2 else super().setData(*args)

    def data(self, *args):
        return super().data(0, args[0]) if len(args) == 1 else super().data(*args)

    def setSizeHint(self, *args):
        super().setSizeHint(0, args[0]) if len(args) == 1 else super().setSizeHint(*args)


class FuncTree(QTreeWidget):
    """左侧功能导航：分类可折叠，功能项用 UserRole 存 func_stack 页号。

    对外保留 QListWidget 的四个接口（count / item / setCurrentRow / currentRow），
    且都以「功能页号 0..6」为准，因此既有页面切页逻辑和回归脚本无需改动。
    """
    rowChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("funcList")
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)          # 用文字三角代替系统箭头，深色下更清晰
        self.setAnimated(False)                 # 7 项小树无需动画，避免折叠残影
        self.setIndentation(14)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._leafs = {}                        # page -> QTreeWidgetItem
        self._groups = {}                       # name -> QTreeWidgetItem
        self.currentItemChanged.connect(self._emit_page)
        self.itemClicked.connect(self._on_item_clicked)
        self.itemExpanded.connect(self._sync_group_label)
        self.itemCollapsed.connect(self._sync_group_label)

    # ---------- 构建 ----------
    def addGroup(self, name):
        it = FuncItem(["▾  " + name])
        it.setData(0, Qt.UserRole, -1)
        it.setFlags(Qt.ItemFlag.ItemIsEnabled)   # 只做折叠开关，不参与选中/置灰
        f = it.font(0)
        f.setBold(True)
        it.setFont(0, f)
        it.setForeground(0, QBrush(QColor("#f0b429")))   # 分类标题：琥珀黄，与子项拉开层级
        self.addTopLevelItem(it)
        self._groups[name] = it
        return it

    def addPage(self, name, page, parent=None):
        it = FuncItem([name])
        it.setData(0, Qt.UserRole, int(page))
        it.setSizeHint(0, QSize(0, 30))
        it.setForeground(0, QBrush(QColor("#c9d0de")))   # 子项白灰（QSS 已不设 color，须显式给）
        if parent is None:                      # 顶级独立功能（模组管理）与分类标题同级加粗
            f = it.font(0)
            f.setBold(True)
            it.setFont(0, f)
        if parent is None:
            self.addTopLevelItem(it)
        else:
            parent.addChild(it)
        self._leafs[int(page)] = it
        return it

    def expandAllGroups(self):
        for it in self._groups.values():
            it.setExpanded(True)

    # ---------- 折叠交互 ----------
    def _on_item_clicked(self, item, column):
        if item in self._groups.values():
            item.setExpanded(not item.isExpanded())

    def _sync_group_label(self, item):
        for name, it in self._groups.items():
            if it is item:
                it.setText(0, ("▾  " if it.isExpanded() else "▸  ") + name)
                break

    def _emit_page(self, cur, prev):
        if cur is None:
            return
        page = cur.data(0, Qt.UserRole)
        if isinstance(page, int) and page >= 0:
            self.rowChanged.emit(page)

    # ---------- QListWidget 兼容接口（按功能页号） ----------
    def count(self):
        return len(self._leafs)

    def item(self, row):
        return self._leafs.get(int(row))

    def setCurrentRow(self, row):
        it = self._leafs.get(int(row))
        if it is None:
            return
        p = it.parent()
        if p is not None:
            p.setExpanded(True)
        self.setCurrentItem(it)

    def currentRow(self):
        it = self.currentItem()
        if it is None:
            return -1
        page = it.data(0, Qt.UserRole)
        return page if isinstance(page, int) and page >= 0 else -1


class Panel(QFrame):
    """旧版同款面板：30px 标题头 + body，边框统一，保证多栏框框对齐。"""

    def __init__(self, title="", hint="", parent=None):
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        head = QFrame()
        head.setObjectName("panelHead")
        head.setFixedHeight(30)
        head.setAttribute(Qt.WA_StyledBackground, True)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(10, 0, 8, 0)
        hl.setSpacing(8)
        bar = QFrame()                    # 标题前的琥珀竖条：做成真控件，
        bar.setFixedSize(3, 11)           # 因为画在 Panel.paintEvent 里会被
        bar.setStyleSheet("background:#f0b429;border:none;")   # 子控件 panelHead 盖掉
        hl.addWidget(bar)
        t = QLabel(title)
        t.setObjectName("panelTitle")
        h = QLabel(hint)
        h.setObjectName("panelHint")
        hl.addWidget(t)
        hl.addWidget(h)
        hl.addStretch(1)
        self.head = hl                    # 标题栏布局：外部可往右侧塞小按钮
        self.hint = h                     # 标题旁说明文字：外部可随状态改写
        outer.addWidget(head)
        body_frame = QFrame()
        body_frame.setObjectName("panelBody")
        body_frame.setAttribute(Qt.WA_StyledBackground, True)
        self.body = QVBoxLayout(body_frame)
        self.body.setContentsMargins(9, 8, 9, 9)
        self.body.setSpacing(7)
        outer.addWidget(body_frame, 1)



def _apply_dark_titlebar(win):
    """把 Windows 原生标题栏切成深色。

    浅色标题栏压在暗色界面上非常跳（截图里一眼就看到那条白条），
    Win10 1809+ 用属性 20，更老的版本只有 19。失败就静默跳过——
    纯观感优化，不影响任何功能。
    """
    try:
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        dwm.DwmSetWindowAttribute.restype = ctypes.c_long
        hwnd = ctypes.c_void_p(int(win.winId()))
        on = ctypes.c_int(1)
        for attr in (20, 19):
            if dwm.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(on), ctypes.sizeof(on)) == 0:
                return True
    except Exception:
        pass
    return False


class Launcher(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        _icon = app_icon_path()
        if _icon is not None:
            self.setWindowIcon(QIcon(str(_icon)))
        self.setGeometry(100, 60, 1140, 730)
        self.setMinimumSize(1000, 680)
        self.server_proc = None
        self.client_proc = None
        self.cfg_path = resolve_config_path()
        self.cfg = self.load_config()
        self.cfg_doc = None
        self.cfg_enc = None
        self.cfg_widgets = {}
        self._cfg_hold = []
        self.mission_editing = False
        self._copy_worker = None
        self._lists_ready = False          # 列表回填完成前，禁止保存覆盖配置里的挂载列表
        self.server_launch_ts = 0.0        # 本次服务端启动时刻（用于锁定本次运行的 RPT）
        self._ready_verdict = None         # None=未判定 loading=加载中 ready=就绪 failed=任务脚本异常
        self._ready_cache = (0.0, None)    # (采样时间, 结论) 节流，避免每秒读盘
        self._corrupt_notified = False     # 存档拖死服务端的提示只弹一次
        self.client_mode = False           # 客户端模式：本机不开服，只连局域网服务器
        self._update_manifest = None       # 检查更新拿到的新版清单
        self._upd_checking = False
        self._upd_downloading = False
        self._upd_worker = None
        self._dl_worker = None
        self._lan_worker = None            # 局域网扫描线程
        self._lan_scanning = False
        self._verify_worker = None         # 服务器连接验证线程
        self._verifying = False
        self._discover_worker = None       # 局域网服务端自动发现线程
        self._discovering = False
        self._client_server_status = None  # 客户端模式下，互联查询返回的服务端状态 dict
        self._status_row_widgets = {}      # 状态面板各行 row 引用（key→row，用于模式 show/hide）
        self._lan_status_cache = ""        # 局域网互联状态快照（UDP 互联线程只读）
        self._lan_interop = None           # 局域网互联服务端线程
        self._tray = None                  # 系统托盘图标（QSystemTrayIcon）
        self._tray_menu = None             # 托盘右键菜单
        self._tray_hint_shown = False      # 首次缩到托盘时的气泡提示只弹一次
        self._explicit_quit = False        # True = 确实要退出（托盘菜单「退出」/ 已记住 exit）
        self.vpp_root = None              # 当前使用的 VPPAdminTools 目录
        self._vpp_perm_ok = False
        self._vpp_saved_ids = ""
        self._vpp_cred_state = VPP_MISSING
        self._vpp_loading = False
        self._activate_timer = None       # 单实例：监听“再次启动”信号文件
        self.build_ui()
        self._init_tray()
        self._start_activate_watcher()
        self.apply_config()
        self._auto_client_mode_on_no_server()   # 纯客户端机（无 DayZServer）自动进客户端模式，不造服务端目录
        self._start_lan_interop()
        self.ensure_profile_dir(quiet=True)   # 纯净包没有 profiles 文件夹 → 启动时就补上
        self.restore_mod_lists()
        self.sync_mod_lists()          # 启动即按磁盘实况校准（文件夹没了就从列表移除）
        self.sync_mod_keys(quiet=True)  # 补齐模组签名密钥（verifySignatures=2 缺 key 会被踢）
        self.reload_vpp(quiet=True)
        self.reload_cfg_doc(quiet=True)
        self.update_status()
        QTimer.singleShot(80, self.update_status)   # 布局稳定后再刷一次（地图名省略依赖真实宽度）
        self.log("SYSTEM ONLINE :: 整合包根目录 = %s" % ROOT)
        if getattr(self, "client_mode", False):
            self.log("TIP :: 客户端模式已生效（本机只当客户端）：「链接模组文件夹」只在本机 DayZ 目录建链接，"
                     "不碰服务端；启动器下次打开仍是客户端模式。")
        else:
            self.log("TIP :: 「链接模组文件夹」会在客户端+服务端为每个 @ 模组建立目录链接（不复制，双端共用一份实体）；「删除链接模组」只拆链接，实体文件保留在「模组」文件夹。")
        self.log("TIP :: 换地图会同步修改 serverDZ.cfg 的 template 字段（CFG 设置页可见）。")
        # 窗口画完再体检：缺客户端/服务端目录先提醒，再决定要不要询问导入
        QTimer.singleShot(400, self._startup_env_check)
        # 检查更新默认「纯手动」：启动不联网、不查版本，只有点标题栏「↓ 检查更新」才请求。
        # 想恢复开机静默检查：右键更新按钮勾选「启动时自动检查更新」，或改 cfg 的 update_auto_check=true。
        if self.cfg.get("update_auto_check"):
            QTimer.singleShot(4000, lambda: self.check_update(interactive=False))
            self.log("UPDATE :: 自动检查已开启（启动 4 秒后静默查一次，发现新版只变色不下载）")
        else:
            self.log("UPDATE :: 手动模式 —— 启动不联网；要查新版请点标题栏「↓ 检查更新」")

    # ---------- 配置 ----------
    def default_config(self):
        missions = detect_missions()
        mission = missions[0] if missions else "dayzOffline.chernarusplus"
        return {
            "ip": "127.0.0.1",
            "port": "2302",
            "player": "Player",
            "mission": mission,
            "profiles": pick_default_profile(),  # 删 data/首次启动：扫描磁盘已有 profiles，A_Profiles 优先；没有则用 A_Profiles 待新建
            "profile_map": {},
            "mods": [],
            "server_mods": [],
            "client_mode": False,     # 客户端模式：本机只当客户端，连局域网服务器
            "update_auto_check": False,   # 启动时是否自动检查更新（默认手动：只有点按钮才联网）
            "inedia_profile": "",     # 丧尸难度的目标模组配置文件夹；空 = 跟随 CFG 的 -profiles
            "fishing_profile": "",    # 钓鱼难度的目标模组配置文件夹；空 = 跟随 CFG 的 -profiles
            "close_action": "",       # 关闭窗口(X)行为：""=首次询问并记住；"tray"=最小化到托盘；"exit"=直接退出
        }

    def load_config(self):
        base = self.default_config()
        if self.cfg_path.is_file():
            try:
                with open(self.cfg_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                base.update(data)
                old_client = data.get("client_mods", [])
                old_server = data.get("server_mods", [])
                if "mods" not in data:
                    merged = []
                    for x in list(old_client) + list(old_server):
                        if x not in merged:
                            merged.append(x)
                    base["mods"] = merged
                    base["server_mods"] = data.get("server_only_mods", [])
            except Exception as e:
                try:
                    print("load config error:", e)
                except Exception:
                    pass
        return base

    def save_config(self, quiet=False):
        self.cfg["ip"] = self.ip_edit.text().strip()
        self.cfg["port"] = self.port_edit.text().strip()
        self.cfg["player"] = self.player_edit.text().strip()
        self.cfg["mission"] = self.mission_combo.currentText()
        self.cfg["profiles"] = self.profiles_edit.text().strip()
        self.cfg["client_mode"] = bool(getattr(self, "client_mode", False))
        # 保存当前地图↔profiles 的对应关系
        pmap = self.cfg.get("profile_map", {})
        if not isinstance(pmap, dict):
            pmap = {}
        if self.cfg["mission"] and self.cfg["profiles"]:
            pmap[self.cfg["mission"]] = self.cfg["profiles"]
        self.cfg["profile_map"] = pmap
        if self._lists_ready:
            # 列表即真相：磁盘上没有的模组不会留在列表里，配置照实写入
            self.cfg["mods"] = self.list_items(self.mods_list)
            self.cfg["server_mods"] = self.list_items(self.server_mods_list)
        try:
            self.cfg_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.cfg_path, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            QMessageBox.warning(self, "SAVE ERROR", str(e))
            return
        if not quiet:
            self.log("SAVE :: 已保存启动配置 data/launcher_config.json（IP/端口/玩家名/地图/Profiles/模组列表；不含 serverDZ.cfg）")

    def apply_config(self):
        self.ip_edit.setText(self.cfg.get("ip", "127.0.0.1"))
        self.port_edit.setText(self.cfg.get("port", "2302"))
        self.player_edit.setText(self.cfg.get("player", "Player"))
        missions = detect_missions()
        # 屏蔽信号：初始化加载不应触发「换图同步 CFG」确认框
        self.mission_editing = True
        self.mission_combo.clear()
        self.mission_combo.addItems(missions or [self.cfg.get("mission", "")])
        idx = self.mission_combo.findText(self.cfg.get("mission", ""))
        if idx >= 0:
            self.mission_combo.setCurrentIndex(idx)
        self.mission_editing = False
        # profiles：优先用当前地图绑定的专属目录；没有绑定就用上次保存的目录；
        # 两者都空（删 data / 首次启动）则扫描磁盘已有 profiles，A_Profiles 优先，绝不另建 !Server-Profiles
        cur_mission = self.mission_combo.currentText()
        pmap = self.cfg.get("profile_map", {})
        prof = pmap.get(cur_mission, "") if isinstance(pmap, dict) else ""
        if not prof:
            prof = self.cfg.get("profiles", "") or ""
        if not prof:
            prof = pick_default_profile()
            if prof:
                self.cfg["profiles"] = prof
        self.profiles_edit.setText(prof)
        # 客户端模式：恢复上次选择（不触发 toggled，避免初始化时刷日志）
        mode = bool(self.cfg.get("client_mode", False))
        self.client_mode = mode
        self.chk_client_mode.blockSignals(True)
        self.chk_client_mode.setChecked(mode)
        self.chk_client_mode.blockSignals(False)
        self.chk_client_mode.setText("[√]  客户端模式" if mode else "[ ]  客户端模式")
        self._sync_server_buttons()
        self._sync_func_rail()

    def _auto_client_mode_on_no_server(self):
        """初始没有服务端环境 → 自动切客户端模式（本机只当客户端），不创建服务端文件夹/文件。

        只在「当前是服务端模式」且「服务端程序缺失」时触发：
        纯客户端机器（没放 DayZServer 目录）首次打开即自动进客户端模式，
        后续 ensure_profile_dir / sync_mod_keys 等都会走客户端分支，不在本机造服务端目录。
        """
        if self.client_mode:
            return
        if SERVER_EXE.is_file():
            return
        self.client_mode = True
        self.cfg["client_mode"] = True
        self.chk_client_mode.blockSignals(True)
        self.chk_client_mode.setChecked(True)
        self.chk_client_mode.blockSignals(False)
        self.chk_client_mode.setText("[√]  客户端模式")
        self._sync_server_buttons()
        self._sync_func_rail()
        self._sync_status_visibility()
        self.log("MODE :: 未检测到服务端程序（%s），已自动切换客户端模式：本机只当客户端，不创建服务端目录。" % SERVER_EXE)

    @staticmethod
    def list_items(widget):
        return [widget.item(i).data(Qt.UserRole) for i in range(widget.count())]

    # ---------- 挂载列表持久化 ----------
    def restore_mod_lists(self):
        """启动时把配置里的挂载列表回填进两个列表。

        历史坑：早期版本只有保存、没有回填，重启后列表必然空；一旦退出/启动服务端，
        closeEvent 里的 save_config 又会把空列表写回配置，等于把记录擦掉。
        列表随后会被 sync_mod_lists() 按磁盘实况校准（文件没了就没了）。
        """
        for widget, key in ((self.mods_list, "mods"), (self.server_mods_list, "server_mods")):
            widget.clear()
            raw = self.cfg.get(key)
            if not isinstance(raw, (list, tuple)):
                raw = []
            seen, missing = [], []
            for p in raw:
                if not str(p).strip():
                    continue
                name = Path(str(p)).name
                if not name:
                    continue
                if not name.startswith("@"):
                    name = "@" + name
                record = str(ROOT / "DayZ" / name)
                if record in seen:
                    continue
                seen.append(record)
                self.add_item(widget, record)
                if not (ROOT / "DayZ" / name).is_dir():
                    missing.append(name)
            self.cfg[key] = seen
            if seen:
                self.log("RESTORE :: %s 已恢复 %d 个挂载项（launcher_config.json）" %
                         ("模组" if key == "mods" else "服务端模组", len(seen)))
            if missing:
                self.log("RESTORE :: 以下目录在客户端 DayZ 下不存在，仅保留列表项：%s"
                         % ", ".join(missing))
        self._lists_ready = True
        self.save_config(quiet=True)

    @staticmethod
    def installed_mod_names():
        """客户端 DayZ 目录下所有 @ 开头的模组文件夹名（排序）。"""
        d = ROOT / "DayZ"
        if not d.is_dir():
            return []
        try:
            return sorted((p.name for p in d.iterdir()
                           if p.is_dir() and p.name.startswith("@")), key=str.casefold)
        except OSError:
            return []

    def import_installed_mods(self, widget):
        """把 DayZ 目录下已存在的 @ 模组全部加入列表（只写列表，不动任何文件）。"""
        names = self.installed_mod_names()
        if not names:
            self._warn_dark("无可导入",
                            "客户端 DayZ 目录下没有 @ 开头的模组文件夹：\n\n  %s\n\n"
                            "先把客户端目录放回整合包根目录，再点「⟳ 刷新环境」。"
                            % CLIENT_DIR)
            return
        current = self.list_items(widget)
        added = []
        for n in names:
            record = str(ROOT / "DayZ" / n)
            if record in current:
                continue
            self.add_item(widget, record)
            added.append(n)
        self.save_config(quiet=True)
        self.refresh_mod_marks()
        self.sync_mod_keys(quiet=True)      # 导入的模组同样要补 keys，否则进服会被踢
        self.log("IMPORT :: 已把 %d 个已安装模组加入%s列表（未复制/未删除文件）" %
                 (len(added), "模组" if widget is self.mods_list else "服务端模组"))
        if added:
            self._warn_dark("已导入", "已加入 %d 个模组：\n\n%s" %
                            (len(added), "\n".join("  · " + n for n in added[:20])))

    def _maybe_offer_import(self):
        """列表空但磁盘有模组时，问一次是否导入（防止像旧版那样一片空白）。"""
        if self.list_items(self.mods_list) or self.list_items(self.server_mods_list):
            return
        names = self.installed_mod_names()
        if not names:
            return
        body = ("挂载列表是空的，但客户端 DayZ 目录下已有 %d 个 @ 模组：\n\n%s\n\n"
                "是否全部加入「模组」挂载列表？\n"
                "（只写列表，不会复制或删除任何文件；不需要的条目可右键仅从列表移除）" %
                (len(names), "\n".join("  · " + n for n in names[:10]) +
                 ("\n  …（共 %d 个）" % len(names) if len(names) > 10 else "")))
        dlg = HackerDialog(self, "发现已安装模组", body, ["导入", "跳过"], default_index=0)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("IMPORT :: 已跳过导入（之后可右键列表 → 导入已安装模组）")
            return
        self.import_installed_mods(self.mods_list)

    def _mod_list_menu(self, widget, pos):
        menu = QMenu(widget)
        a_imp = menu.addAction("导入 DayZ 目录下所有已安装 @ 模组")
        a_keys = menu.addAction("安装签名密钥（补 DayZServer\\keys）")
        a_noverify = menu.addAction("关闭签名校验（verifySignatures = 0）")
        a_unmount = menu.addAction("仅从列表移除选中项（不删文件）")
        menu.addSeparator()
        a_purge = menu.addAction("解除选中模组的双端链接（实体保留）")
        act = menu.exec(widget.viewport().mapToGlobal(pos))
        if act is a_imp:
            self.import_installed_mods(widget)
        elif act is a_keys:
            self.fix_mod_keys()
        elif act is a_noverify:
            self.disable_signature_check()
        elif act is a_unmount:
            self.remove_from_list_only(widget)
        elif act is a_purge:
            self.unlink_mod(widget)

    def fix_mod_keys(self):
        """手动补签名密钥：把已挂载模组的 keys/*.bikey 装进两端 keys 目录。"""
        vs = cfg_verify_signatures()
        if vs == 0:
            self._warn_dark("签名密钥",
                            "serverDZ.cfg 已经关闭签名校验（verifySignatures = 0），\n"
                            "服务端不检查 PBO 签名，不需要安装任何 .bikey。")
            return
        added, mods_hit, failed, no_key = self.sync_mod_keys()
        body = ("已扫描 %d 个模组，补装密钥文件 %d 个（涉及 %d 个模组）。\n\n"
                "服务端 keys 目录：%s" % (len(self.list_items(self.mods_list)) +
                                         len(self.list_items(self.server_mods_list)),
                                         added, mods_hit, SERVER_DIR / "keys"))
        if no_key:
            body += ("\n\n以下模组的 PBO 有签名但没带 keys 目录，无法自动补：\n  · "
                     + "\n  · ".join(no_key))
        if failed:
            body += "\n\n失败 %d 个，请检查 DayZServer\\keys 写入权限。" % failed
        body += ("\n\n提示：单机离线整合包直接把这个开关改成 0 更省事——"
                 "\n右键菜单「关闭签名校验（verifySignatures = 0）」")
        self.log("KEYS :: 手动补装完成，新增 %d 个密钥文件（%d 个模组）" % (added, mods_hit))
        self.update_status()
        self._warn_dark("签名密钥", body)

    def set_verify_signatures(self, value):
        """把 serverDZ.cfg 的 verifySignatures 改成 value（0=关闭校验）。

        ★ 只做字节级替换那一行，其余字节（注释、对齐、编码、换行）一律不动；
          写前留 .bak_YYYYMMDD 备份。改完重载 CFG 页，状态行立即反映。
        """
        if not SERVER_CFG.is_file():
            self._warn_dark("无法修改", "serverDZ.cfg 不存在：\n%s\n\n"
                                       "服务端目录放回根目录后再试。" % SERVER_CFG)
            return False
        try:
            raw = SERVER_CFG.read_bytes()
        except OSError as e:
            self._warn_dark("无法修改", "读取 serverDZ.cfg 失败：%s" % e)
            return False
        pat = re.compile(rb"^([ \t]*verifySignatures[ \t]*=[ \t]*)(-?\d+)", re.M)
        m = pat.search(raw)
        if m is None:
            self._warn_dark("无法修改", "serverDZ.cfg 里找不到 verifySignatures 这一行。")
            return False
        if m.group(2) == str(value).encode():
            self.log("CFG :: verifySignatures 已是 %s，无需改动" % value)
            return True
        bak = SERVER_CFG.with_name("%s.bak_%s" % (SERVER_CFG.name, datetime.now().strftime("%Y%m%d")))
        try:
            if not bak.exists():
                bak.write_bytes(raw)
            new = raw[:m.start(2)] + str(value).encode() + raw[m.end(2):]
            assert len(new) == len(raw) - len(m.group(2)) + len(str(value))  # 只动那几个数字
            SERVER_CFG.write_bytes(new)
            prune_backups(SERVER_CFG, keep=1)      # 备份只留前一版
        except Exception as e:
            self._warn_dark("无法修改", "写入 serverDZ.cfg 失败：%s" % e)
            return False
        self.log("CFG :: verifySignatures %s → %s（备份 %s）"
                 % (m.group(2).decode(), value, bak.name))
        if SERVER_CFG.is_file():
            self.reload_cfg_doc(quiet=True)
        self.update_status()
        return True

    def disable_signature_check(self):
        """一键关闭签名校验：单机离线整合包不需要 .bikey 校验。"""
        old = cfg_verify_signatures()
        if old == 0:
            self._warn_dark("签名校验", "当前已经是 verifySignatures = 0（不校验签名）。")
            return
        body = ("要把 serverDZ.cfg 的签名校验关掉吗？\n\n"
                "  verifySignatures = %s  →  0\n\n"
                "作用：服务端不再校验模组 PBO 的 .bisign 签名，\n"
                "      模组不带 .bikey 也不会把客户端踢出去（0x00040074）。\n"
                "单机 / 离线整合包推荐关闭；开公网服再改回 2。\n\n"
                "原文件会备份成 serverDZ.cfg.bak_<日期>，只改这一行。\n"
                "改完需重启服务端才生效。%s"
                % ("?" if old is None else old,
                   "" if old is not None else "\n（当前没读到该字段，将按默认 2 处理）"))
        dlg = HackerDialog(self, "关闭签名校验", body, ["改成 0", "取消"], default_index=0)
        dlg.exec()
        if dlg.result_index != 0:
            return
        if self.set_verify_signatures(0):
            self._warn_dark("已关闭签名校验",
                            "serverDZ.cfg 现在是 verifySignatures = 0；\n"
                            "重启服务端后生效，之后无需再管 .bikey。")

    def remove_from_list_only(self, widget):
        """只摘掉列表条目，客户端/服务端文件夹保持不动。"""
        items = list(widget.selectedItems())
        if not items:
            return
        names = [Path(it.data(Qt.UserRole)).name for it in items]
        dlg = HackerDialog(
            self, "仅从列表移除",
            "只把这些条目从挂载列表移出，不删除、不移动任何文件：\n\n"
            + "\n".join("  · %s" % n for n in names) + "\n\n是否继续？",
            ["Yes", "No"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("LIST :: 已取消移除 %s" % ", ".join(names))
            return
        for it in items:
            widget.takeItem(widget.row(it))
        self.save_config(quiet=True)
        self.log("LIST :: 已从列表移除 %s（文件保留）" % ", ".join(names))

    @staticmethod
    def fill_list(widget, paths):
        widget.clear()
        for p in paths:
            Launcher.add_item(widget, p)

    @staticmethod
    def add_item(widget, path):
        # 列表只显示模组名；完整路径放 UserRole / 悬浮提示，逻辑不受影响
        it = QListWidgetItem(Path(path).name)
        it.setData(Qt.UserRole, path)
        it.setToolTip(str(path))
        widget.addItem(it)

    # ---------- UI ----------
    def build_ui(self):
        self.setFont(QFont("Consolas", 10))
        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_topbar())

        body = QHBoxLayout()
        body.setContentsMargins(8, 8, 8, 8)
        body.setSpacing(8)
        body.addWidget(self._build_rail(), 0)          # 196 固定
        body.addWidget(self._build_func_rail(), 0)     # 184 固定
        self.func_stack = QStackedWidget()
        self.func_stack.addWidget(self._build_mods_view())     # 0 模组管理
        self.func_stack.addWidget(self._build_vpp_page())      # 1 VPP 管理（管理员凭证）
        self.func_stack.addWidget(self._build_cfg_page())      # 2 CFG 设置（内含更换地图子页）
        self.func_stack.addWidget(self._build_player_page())   # 3 玩家信息
        self.func_stack.addWidget(self._build_player_saves_page())  # 4 玩家存档
        self.func_stack.addWidget(self._build_logs_page())         # 5 日志管理（缓存+服日志+客日志 三合一）
        self.func_stack.addWidget(self._build_inedia_page())       # 6 丧尸难度（Inedia 三档）
        self.func_stack.addWidget(self._build_globals_page())      # 7 经济参数（db/globals.xml）
        self.func_stack.addWidget(self._build_fishing_page())      # 8 钓鱼难度（NY/FC/Terje 三档）
        self.func_stack.addWidget(self._build_terje_page())        # 9 Terje 设置（Core/Skills/Medicine 三档）
        body.addWidget(self.func_stack, 1)
        outer.addLayout(body, 1)

        log = Panel("程序操作日志", "")
        log.setFixedHeight(150)
        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)
        log.body.addWidget(self.log_edit, 1)
        outer.addWidget(log)

        self.status_timer = QTimer(self)
        self.status_timer.timeout.connect(self.update_status)
        self.status_timer.start(1000)
        self.func_list.setCurrentRow(0)
        _apply_dark_titlebar(self)      # 原生标题栏跟着变深，不然一条白边很跳

    def _build_topbar(self):
        bar = QWidget()
        bar.setObjectName("hackerbar")
        bar.setFixedHeight(46)
        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 0, 10, 0)
        h.setSpacing(10)
        title = QLabel('<span style="color:#f0b429;">&#9654;&nbsp; DAYZ</span>'
                       '&nbsp;&nbsp;<span style="color:#6b7488;">//</span>&nbsp;&nbsp;'
                       '<span style="color:#e8ebf2;">BM整合包启动器</span>')
        title.setTextFormat(Qt.TextFormat.RichText)
        title.setObjectName("header")
        h.addWidget(title)
        h.addStretch(1)
        # 客户端模式（本机不开服、只连局域网服务器）—— 放标题栏右侧，常年可见
        self.chk_client_mode = QPushButton("[ ]  客户端模式")
        self.chk_client_mode.setObjectName("modeToggle")
        self.chk_client_mode.setProperty("place", "top")
        self.chk_client_mode.setCheckable(True)
        self.chk_client_mode.setFixedHeight(26)
        self.chk_client_mode.setFixedWidth(148)   # 固定宽度：勾选前后文案等长，标题栏不跳动
        self.chk_client_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_client_mode.setToolTip(
            "给「服务器跑在局域网里另一台电脑」的玩家机用。勾上后：\n"
            "  · 「启动服务端 / 关闭服务端」置灰，不再检查本机服务端状态与 RPT；\n"
            "  · 「启动客户端」直接连「服务器状态」里的 IP:端口（可用 ⟳ 扫描自动填）；\n"
            "  · 链接模组只建客户端这一端，不碰 DayZServer（本机根本没这个目录）；\n"
            "  · 跳过双端模组一致性校验，只校验本机客户端目录里的模组；\n"
            "  · 不再自动往 DayZServer 目录里补签名密钥 / 模组配置。\n\n"
            "选择会被记住：下次打开启动器仍是这个模式。\n"
            "本机要开服时，点一下取消勾选即可回到服务端模式。")
        self.chk_client_mode.toggled.connect(self.on_client_mode)
        h.addWidget(self.chk_client_mode)
        # 刷新环境（原在左栏底部，搬上来和模式开关并排）
        self.btn_refresh_env = QPushButton("⟳  刷新环境")
        self.btn_refresh_env.setObjectName("topBtn")
        self.btn_refresh_env.setFixedHeight(26)
        self.btn_refresh_env.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh_env.setToolTip(
            "重新体检：环境（客户端/服务端/exe/CFG/地图目录）、地图列表、\n"
            "模组挂载、模组配置目录、VPP、CFG、签名密钥；\n"
            "模组列表按磁盘实况同步（文件夹不存在就移出）；\n"
            "签名密钥缺失会自动装进 DayZServer\\keys（缺它进服必被踢）")
        self.btn_refresh_env.clicked.connect(lambda: self.refresh_all(interactive=True))
        h.addWidget(self.btn_refresh_env)
        # 检查更新：默认手动，点一下才联网；右键可开「启动时自动检查」
        self.btn_update = SpinnerButton("↓  检查更新")
        self.btn_update.setObjectName("topBtn")
        self.btn_update.setFixedHeight(26)
        self.btn_update.setFixedWidth(132)      # 固定宽度：文案变化时标题栏不跳动
        self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update.setToolTip(
            "手动检查启动器是否有新版本（%s）。\n"
            "启动时不联网、不自动检查；点一下才请求。\n"
            "发现新版会变色提示，点一下即可下载并自动替换重启。\n"
            "右键这个按钮 → 可切换「启动时自动检查更新」（默认关闭）。" % UPDATE_PAGE)
        self.btn_update.clicked.connect(self.on_update_clicked)
        self.btn_update.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.btn_update.customContextMenuRequested.connect(self._update_btn_menu)
        h.addWidget(self.btn_update)
        # 版本号：只显示 "vX.Y.Z"，后面不再挂 STANDALONE 之类的英文后缀
        self.tag = QLabel("v%s" % APP_VERSION)
        self.tag.setObjectName("tag")
        self.tag.setToolTip("启动器版本 %s" % APP_VERSION)
        h.addWidget(self.tag)
        return bar

    # ---------- 检查更新 ----------
    def _set_update_btn(self, text, is_new=False, enabled=True, busy=False):
        self.btn_update.setText(text)
        want = "1" if is_new else "0"
        if self.btn_update.property("new") != want:
            self.btn_update.setProperty("new", want)
            self.btn_update.style().unpolish(self.btn_update)
            self.btn_update.style().polish(self.btn_update)
        self.btn_update.setEnabled(enabled)
        # 忙碌态在文字左侧叠一个转圈（子控件方式，不占布局、不改按钮宽度）
        self.btn_update.setBusy(busy, color="#3fbf8f" if is_new else "#ffd24d")

    def _update_btn_menu(self, pos):
        """更新按钮右键菜单：切换「启动时自动检查」/ 立即检查 / 打开发布页。"""
        menu = QMenu(self.btn_update)
        auto = bool(self.cfg.get("update_auto_check"))
        a_auto = menu.addAction("启动时自动检查更新（当前：%s）" % ("开启" if auto else "关闭"))
        a_auto.setCheckable(True)
        a_auto.setChecked(auto)
        menu.addSeparator()
        a_now = menu.addAction("立即检查一次")
        a_page = menu.addAction("打开 GitHub 发布页")
        act = menu.exec(self.btn_update.mapToGlobal(pos))
        if act is None:
            return
        if act is a_now:
            self.check_update(interactive=True)
        elif act is a_page:
            try:
                os.startfile(UPDATE_PAGE)
            except Exception as e:
                self.log("UPDATE :: 打开发布页失败（%s）" % e)
        elif act is a_auto:
            self.set_auto_check(a_auto.isChecked())

    def set_auto_check(self, on):
        """设置「启动时自动检查更新」并落盘（右键菜单 / 测试共用）。"""
        self.cfg["update_auto_check"] = bool(on)
        self.save_config(quiet=True)
        state = self.cfg["update_auto_check"]
        self.log("UPDATE :: 启动时自动检查 = %s" % ("开启（下次启动生效）" if state else "关闭（纯手动）"))
        self.log("TIP :: 关闭后启动器不再联网查版本，只有点「↓ 检查更新」才请求。")
        return state

    def on_update_clicked(self):
        if self._upd_downloading:
            return
        m = self._update_manifest
        if m and ver_newer(m.get("version")):
            self._prompt_update(m)          # 已知有新版：直接进更新流程
        else:
            self.check_update(interactive=True)

    def check_update(self, interactive=True):
        """后台查版本清单。interactive=False 时完全静默（仅在开启自动检查时使用）。"""
        if self._upd_checking or self._upd_downloading:
            return
        self._upd_checking = True
        self._set_update_btn("查询中…", bool(self._update_manifest), False, busy=True)
        w = UpdateCheckWorker()
        self._upd_worker = w
        w.done.connect(lambda ok, payload, it=interactive: self._on_check_done(ok, payload, it))
        w.start()

    def _on_check_done(self, ok, payload, interactive):
        self._upd_checking = False
        if not ok:
            self._set_update_btn("↓  检查更新")
            self.log("UPDATE :: 检查失败（%s）" % payload)
            if interactive:
                HackerDialog(
                    self, "检查更新",
                    "连不上更新服务器。\n\n%s\n\n"
                    "常见原因：\n"
                    "  · 本机没联网，或 DNS 被拦截\n"
                    "  · GitHub 在当前网络不可达\n\n"
                    "可以到下面这个页面手动下载最新版：\n%s" % (payload, UPDATE_PAGE),
                    ["OK"]).exec()
            return
        m = payload
        remote = m.get("version")
        if ver_newer(remote):
            self._update_manifest = m
            self._set_update_btn("↓  v%s 可用" % remote, True)
            self.log("UPDATE :: 发现新版本 v%s（当前 v%s），清单来源 %s"
                     % (remote, APP_VERSION, m.get("_source", "?")))
            if interactive:
                self._prompt_update(m)
            return
        self._update_manifest = None
        self._set_update_btn("↓  已是最新")
        QTimer.singleShot(2500, lambda: self._set_update_btn("↓  检查更新"))
        self.log("UPDATE :: 已是最新（本地 v%s，远端 v%s）" % (APP_VERSION, remote))
        if interactive:
            HackerDialog(self, "检查更新",
                         "当前已是最新版本 v%s。\n\n清单来源：\n%s"
                         % (APP_VERSION, m.get("_source", "")), ["OK"]).exec()

    def _prompt_update(self, m):
        remote = m.get("version")
        size = m.get("size") or 0
        notes = (m.get("notes") or "").strip()
        lines = ["发现新版本：v%s（当前 v%s）" % (remote, APP_VERSION)]
        try:
            lines.append("体积：%s" % (human_size(int(size)) if size else "未知"))
        except Exception:
            lines.append("体积：未知")
        if notes:
            lines += ["", "更新说明：", notes]
        lines += ["", "下载后会自动校验 SHA256，再替换当前 exe 并重启启动器。",
                  "旧版会备份为 <当前exe>.old，替换失败自动回滚。"]
        dlg = HackerDialog(self, "发现新版本 v%s" % remote, "\n".join(lines),
                           ["立即更新", "稍后"], default_index=0)
        dlg.exec()
        if dlg.result_index == 0:
            self._download_update(m)

    def _download_update(self, m):
        url = (m.get("url") or "").strip()
        if not url:
            HackerDialog(self, "无法自动更新",
                         "版本清单里没有下载地址。\n\n请手动到下面页面下载最新版：\n%s"
                         % UPDATE_PAGE, ["OK"]).exec()
            return
        exe = launcher_exe_path()
        if exe is None:
            HackerDialog(self, "无法自动更新",
                         "当前是源码运行模式，没有可替换的 exe。\n\n"
                         "请到下面页面下载打包版：\n%s" % UPDATE_PAGE, ["OK"]).exec()
            return
        self._upd_downloading = True
        self._set_update_btn("↓  0%", True, False, busy=True)
        dest = (Path(tempfile.gettempdir()) / "dayz_launcher_update"
                / ("launcher_%s.exe" % str(m.get("version") or "new").replace(".", "_")))
        w = UpdateDownloadWorker(url, dest, m.get("sha256") or "")
        self._dl_worker = w
        w.progress.connect(self._on_dl_progress)
        w.done.connect(self._on_dl_done)
        self.log("UPDATE :: 开始下载 v%s → %s" % (m.get("version"), dest))
        w.start()

    def _on_dl_progress(self, got, total):
        if total:
            self._set_update_btn("↓  %d%%" % int(got * 100 / total), True, False, busy=True)
            self.btn_update.setToolTip("正在下载新版本…\n%s / %s"
                                       % (human_size(got), human_size(total)))
        else:
            self._set_update_btn("↓  %s" % human_size(got), True, False, busy=True)

    def _on_dl_done(self, ok, payload):
        self._upd_downloading = False
        if not ok:
            self._set_update_btn("↓  下载失败", True)
            self.btn_update.setToolTip("自动更新失败，可手动下载")
            self.log("UPDATE :: 下载失败（%s）" % payload)
            HackerDialog(self, "下载失败",
                         "自动下载没有成功：\n\n%s\n\n"
                         "可以到下面页面手动下载，覆盖原 exe 即可：\n%s"
                         % (payload, UPDATE_PAGE), ["OK"]).exec()
            return
        exe = launcher_exe_path()
        remote = (self._update_manifest or {}).get("version", "")
        dlg = HackerDialog(
            self, "下载完成",
            "新版本已下载并通过 SHA256 校验：\n%s\n\n"
            "现在替换并重启启动器？\n\n"
            "· 当前 exe 会备份成 %s.old\n"
            "· 替换失败会自动回滚到旧版" % (payload, exe.name),
            ["立即重启", "稍后"], default_index=0)
        dlg.exec()
        if dlg.result_index != 0:
            self._set_update_btn("↓  v%s 可用" % remote, True)
            return
        try:
            install_update(payload, exe)
        except Exception as e:
            self.log("UPDATE :: 启动替换脚本失败（%s）" % e)
            HackerDialog(self, "替换失败",
                         "没能启动更新脚本：\n%s\n\n请手动用下面这个文件覆盖当前 exe：\n%s"
                         % (e, payload), ["OK"]).exec()
            return
        self.log("UPDATE :: 已启动替换脚本，主程序即将退出")
        QTimer.singleShot(600, QApplication.instance().quit)

    def _build_rail(self):
        """左栏 196px：三个竖排按钮 + 服务器状态（IP/端口可编辑）。"""
        rail = QWidget()
        rail.setFixedWidth(196)
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        specs = (
            ("▶  启动服务端", None, self.start_server),
            ("▶  启动客户端", "primary", self.start_client),
            ("■  关闭服务端", "danger", self.stop_server),
        )
        self.rail_buttons = []
        for text, variant, slot in specs:
            b = NotchButton(text)
            b.setObjectName("railBtn")
            b.setFixedHeight(48)
            if variant:
                b.setProperty("variant", variant)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            lay.addWidget(b)
            self.rail_buttons.append(b)
        # 缺客户端/服务端程序时，对应启动按钮置灰（刷新环境后自动恢复）
        self.btn_start_server = self.rail_buttons[0]
        self.btn_start_client = self.rail_buttons[1]
        self.btn_stop_server = self.rail_buttons[2]

        st = Panel("服务器状态", "")
        st.body.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.dot = RingSpinner(size=14, thickness=2.0, color="#7b8399", track="#242a36")
        self.dot.setSpinning(False)
        self.state_text = QLabel("已停止")
        self.state_text.setObjectName("statValue")
        head.addWidget(self.dot)
        head.addWidget(self.state_text)
        head.addStretch(1)
        st.body.addLayout(head)

        self.status_labels = {}
        self.status_labels["env"] = self._stat_row(st.body, "环境", key="env")
        self.status_labels["env"].setWordWrap(False)      # 单行，避免折行顶乱行高
        self.status_labels["env"].setToolTip(
            "检查整合包根目录下的 DayZ / DayZServer 是否齐全。\n"
            "缺目录时：启动按钮会拒绝执行；模组列表按磁盘实况同步（文件夹没了就移出）。\n"
            "点顶部标题栏「⟳ 刷新环境」可随时重新体检。")
        self.status_labels["map"] = self._stat_row(st.body, "当前地图", key="map")
        self.status_labels["map"].setWordWrap(False)      # 单行省略，避免折行顶乱行高
        self.status_labels["mods"] = self._stat_row(st.body, "模组配置", key="mods")
        self.status_labels["mods"].setWordWrap(False)   # 单行省略，避免折行把下面的按钮挤出面板
        self.status_labels["mount"] = self._stat_row(st.body, "挂载模组", key="mount")
        self.status_labels["mount"].setWordWrap(False)
        self.status_labels["mount"].setToolTip(
            "已挂载的条目数（客户端 / 服务端）。\n"
            "黄色 = 有条目只在某一端存在（另一端缺这个文件夹）。")
        self.ip_edit = self._stat_row(st.body, "IP", editable=True, width=132, key="ip")
        self.port_edit = self._stat_row(st.body, "端口", editable=True, width=70, key="port")
        # LAN 服务器列表（客户端模式专属）：只列服务器名称，双击直接直连进服
        lan_box = QWidget()
        lb = QVBoxLayout(lan_box)
        lb.setContentsMargins(0, 2, 0, 0)
        lb.setSpacing(4)
        lan_head = QHBoxLayout()
        lan_head.setSpacing(6)
        lk = QLabel("LAN 服务器")
        lk.setObjectName("statLabel")
        lk.setMinimumWidth(52)
        lan_head.addWidget(lk)
        lan_head.addStretch(1)
        self.btn_lan_refresh = SpinnerButton("⟳ 刷新", spin_size=10, spin_x=-1, busy_text="")
        self.btn_lan_refresh.setObjectName("panelMini")
        self.btn_lan_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lan_refresh.setToolTip(
            "刷新局域网里的 DayZ 服务器（自动发现，无需手动填 IP）。\n"
            "双击列表里的服务器 = 直接启动客户端直连进服。")
        self.btn_lan_refresh.clicked.connect(self.on_lan_scan_clicked)
        lan_head.addWidget(self.btn_lan_refresh)
        self.lan_list = EmptyHintList("点「⟳ 刷新」搜索局域网 DayZ 服务器\n双击服务器名直接进服")
        self.lan_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.lan_list.setToolTip("双击 = 直接启动客户端直连进服；单击选中后点「▶ 启动客户端」同样进服。")
        self.lan_list.itemDoubleClicked.connect(self._on_lan_item_double)
        self.lan_list.currentItemChanged.connect(self._on_lan_item_changed)
        lb.addLayout(lan_head)
        lb.addWidget(self.lan_list, 1)
        st.body.addWidget(lan_box)
        self._status_row_widgets["lan_box"] = lan_box
        # 运行状态行（服务端模式专属）：右侧带 ⟳ 刷新本机状态
        run_row = QWidget()
        rh = QHBoxLayout(run_row)
        rh.setContentsMargins(0, 0, 0, 0)
        rh.setSpacing(6)
        rk = QLabel("运行状态")
        rk.setObjectName("statLabel")
        rk.setMinimumWidth(52)
        rh.addWidget(rk)
        self.run_value = QLabel("--")
        self.run_value.setObjectName("statValue")
        self.run_value.setWordWrap(True)
        rh.addWidget(self.run_value, 1)
        self.btn_lan_scan = SpinnerButton("⟳", spin_size=10, spin_x=-1, busy_text="")
        self.btn_lan_scan.setObjectName("panelMini")
        self.btn_lan_scan.setFixedSize(22, 20)
        self.btn_lan_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lan_scan.setToolTip("刷新本机服务端运行状态。")
        self.btn_lan_scan.clicked.connect(self.on_lan_scan_clicked)
        rh.addWidget(self.btn_lan_scan)
        st.body.addWidget(run_row)
        self._status_row_widgets["run_row"] = run_row
        self.status_labels["run"] = self.run_value
        self.status_labels["ready"] = self._stat_row(st.body, "服务端就绪", key="ready")
        self.status_labels["ready"].setToolTip(
            "服务端把世界加载完、允许玩家连接时显示「可以启动客户端」。\n"
            "判定依据：本次运行的 RPT 出现 Init sequence finished / [IdleMode] Entering IN；\n"
            "若出现 Mission script has no main function 则判定为启动失败。")
        st.body.addStretch(1)
        lay.addWidget(st, 1)
        return rail

    def _stat_row(self, parent_layout, label, editable=False, width=None, key=None):
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        k = QLabel(label)
        k.setObjectName("statLabel")
        k.setMinimumWidth(52)
        h.addWidget(k)
        if key:
            self._status_row_widgets[key] = row
        if editable:
            h.addStretch(1)
            v = QLineEdit()
            v.setObjectName("statEdit")
            if width:
                v.setFixedWidth(width)
            h.addWidget(v)
            parent_layout.addWidget(row)
            return v
        # 只读值占满剩余宽度（原先与 addStretch 平分，导致 A_Profiles 被折成两行）
        v = QLabel("--")
        v.setObjectName("statValue")
        v.setWordWrap(True)
        h.addWidget(v, 1)
        parent_layout.addWidget(row)
        return v

    def _build_func_rail(self):
        rail = QWidget()
        rail.setFixedWidth(184)
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        # 客户端模式开关已搬到顶部标题栏，这里只留功能列表
        p = Panel("服务器功能", "")
        self.func_list = FuncTree()
        # 模组管理 = 独立功能；其余按「服务器设置 / 地图文件配置 / 模组配置」三个分类折叠
        self.func_list.addPage("模组管理", 0)
        g_server = self.func_list.addGroup("服务器设置")
        self.func_list.addPage("CFG设置", 2, g_server)
        self.func_list.addPage("玩家信息", 3, g_server)
        self.func_list.addPage("日志管理", 5, g_server)
        g_map = self.func_list.addGroup("地图文件配置")
        self.func_list.addPage("存档管理", 4, g_map)
        self.func_list.addPage("经济参数", 7, g_map)
        g_mod = self.func_list.addGroup("模组配置")
        self.func_list.addPage("VPP管理", 1, g_mod)
        self.func_list.addPage("丧尸难度", 6, g_mod)
        self.func_list.addPage("钓鱼难度", 8, g_mod)
        self.func_list.addPage("Terje 设置", 9, g_mod)
        self.func_list.expandAllGroups()
        self.func_list.setCurrentRow(0)
        self.func_list.rowChanged.connect(self._on_func_changed)
        p.body.addWidget(self.func_list, 1)
        lay.addWidget(p, 1)
        # 恢复上次的客户端模式时也已经按模式置灰过一遍；这里再按当前状态兜底
        QTimer.singleShot(0, self._sync_func_rail)
        return rail

    # ---------- 客户端模式（局域网联机） ----------
    def on_client_mode(self, checked):
        """切换客户端模式：本机不开服，只连局域网里的服务器。"""
        self.client_mode = bool(checked)
        self.chk_client_mode.setText("[√]  客户端模式" if checked else "[ ]  客户端模式")
        self.cfg["client_mode"] = self.client_mode
        self.save_config(quiet=True)
        self._sync_server_buttons()
        self._sync_func_rail()
        self._sync_status_visibility()
        if checked:
            self.log("MODE :: 已切到「客户端模式」——本机不启动服务端，只连局域网服务器。")
            # 已填 IP 直接查；没填则自动发现（不用手动填 IP）
            QTimer.singleShot(300, self.auto_discover_server)
        else:
            self.log("MODE :: 已切回「服务端模式」——本机负责开服，客户端连本机。")
        # 模式切换后两端语义变了：列表标记 / 服务端模组按钮 / 环境行都要跟着重算
        try:
            self.sync_mod_lists()
            self._update_env_row()
        except Exception as e:
            self.log("WARN :: 切换模式后刷新列表失败：%s" % e)
        self.update_status()

    def _sync_func_rail(self):
        """客户端模式：左侧功能表只留「模组管理 / 玩家信息 / 日志管理」，服务端专属项置灰。

        这几项改的都是**开服那台机器**上的东西（serverDZ.cfg / profiles / mpmissions），
        客户端机器上根本没有，点了只会报错或改出无意义的空文件，所以直接禁用 + 写清原因。
        """
        lst = getattr(self, "func_list", None)
        if lst is None:
            return
        srv_on = not getattr(self, "client_mode", False)
        # 索引：0 模组管理 / 1 VPP管理 / 2 CFG设置 / 3 玩家信息 / 4 存档管理 / 5 日志管理 / 6 丧尸难度 / 7 经济参数 / 8 钓鱼难度 / 9 Terje 设置
        allow_client = (0, 3, 5)
        server_tip = {
            1: ("VPP 凭证明文写在服务端 <profiles>/VPPAdminTools 下",
                "客户端模式不可用：VPP 管理要改服务端的 profiles\\VPPAdminTools 凭证。"),
            2: ("serverDZ.cfg 位于服务端目录",
                "客户端模式不可用：CFG 设置改的是服务端的 serverDZ.cfg。"),
            4: ("世界存档位于服务端 <地图>/storage_* 目录",
                "客户端模式不可用：存档管理操作的是服务端的世界存档。"),
            6: ("丧尸难度写进服务端的模组配置文件夹",
                "客户端模式不可用：丧尸难度配置在服务端的模组配置文件里。"),
            7: ("中央经济参数位于服务端 <地图>/db/globals.xml",
                "客户端模式不可用：经济参数改的是服务端地图目录里的 db/globals.xml。"),
            8: ("钓鱼配置写进服务端的模组配置文件夹",
                "客户端模式不可用：钓鱼难度配置在服务端的模组配置文件里。"),
            9: ("Terje 三档设置写进服务端 <profiles>/TerjeSettings",
                "客户端模式不可用：Terje 设置改的是服务端的 Core / Skills / Medicine.cfg。"),
        }
        for i in range(lst.count()):
            it = lst.item(i)
            ok = srv_on or i in allow_client
            flags = it.flags()
            if ok:
                flags |= Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                it.setForeground(0, QBrush(QColor("#c9d0de")))   # 恢复子项白灰（分类项不在此循环）
            else:
                flags &= ~(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                it.setForeground(0, QBrush(QColor("#3b4250")))
            it.setFlags(flags)
            if i in server_tip:
                it.setToolTip(0, server_tip[i][0] if srv_on else server_tip[i][1])
        self._sync_func_rail_tail()

    def _sync_func_rail_tail(self):
        """当前停留的页若被禁用，自动跳回「模组管理」，避免停在灰掉的空页上。"""
        lst = getattr(self, "func_list", None)
        if lst is None:
            return
        cur = lst.currentRow()
        if cur < 0:
            return
        it = lst.item(cur)
        if it is not None and not (it.flags() & Qt.ItemFlag.ItemIsEnabled):
            lst.setCurrentRow(0)

    def _sync_server_buttons(self):
        """按「程序是否存在 + 是否客户端模式」统一设置三个主按钮的可用状态。"""
        srv_ok = SERVER_EXE.is_file()
        cli_ok = CLIENT_EXE.is_file()
        b1 = getattr(self, "btn_start_server", None)
        b2 = getattr(self, "btn_start_client", None)
        b3 = getattr(self, "btn_stop_server", None)
        if b1 is not None:
            b1.setEnabled(srv_ok and not self.client_mode)
            if self.client_mode:
                b1.setToolTip("客户端模式下不启动服务端（本机只当客户端）。\n"
                              "点顶部标题栏「客户端模式」取消勾选即可开服。")
            else:
                b1.setToolTip("" if srv_ok else
                              "服务端程序不存在：\n%s\n\n把 DayZServer 目录放回根目录后点「⟳ 刷新环境」"
                              % SERVER_EXE)
        if b3 is not None:
            b3.setEnabled(not self.client_mode)
            b3.setToolTip("客户端模式下本机没有服务端进程。" if self.client_mode
                          else "结束 DayZServer_x64.exe 进程树")
        if b2 is not None:
            b2.setEnabled(cli_ok)
            b2.setToolTip("" if cli_ok else
                          "客户端程序不存在：\n%s\n\n把 DayZ 目录放回根目录后点「⟳ 刷新环境」"
                          % CLIENT_EXE)
        self._sync_mod_box_buttons()

    def _sync_mod_box_buttons(self):
        """客户端模式：把「服务端模组」那组按钮置灰（本机没有服务端）。"""
        boxes = getattr(self, "_mod_box_buttons", None) or {}
        pair = boxes.get("server_mods")
        if not pair:
            return
        on = not getattr(self, "client_mode", False)
        on_tips = (
            "选择一个装着 @ 模组的文件夹 → 为其中每个模组在服务端建立目录链接。\n"
            "不复制文件，瞬间完成。",
            "解除选中模组在服务端的目录链接，并从列表移除（实体文件保留在「模组」文件夹）。",
        )
        off_tip = ("当前是客户端模式：本机没有服务端，不操作服务端模组。\n"
                   "模组只需在「模组」栏链接进 DayZ 目录即可进服。")
        for i, btn in enumerate(pair):
            if btn.isEnabled() != on:
                btn.setEnabled(on)
            btn.setToolTip(on_tips[i] if on and i < len(on_tips) else off_tip)
        # 标题旁说明也换掉，免得写着「双端共享」却只在客户端建链接
        panels = getattr(self, "_mod_box_panels", None) or {}
        texts = {
            "mods": ("链接=双端共享一份实体 / 删除=只拆链接（双端 -mod）",
                     "客户端模式：链接只建在本机 DayZ"),
            "server_mods": ("链接=双端共享一份实体 / 删除=只拆链接（仅 -serverMod）",
                            "客户端模式：本机不管理服务端模组"),
        }
        for k, (on_txt, off_txt) in texts.items():
            panel = panels.get(k)
            if panel is not None:
                panel.hint.setText(on_txt if on else off_txt)

    def _client_mode_state(self):
        """客户端模式下的顶部状态点文案 / 就绪文案（由互联查询结果驱动）。"""
        st = getattr(self, "_client_server_status", None)
        if st is None:
            return ("未连接服务器", "--", "#7b8399")
        v = st.get("verdict")
        if v == "ready":
            return ("服务器就绪 · 可进服", "可以启动客户端", "#3fbf8f")
        if v == "loading":
            return ("服务器加载中", "加载世界…", "#ffd24d")
        if v in ("failed", "corrupt"):
            return ("服务器启动失败", "启动失败", "#e5484d")
        if v == "stopped":
            return ("服务器未启动", "--", "#ffd24d")
        return ("未连接服务器", "--", "#7b8399")

    def _sync_status_visibility(self):
        """按客户端/服务端模式切换「服务器状态」面板里各行的显隐。"""
        cm = self.client_mode
        # 服务端模式专属行
        for k in ("map", "mods", "run_row", "ready"):
            w = self._status_row_widgets.get(k)
            if w is not None:
                w.setVisible(not cm)
        # 客户端模式专属行
        for k in ("ip", "port", "lan_box"):
            w = self._status_row_widgets.get(k)
            if w is not None:
                w.setVisible(cm)
        # 共用行（env / mount）始终显示

    def _on_lan_item_changed(self, cur, _prev):
        """LAN 表选中一行 → 自动填 IP / 端口并更新就绪状态。"""
        if cur is None:
            return
        d = cur.data(Qt.ItemDataRole.UserRole)
        if not isinstance(d, dict):
            return
        info = d.get("info") or {}
        self.ip_edit.setText(d.get("ip", ""))
        if info.get("game_port"):
            self.port_edit.setText(str(info.get("game_port")))
        self._client_server_status = info
        self.update_status()

    def _on_lan_item_double(self, item):
        """LAN 表双击 → 直接启动客户端，-connect 直连进服（不再进游戏手动选 LAN）。"""
        d = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(d, dict):
            return
        info = d.get("info") or {}
        self.ip_edit.setText(d.get("ip", ""))
        if info.get("game_port"):
            self.port_edit.setText(str(info.get("game_port")))
        self._client_server_status = info
        self.log("LAN :: 双击「%s」→ 直连 %s:%s 启动客户端。"
                 % (info.get("hostname", "服务器"), d.get("ip", ""), info.get("game_port", "")))
        self.update_status()
        self.start_client()

    # ---------- 局域网服务器扫描 ----------
    def _lan_ports(self):
        """要探测的 UDP 端口：游戏端口 + 常见的 Steam 查询端口。"""
        try:
            base = int(self.port_edit.text().strip() or 2302)
        except ValueError:
            base = 2302
        if not (1 <= base <= 65535):
            base = 2302
        out = []
        for p in (base + 1, base, 2303, 2302, 2304, 27016, 27015):
            if 1 <= p <= 65535 and p not in out:
                out.append(p)
        return out

    def _lan_hosts(self):
        """扫描目标：本机所在 /24 全段 + ARP 表里出现过的地址（去重、跳过本机）。"""
        mine = set(local_ipv4_list())
        hosts, seen = [], set()

        def add(ip):
            if ip in seen or ip in mine:
                return
            parts = ip.split(".")
            if len(parts) != 4 or any(not x.isdigit() or not 0 <= int(x) <= 255 for x in parts):
                return
            seen.add(ip)
            hosts.append(ip)

        for ip in mine:
            if not re.match(r"^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)", ip):
                continue
            pre = ip.rsplit(".", 1)[0]
            for n in range(1, 255):
                add("%s.%d" % (pre, n))
        for ip in arp_ipv4_list():
            add(ip)
        return hosts

    def _guess_game_port(self, qport):
        """查询端口 → 游戏端口（DayZ 默认 2302，查询端口通常是游戏端口+1）。"""
        try:
            base = int(self.port_edit.text().strip() or 2302)
        except ValueError:
            base = 2302
        if qport in (27015, 27016):
            return base
        if qport in (2303, 2304, 2305):
            return 2302
        if qport > 1:
            return qport - 1
        return base

    # ---------- 局域网互联：服务端监听 + 客户端验证 ----------
    VERDICT_TXT = {
        "ready":    "✅ 服务器已就绪，可以启动客户端",
        "loading":  "⏳ 服务器世界加载中，请稍候…",
        "failed":   "❌ 任务脚本异常，无法进服",
        "corrupt":  "❌ 存档与模组不匹配，无法进服",
        "stopped":  "⚠ 服务端启动器在线，但服务器未启动",
        "client":   "ℹ 对方是客户端机，不是服务器",
    }

    def _start_lan_interop(self):
        """启动局域网互联监听：本机作为服务端时，应答客户端启动器的就绪查询。"""
        try:
            if self._lan_interop is None:
                self._lan_interop = LanInteropServer(
                    lambda: self._lan_status_cache, LAN_INTEROP_PORT, self)
                self._lan_interop.start()
        except Exception as e:
            self.log("INTEROP :: 互联监听启动失败：%s" % e)

    def _build_lan_status(self):
        """构造局域网互联状态快照：BM_RESP|<verdict>|<hostname>|<ip>|<game_port>|<map>|<maxplayers>"""
        if self.client_mode:
            verdict, hostname = "client", "客户端机"
        else:
            running = self.server_proc is not None and self.server_proc.poll() is None
            hostname = self._server_hostname()
            verdict = self._probe_ready() if running else "stopped"
        ip = (local_ipv4_list() or ["127.0.0.1"])[0]
        port = self.port_edit.text().strip() or "2302"
        mission = self.mission_combo.currentText().strip() or "dayzOffline.chernarusplus"
        maxp = self._server_maxplayers()
        return "%s%s|%s|%s|%s|%s|%s" % (LAN_RESP_PREFIX, verdict, hostname, ip, port, mission, maxp)

    def _server_hostname(self):
        try:
            txt = SERVER_CFG.read_text(encoding="utf-8-sig", errors="ignore")
            m = re.search(r'hostname\s*=\s*"([^"]*)"', txt)
            if m:
                return m.group(1)
        except Exception:
            pass
        return "DayZ 服务器"

    def _server_maxplayers(self):
        try:
            txt = SERVER_CFG.read_text(encoding="utf-8-sig", errors="ignore")
            m = re.search(r'maxPlayers\s*=\s*(\d+)', txt)
            if m:
                return m.group(1)
        except Exception:
            pass
        return "0"

    def on_lan_scan_clicked(self):
        """⟳ 按钮：客户端模式=自动发现局域网服务端启动器；服务端模式=刷新本机状态。"""
        if self.client_mode:
            self.auto_discover_server()
        else:
            self.update_status()
            self.log("STATUS :: 已刷新本机服务端运行状态。")

    def auto_discover_server(self):
        """客户端模式：自动发现局域网服务端启动器，无需手动填 IP。
        已填 IP 时优先直接查那个 IP（更快），否则广播 + 网段扫描发现。"""
        ip = self.ip_edit.text().strip()
        if ip and ip not in ("127.0.0.1", "localhost"):
            self.verify_connection()
            return
        if getattr(self, "_discovering", False) or getattr(self, "_verifying", False):
            self.log("QUERY :: 上一次查询/发现还在跑，稍等。")
            return
        self._discovering = True
        self.btn_lan_refresh.setBusy(True, "#35c2d4", switch_text=True)
        if hasattr(self, "lan_list"):
            self.lan_list.setEmptyHint("正在搜索局域网 DayZ 服务器…")
        self.log("QUERY :: 自动发现局域网服务端启动器（广播 + 网段扫描）…")
        self._discover_worker = LanDiscoverWorker(self)
        self._discover_worker.done.connect(self._on_discover_done)
        self._discover_worker.start()

    def _on_discover_done(self, servers):
        self._discovering = False
        self._discover_worker = None
        self.btn_lan_refresh.setBusy(False, switch_text=True)
        self.lan_list.clear()
        if not servers:
            self.lan_list.setEmptyHint(
                "没搜到服务器\n\n确认：①两台机同一网段\n②服务端那台已开本启动器\n③防火墙放行 UDP 2305\n\n点「⟳ 刷新」重试")
            self._client_server_status = None
            self.log("QUERY :: ❌ 没发现局域网服务端启动器。")
            self.log("QUERY ::   确认：①两台机同一网段 ②服务端那台已开本启动器 ③防火墙放行 UDP 2305。")
            self.update_status()
            return
        for d in servers:
            info = d["info"]
            self.log("QUERY :: 发现服务端 %s（%s · 状态 %s · 地图 %s · 上限 %s 人）"
                     % (d["ip"], info.get("hostname", ""), info.get("verdict", ""),
                        info.get("map", ""), info.get("maxplayers", "")))
            it = QListWidgetItem(info.get("hostname") or d["ip"])
            it.setData(Qt.ItemDataRole.UserRole, d)
            it.setToolTip("%s\n%s:%s · %s · 地图 %s · 上限 %s 人\n双击直接进服" % (
                info.get("hostname", ""), d["ip"], info.get("game_port", ""),
                self.VERDICT_TXT.get(info.get("verdict", ""), "状态未知"),
                info.get("map", ""), info.get("maxplayers", "")))
            self.lan_list.addItem(it)
        # 自动选中第一台（ready 优先，已在 lan_discover_servers 里排好序），触发填 IP/端口
        self.lan_list.setCurrentRow(0)
        self.log("QUERY :: 找到 %d 台服务器，已自动选中第一台，双击可直接进服。" % len(servers))
        self.update_status()

    def verify_connection(self):
        """客户端模式：向服务端启动器发互联查询，更新运行状态与客户端就绪。"""
        ip = self.ip_edit.text().strip()
        try:
            port = int(self.port_edit.text().strip() or 2302)
        except ValueError:
            port = 2302
        if not ip or ip in ("127.0.0.1", "localhost"):
            self.auto_discover_server()
            return
        if getattr(self, "_verifying", False):
            self.log("QUERY :: 上一次查询还在跑，稍等。")
            return
        self._verifying = True
        self.btn_lan_refresh.setBusy(True, "#35c2d4", switch_text=True)
        self.log("QUERY :: 向 %s 的服务端启动器发互联查询…" % ip)
        self._verify_worker = VerifyWorker(ip, port, self)
        self._verify_worker.done.connect(self._on_verify_done)
        self._verify_worker.start()

    def _on_verify_done(self, result):
        self._verifying = False
        self.btn_lan_refresh.setBusy(False, switch_text=True)
        if result.get("source") == "interop":
            info = result["info"]
            self._client_server_status = info
            verdict = info.get("verdict", "stopped")
            txt = self.VERDICT_TXT.get(verdict, "状态未知：%s" % verdict)
            self.log("QUERY :: %s（服务器「%s」· %s:%s · 地图 %s · 上限 %s 人）"
                     % (txt, info.get("hostname", ""), info.get("ip", ""),
                        info.get("game_port", ""), info.get("map", ""), info.get("maxplayers", "")))
            if verdict == "ready":
                self.log("QUERY :: ✅ 服务器就绪，可直接双击 LAN 列表进服，或点「启动客户端」直连。")
        else:
            st = result.get("status")
            detail = result.get("detail", "")
            self.log("QUERY :: %s" % detail)
            if st == "online":
                self._client_server_status = {"verdict": "ready", "hostname": "服务器",
                                              "ip": self.ip_edit.text().strip(),
                                              "game_port": self.port_edit.text().strip(),
                                              "map": "", "maxplayers": "0"}
                self.log("QUERY :: ✅ 服务器在线，可双击 LAN 列表进服，或点「启动客户端」直连。")
            elif st == "host_up_no_port":
                self._client_server_status = {"verdict": "stopped", "hostname": "", "ip": "",
                                              "game_port": "", "map": "", "maxplayers": "0"}
                self.log("QUERY :: ⚠ 主机在线但端口未开（互联服务没跑，或服务器没启动）。")
            else:
                self._client_server_status = None
                self.log("QUERY :: ❌ 主机离线/不可达，也没连上互联服务。")
        self.update_status()

    def scan_lan_servers(self):
        """点 ⟳：后台扫局域网，结果写进「局域网」下拉框。"""
        if getattr(self, "_lan_scanning", False):
            self.log("LAN :: 上一次扫描还在跑，稍等。")
            return
        hosts = self._lan_hosts()
        ports = self._lan_ports()
        try:
            game_port = int(self.port_edit.text().strip() or 2302)
        except ValueError:
            game_port = 2302
        if not hosts:
            self._warn_dark("没有可扫的网段",
                            "没找到本机的局域网 IPv4 地址（只看到 127.0.0.1）。\n\n"
                            "请确认网线/WiFi 已连上局域网，或直接手动填服务器 IP。")
            self.log("LAN :: 未找到本机局域网 IP，扫描取消。")
            return
        self._lan_scanning = True
        self.btn_lan_scan.setEnabled(False)
        self.btn_lan_scan.setBusy(True, "#35c2d4", switch_text=True)
        self.lan_combo.setEnabled(False)
        self.log("LAN :: 开始扫描 %d 个地址 × %d 个端口（%s）…"
                 % (len(hosts), len(ports), ",".join(str(p) for p in ports)))
        self._lan_worker = LanScanWorker(hosts, ports, self, game_port=game_port)
        self._lan_worker.progress.connect(self.log)
        self._lan_worker.done.connect(self._on_lan_scan_done)
        self._lan_worker.start()

    def _on_lan_scan_done(self, servers, err):
        self._lan_scanning = False
        self._lan_worker = None
        self.btn_lan_scan.setEnabled(True)
        self.btn_lan_scan.setBusy(False, switch_text=True)
        self.lan_combo.setEnabled(True)
        self.lan_combo.blockSignals(True)
        self.lan_combo.clear()
        if not servers:
            self.lan_combo.addItem("未发现（检查防火墙/端口）", None)
            self.lan_combo.blockSignals(False)
            self.log("LAN :: 扫描结束，未发现 DayZ 服务器%s。"
                     % ("（%s）" % err if err else ""))
            self.log("LAN :: 可手动填服务器 IP；服务端那边要放行 UDP 2302 与查询端口（通常 2303）。")
            self.update_status()
            return
        for s in servers:
            if s.get("probe_only"):
                gp = s["game_port"]            # 已是游戏端口本身，勿再走「查询端口→游戏端口」映射
                s["name"] = "DayZ 服务器（端口 %d 开放）" % gp
            else:
                gp = self._guess_game_port(s["qport"])
                s["game_port"] = gp
            self.lan_combo.addItem("%s · %s:%d" % (s["name"], s["ip"], gp), s)
        self.lan_combo.setCurrentIndex(0)
        self.lan_combo.blockSignals(False)
        self.log("LAN :: 扫描结束，发现 %d 台：" % len(servers))
        for s in servers:
            tag = "端口探测" if s.get("probe_only") else "A2S"
            self.log("LAN ::   %s · %s:%d（%s，%d/%d 人，地图 %s）"
                     % (s["name"], s["ip"], s["game_port"], tag,
                        s["players"], s["maxplayers"], s["map"] or "?"))
        # 自动选中第一台：省一次点击，选中即写回 IP/端口
        self.lan_combo.setCurrentIndex(0)
        self._lan_select()
        if not self.client_mode:
            self.log("LAN :: 提示：连别人的服务器建议勾上标题栏「客户端模式」，本机就不必再开服。")

    def _lan_select(self):
        d = self.lan_combo.currentData() if hasattr(self, "lan_combo") else None
        if not isinstance(d, dict):
            return
        self.ip_edit.setText(d["ip"])
        self.port_edit.setText(str(d["game_port"]))
        self.log("LAN :: 已锁定 %s → -connect=%s -port=%d（%d/%d 人，地图 %s）"
                 % (d["name"], d["ip"], d["game_port"],
                    d["players"], d["maxplayers"], d["map"] or "?"))
        self.save_config(quiet=True)
        self.update_status()

    def _build_mods_view(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        left = QVBoxLayout()
        left.setSpacing(8)
        self.mods_list = self.make_list_box("模组", "链接=双端共享一份实体 / 删除=只拆链接（双端 -mod）", left, "mods")
        right = QVBoxLayout()
        right.setSpacing(8)
        self.server_mods_list = self.make_list_box("服务端模组", "链接=双端共享一份实体 / 删除=只拆链接（仅 -serverMod）", right, "server_mods")
        lay.addLayout(left, 1)
        lay.addLayout(right, 1)
        return w

    def _build_cfg_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        # 工具行固定 30px：与旧版一致，模式切换 + 状态 + 保存
        tools = QWidget()
        tools.setFixedHeight(30)
        h = QHBoxLayout(tools)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.cfg_modes = QButtonGroup(self)
        self.cfg_modes.setExclusive(True)
        self.btn_doc = QPushButton("文档模式")
        self.btn_visual = QPushButton("可视化模式")
        self.btn_mapmode = QPushButton("更换地图")
        for i, b in enumerate((self.btn_doc, self.btn_visual, self.btn_mapmode)):
            b.setObjectName("subTab")
            b.setCheckable(True)
            self.cfg_modes.addButton(b, i)
            h.addWidget(b)
        self.btn_doc.setChecked(True)
        self.cfg_modes.idClicked.connect(self._on_cfg_mode)
        h.addStretch(1)
        self.cfg_state = QLabel("○ 未修改")
        self.cfg_state.setObjectName("docState")
        h.addWidget(self.cfg_state)
        b_save = QPushButton("保存")
        b_save.setObjectName("primary")
        b_save.setFixedWidth(70)
        b_save.setToolTip("把可视化改动写入 serverDZ.cfg（自动留 .bak 备份）")
        b_save.clicked.connect(self.save_cfg_visual)
        h.addWidget(b_save)
        lay.addWidget(tools)

        self.cfg_stack = QStackedWidget()
        doc = QWidget()
        dv = QVBoxLayout(doc)
        dv.setContentsMargins(0, 0, 0, 0)
        self.cfg_doc_view = QTextEdit()
        self.cfg_doc_view.setObjectName("docView")
        self.cfg_doc_view.setReadOnly(True)
        dv.addWidget(self.cfg_doc_view, 1)
        self.cfg_stack.addWidget(doc)

        vis = QWidget()
        vv = QVBoxLayout(vis)
        vv.setContentsMargins(0, 0, 0, 0)
        vv.setSpacing(7)
        self.cfg_search = QLineEdit()
        self.cfg_search.setObjectName("cfgSearch")
        self.cfg_search.setPlaceholderText("搜索配置项：中文名 / 键名（如 玩家、maxPlayers）")
        self.cfg_search.setFixedHeight(28)
        self.cfg_search.setClearButtonEnabled(True)
        self.cfg_search.textChanged.connect(self._filter_cfg_visual)
        vv.addWidget(self.cfg_search)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setObjectName("cfgHolder")
        holder.setAttribute(Qt.WA_StyledBackground, True)   # 让 QSS 的底色真的画出来
        # 整页一张表：中文名 / 键名 / 值 / 单位 四列跨组共用，
        # 列宽由内容最宽者决定（QGridLayout），窄窗口里靠 ElideLabel 省略而不是硬裁切
        self.cfg_grid = QGridLayout(holder)
        self.cfg_grid.setContentsMargins(2, 2, 10, 8)
        self.cfg_grid.setHorizontalSpacing(12)
        self.cfg_grid.setVerticalSpacing(0)
        scroll.setWidget(holder)
        vv.addWidget(scroll, 1)
        self.cfg_stack.addWidget(vis)
        # 2 更换地图（作为 CFG 页内的子页，不再单独占功能列表项）
        self.cfg_stack.addWidget(self._build_map_page())
        lay.addWidget(self.cfg_stack, 1)

        # 附加操作（备份/启动器配置说明）放到底部小工具行
        foot = QHBoxLayout()
        foot.setSpacing(6)
        b_reload = QPushButton("[↻] 重新载入 CFG")
        b_reload.clicked.connect(lambda: self.reload_cfg_doc())
        b_backup = QPushButton("[▣] 备份 CFG")
        b_backup.clicked.connect(self.backup_cfg_now)
        b_save_cfg = QPushButton("[+] 保存启动配置")
        b_save_cfg.setToolTip("保存 IP/端口/玩家名/地图/Profiles/模组列表到 launcher_config.json（不含 serverDZ.cfg；CFG 请用上方「保存」）")
        b_save_cfg.clicked.connect(lambda: self.save_config())
        foot.addWidget(b_reload)
        foot.addWidget(b_backup)
        foot.addWidget(b_save_cfg)
        foot.addStretch(1)
        self.cfg_count_label = QLabel("")
        self.cfg_count_label.setObjectName("docState")
        foot.addWidget(self.cfg_count_label)
        lay.addLayout(foot)
        return page

    # ---------- VPP 管理页（管理员凭证） ----------
    def _build_vpp_page(self):
        page = QWidget()
        page.setObjectName("cfgHolder")
        root = QVBoxLayout(page)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        box = Panel("VPP 管理", "读取 <profiles>/VPPAdminTools 的管理员凭证 · 保存前自动备份 .bak")
        body = box.body
        body.setSpacing(8)

        # --- 读取目录 ---
        dirrow = QWidget()
        dh = QHBoxLayout(dirrow)
        dh.setContentsMargins(0, 0, 0, 0)
        dh.setSpacing(8)
        k = QLabel("读取目录:")
        k.setObjectName("statLabel")
        k.setFixedWidth(88)
        k.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.vpp_dir_label = QLabel("未找到 VPPAdminTools 目录")
        self.vpp_dir_label.setObjectName("statValue")
        self.vpp_dir_label.setWordWrap(True)
        self.vpp_dir_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        b_open = QPushButton("打开目录")
        b_open.setObjectName("cfg")
        b_open.setFixedWidth(86)
        b_open.setToolTip("在资源管理器里打开 VPPAdminTools 目录")
        b_open.clicked.connect(self.open_vpp_dir)
        b_change = QPushButton("更换目录")
        b_change.setFixedWidth(86)
        b_change.setToolTip("VPP 不在当前 profiles 下时，手动指定 VPPAdminTools 所在目录")
        b_change.clicked.connect(self.change_vpp_dir)
        dh.addWidget(k)
        dh.addWidget(self.vpp_dir_label, 1)
        dh.addWidget(b_open)
        dh.addWidget(b_change)
        body.addWidget(dirrow)

        self.vpp_dir_hint = QLabel("")
        self.vpp_dir_hint.setObjectName("warn")
        self.vpp_dir_hint.setWordWrap(True)
        self.vpp_dir_hint.setVisible(False)
        body.addWidget(self.vpp_dir_hint)

        # --- 管理员凭证 ---
        g1 = QLabel("管理员凭证")
        g1.setObjectName("cfgGroup")
        body.addWidget(g1)
        pwrow = QWidget()
        ph = QHBoxLayout(pwrow)
        ph.setContentsMargins(0, 0, 0, 0)
        ph.setSpacing(8)
        l1 = QLabel("管理员密码:")
        l1.setObjectName("statLabel")
        l1.setFixedWidth(88)
        l1.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.vpp_pw_edit = QLineEdit()
        self.vpp_pw_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.vpp_pw_edit.setMaxLength(VPP_MAX_PW)
        self.vpp_pw_edit.setPlaceholderText("留空 = 不修改；最多 32 个字符")
        self.vpp_pw_edit.setToolTip(
            "写入 Permissions/credentials.txt 的第一行。\n"
            "按 VPP 官方说明填明文，服务器下次启动时自动转成摘要。")
        self.vpp_pw_edit.textChanged.connect(self._vpp_sync_state)
        ph.addWidget(l1)
        ph.addWidget(self.vpp_pw_edit, 1)
        body.addWidget(pwrow)
        self.vpp_pw_state = QLabel("—")
        self.vpp_pw_state.setObjectName("statValue")
        body.addWidget(self.vpp_pw_state)
        self.vpp_pw_hint = QLabel(
            "按 VPP 官方说明写入明文（32 字符以内）；留空表示保持现有密码不变。")
        self.vpp_pw_hint.setObjectName("sub")
        self.vpp_pw_hint.setWordWrap(True)
        body.addWidget(self.vpp_pw_hint)

        # --- 超级管理员 ---
        g2 = QLabel("超级管理员")
        g2.setObjectName("cfgGroup")
        body.addWidget(g2)
        idrow = QWidget()
        ih = QHBoxLayout(idrow)
        ih.setContentsMargins(0, 0, 0, 0)
        ih.setSpacing(8)
        l2 = QLabel("Steam64 ID:")
        l2.setObjectName("statLabel")
        l2.setFixedWidth(88)
        l2.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.vpp_ids_edit = QPlainTextEdit()
        self.vpp_ids_edit.setFixedHeight(96)
        self.vpp_ids_edit.setPlaceholderText("每行一个 Steam64 ID，例如 76561198137864659")
        self.vpp_ids_edit.setToolTip(
            "写入 Permissions/SuperAdmins/SuperAdmins.txt，每行一个。\n"
            "个人账号 Steam64 为 17 位、7656119 开头。")
        self.vpp_ids_edit.textChanged.connect(self._vpp_sync_state)
        ih.addWidget(l2)
        ih.addWidget(self.vpp_ids_edit, 1)
        body.addWidget(idrow)
        self.vpp_ids_state = QLabel("—")
        self.vpp_ids_state.setObjectName("statValue")
        body.addWidget(self.vpp_ids_state)
        self.vpp_ids_hint = QLabel(
            "每行一个 Steam64 ID（17 位，7656119 开头）；列表里的所有人都拥有超级管理员权限。")
        self.vpp_ids_hint.setObjectName("sub")
        self.vpp_ids_hint.setWordWrap(True)
        body.addWidget(self.vpp_ids_hint)

        # --- 底部：脏标记 + 保存 ---
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.vpp_dirty_label = QLabel("● 未修改")
        self.vpp_dirty_label.setObjectName("statLabel")
        bottom.addWidget(self.vpp_dirty_label, 1)
        b_save = QPushButton("保存")
        b_save.setObjectName("primary")
        b_save.setFixedWidth(110)
        b_save.setToolTip("写入 VPP 凭证与管理员列表；原文件自动备份为 .bak")
        b_save.clicked.connect(self.save_vpp)
        bottom.addWidget(b_save)
        body.addLayout(bottom)

        root.addWidget(box, 1)
        return page

    # ---- VPP 路径探测与读写 ----
    def _vpp_candidates(self):
        """候选目录：手动指定 → 当前 profiles 下的 VPPAdminTools → 服务端根目录 → profiles 本身。"""
        picks = []
        over = str(self.cfg.get("vpp_admin_dir") or "").strip()
        if over:
            picks.append(Path(over))
        prof = self.profiles_edit.text().strip() or DEFAULT_PROFILE
        base = SERVER_EXE.parent / prof
        picks.append(base / "VPPAdminTools")
        picks.append(SERVER_EXE.parent / "VPPAdminTools")
        picks.append(base)
        return picks

    def detect_vpp_root(self):
        picks = self._vpp_candidates()
        for p in picks:
            if (p / VPP_PERM).is_dir():
                return p
        for p in picks:
            if p.is_dir():
                return p
        return None

    def reload_vpp(self, quiet=False):
        """重新探测目录并读取两份凭证文件。"""
        root = self.detect_vpp_root()
        self.vpp_root = root
        self._vpp_loading = True
        try:
            self.vpp_pw_edit.clear()
            if root is None:
                self.vpp_dir_label.setText("未找到 VPPAdminTools 目录")
                self.vpp_dir_label.setToolTip("")
                self.vpp_dir_hint.setText(
                    "没有可用的候选目录：点「更换目录」指定 VPPAdminTools 所在位置"
                    "（服务器 -profiles= 指向的目录下，例如 A_Profiles\\VPPAdminTools）。")
                self.vpp_dir_hint.setVisible(True)
                self._vpp_perm_ok = False
                self._vpp_saved_ids = ""
                self._vpp_cred_state = VPP_MISSING
                self.vpp_ids_edit.blockSignals(True)
                self.vpp_ids_edit.setPlainText("")
                self.vpp_ids_edit.blockSignals(False)
            else:
                self.vpp_dir_label.setText(str(root))
                self.vpp_dir_label.setToolTip(str(root))
                self._vpp_perm_ok = (root / VPP_PERM).is_dir()
                if self._vpp_perm_ok:
                    self.vpp_dir_hint.setVisible(False)
                else:
                    self.vpp_dir_hint.setText(
                        "这个目录里没有 %s：点「更换目录」指定 VPP 真正写入的 profiles 目录"
                        "（里面有 VPPAdminTools\\Permissions）。" % VPP_PERM)
                    self.vpp_dir_hint.setVisible(True)
                state, _val = vpp_cred_state(vpp_cred_path(root))
                self._vpp_cred_state = state
                ids = vpp_read_admins(vpp_admin_path(root))
                self._vpp_saved_ids = "\n".join(ids)
                self.vpp_ids_edit.blockSignals(True)
                self.vpp_ids_edit.setPlainText(self._vpp_saved_ids)
                self.vpp_ids_edit.blockSignals(False)
        finally:
            self._vpp_loading = False

        usable = bool(root) and self._vpp_perm_ok
        self.vpp_pw_edit.setEnabled(usable)
        self.vpp_ids_edit.setEnabled(usable)
        self._vpp_sync_state()
        if not quiet:
            if root is None:
                self.log("VPP :: 未找到 VPPAdminTools 目录（可在页面点「更换目录」指定）")
            elif not self._vpp_perm_ok:
                self.log("VPP :: %s 下缺 %s 目录" % (root, VPP_PERM))
            else:
                self.log("VPP :: 已读取 %s（密码：%s；管理员 %d 个）"
                         % (root, VPP_STATE_CN.get(self._vpp_cred_state, "?"),
                            len(vpp_split_ids(self._vpp_saved_ids))))

    def _vpp_ids_text(self):
        return "\n".join(vpp_split_ids(self.vpp_ids_edit.toPlainText()))

    def vpp_is_dirty(self):
        if not self._vpp_perm_ok:
            return False
        return bool(self.vpp_pw_edit.text().strip()) or self._vpp_ids_text() != self._vpp_saved_ids

    def _vpp_sync_state(self, *_args):
        if getattr(self, "_vpp_loading", False):
            return
        RED, GREY, YELLOW, GREEN = "#e5484d", "#7b8399", "#f0b429", "#3fbf8f"

        if not self._vpp_perm_ok:
            msg = ("✗ 目录不存在" if self.vpp_root is None
                   else "✗ 缺 %s 目录（先让服务端启动一次生成）" % VPP_PERM)
            self.vpp_pw_state.setText(msg)
            self.vpp_pw_state.setStyleSheet("color:%s;" % RED)
            self.vpp_ids_state.setText(msg)
            self.vpp_ids_state.setStyleSheet("color:%s;" % RED)
            self.vpp_dirty_label.setText("● 未修改")
            self.vpp_dirty_label.setStyleSheet("color:%s;" % GREY)
            return

        typed = bool(self.vpp_pw_edit.text().strip())
        if typed:
            self.vpp_pw_state.setText("● 待保存：将写入新密码（明文）")
            self.vpp_pw_state.setStyleSheet("color:%s;" % YELLOW)
        else:
            self.vpp_pw_state.setText("○ " + VPP_STATE_CN.get(self._vpp_cred_state, self._vpp_cred_state))
            self.vpp_pw_state.setStyleSheet("color:%s;" % GREY)

        ids = vpp_split_ids(self.vpp_ids_edit.toPlainText())
        bad = vpp_bad_ids(ids)
        if bad:
            self.vpp_ids_state.setText("✗ 格式不对：%s（应为 17 位、7656119 开头）" % bad[0])
            self.vpp_ids_state.setStyleSheet("color:%s;" % RED)
        elif not ids:
            self.vpp_ids_state.setText("✗ 至少要有一个管理员 ID")
            self.vpp_ids_state.setStyleSheet("color:%s;" % RED)
        elif self._vpp_ids_text() != self._vpp_saved_ids:
            self.vpp_ids_state.setText("● 待保存：%d 个 ID" % len(ids))
            self.vpp_ids_state.setStyleSheet("color:%s;" % YELLOW)
        else:
            where = "" if vpp_admin_path(self.vpp_root).is_file() else "（文件尚未生成）"
            self.vpp_ids_state.setText("○ 已设置 %d 个%s" % (len(ids), where))
            self.vpp_ids_state.setStyleSheet("color:%s;" % GREY)

        if self.vpp_is_dirty():
            self.vpp_dirty_label.setText("● 待保存")
            self.vpp_dirty_label.setStyleSheet("color:%s;" % YELLOW)
        else:
            self.vpp_dirty_label.setText("● 未修改")
            self.vpp_dirty_label.setStyleSheet("color:%s;" % GREEN)

    def open_vpp_dir(self):
        if self.vpp_root and Path(self.vpp_root).is_dir():
            try:
                os.startfile(str(self.vpp_root))
            except OSError as e:
                QMessageBox.warning(self, "OPEN FAIL", "无法打开目录：%s" % e)
        else:
            QMessageBox.information(self, "NO DIR", "还没有可用的 VPPAdminTools 目录。")

    def change_vpp_dir(self):
        start = str(self.vpp_root) if self.vpp_root else str(SERVER_EXE.parent)
        d = QFileDialog.getExistingDirectory(self, "选择 VPPAdminTools 目录", start)
        if not d:
            return
        self.cfg["vpp_admin_dir"] = d
        self.save_config(quiet=True)
        self.log("VPP :: 已指定目录 %s" % d)
        self.reload_vpp()

    def save_vpp(self):
        if self.vpp_root is None:
            QMessageBox.information(
                self, "NO DIR",
                "还没有可用的 VPPAdminTools 目录。\n\n"
                "服务端首次运行 VPP 后会在 profiles 目录下生成 VPPAdminTools，"
                "也可以点「更换目录」手动指定。")
            return
        if not self._vpp_perm_ok:
            QMessageBox.information(
                self, "NO PERMISSIONS",
                "目录里没有 %s，无法写入：\n%s\n\n先让服务端带 VPP 启动一次生成。" %
                (VPP_PERM, self.vpp_root))
            return
        ids = vpp_split_ids(self.vpp_ids_edit.toPlainText())
        bad = vpp_bad_ids(ids)
        if bad:
            QMessageBox.warning(self, "ID FORMAT",
                                "Steam64 ID 格式不对：%s\n\n应为 17 位、7656119 开头。" % "、".join(bad[:5]))
            return
        if not ids:
            QMessageBox.warning(self, "ID EMPTY",
                                "至少要保留一个管理员 ID —— 清空会导致没人能进 VPP。")
            return

        ok, msg = vpp_save_all(self.vpp_root, self.vpp_pw_edit.text(),
                               self.vpp_ids_edit.toPlainText())
        self.log(("VPP SAVE :: " if ok else "VPP SAVE FAIL :: ") + msg)
        dlg = HackerDialog(self, "VPP 管理 · " + ("已保存" if ok else "保存失败"),
                           msg + "\n\n目录：%s" % self.vpp_root, ["好"], default_index=0)
        dlg.exec()
        if ok:
            self.reload_vpp(quiet=True)

    def _build_player_page(self):
        page = QWidget()
        page.setObjectName("cfgHolder")
        root = QVBoxLayout(page)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)

        # 每项占两行：控件行 + 说明行；三行严格同列：label → 信息框 → 按钮
        def add_label(row, text):
            lab = QLabel(text)
            lab.setObjectName("statLabel")
            lab.setFixedWidth(88)
            lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            grid.addWidget(lab, row, 0)

        def add_desc(row, text):
            d = QLabel(text)
            d.setObjectName("sub")
            d.setWordWrap(True)
            grid.addWidget(d, row, 1, 1, 2)

        # --- 玩家名 ---
        add_label(0, "玩家名:")
        self.player_edit = QLineEdit("Player")
        self.player_edit.setToolTip("客户端 -name 参数（连接时显示名）")
        grid.addWidget(self.player_edit, 0, 1)
        add_desc(1, "说明：玩家名 = 游戏里显示的名字，作为客户端启动参数 -name 传给游戏，仅影响本次连接。")

        # --- GSE 账号名 ---
        add_label(2, "GSE账号名:")
        self.account_edit = QLineEdit()
        self.account_edit.setToolTip("C 盘 Goldberg 存档里的 account_name.txt，改后需重启游戏生效")
        grid.addWidget(self.account_edit, 2, 1)
        acc_btns = QHBoxLayout()
        acc_btns.setSpacing(6)
        b_save_acc = QPushButton("保存账号名")
        b_save_acc.setObjectName("cfg")
        b_save_acc.setFixedWidth(110)
        b_save_acc.clicked.connect(self.save_account_name)
        b_read_acc = QPushButton("读取")
        b_read_acc.setFixedWidth(60)
        b_read_acc.clicked.connect(self.reload_account_name)
        acc_btns.addWidget(b_save_acc)
        acc_btns.addWidget(b_read_acc)
        acc_btns.addStretch(1)
        grid.addLayout(acc_btns, 2, 2)
        add_desc(3, "说明：GSE 离线生成器存档里的账号名（C 盘 account_name.txt），保存后需重启游戏生效；与玩家名互不覆盖。")

        # --- Steam64 ID ---
        add_label(4, "Steam64 ID:")
        self.id_display = QLineEdit()
        self.id_display.setReadOnly(True)
        self.id_display.setObjectName("idval")
        self.id_display.setPlaceholderText("未扫描 — 点「提取」读取 C 盘生成器 ID")
        grid.addWidget(self.id_display, 4, 1)
        id_btns = QHBoxLayout()
        id_btns.setSpacing(6)
        b_scan = QPushButton("提取")
        b_scan.setObjectName("scan")
        b_scan.setFixedWidth(110)
        b_scan.clicked.connect(self.do_scan_ids)
        b_copy = QPushButton("拷贝")
        b_copy.setFixedWidth(60)
        b_copy.clicked.connect(self.copy_id)
        id_btns.addWidget(b_scan)
        id_btns.addWidget(b_copy)
        id_btns.addStretch(1)
        grid.addLayout(id_btns, 4, 2)
        add_desc(5, "说明：点「提取」从 C 盘 Goldberg 存档读取 Steam64 位 ID，「拷贝」复制；扫不到先运行一次服务端/客户端。")
        root.addLayout(grid)

        self.id_detail = QLabel("")
        self.id_detail.setObjectName("sub")
        self.id_detail.setWordWrap(True)
        root.addWidget(self.id_detail)
        hint = QLabel("⚠ Steam64 ID 由 C 盘 Goldberg 生成器在启动游戏后产生；扫不到请先运行一次服务端/客户端。")
        hint.setObjectName("warn")
        hint.setWordWrap(True)
        root.addWidget(hint)
        root.addStretch(1)
        self.scan_results = []
        return page

    def _build_player_saves_page(self):
        """存档管理：<地图>/storage_* 每个目录 = 一份完整世界存档（含玩家 / 世界实体 / 模组数据）。"""
        page = QWidget()
        page.setObjectName("cfgHolder")
        root = QVBoxLayout(page)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        box = Panel("存档管理", "读取 <地图>/storage_* 世界存档 · 删除时移入回收站（可还原）")
        body = box.body
        body.setSpacing(6)

        # ---------- 工具行 ----------
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        lab = QLabel("地图:")
        lab.setObjectName("statLabel")
        lab.setFixedWidth(44)
        lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.psave_map = QComboBox()
        self.psave_map.setFixedWidth(220)
        self.psave_map.addItem("全部地图", "")
        self.psave_map.currentIndexChanged.connect(lambda _i: self.reload_player_saves())
        b_scan = QPushButton("⟳  重新扫描")
        b_scan.setObjectName("primary")
        b_scan.setFixedWidth(112)
        b_scan.setToolTip("重新统计每份存档的大小 / 文件数 / 玩家数，并从 RPT 日志补齐玩家名与最后在线时间")
        b_scan.clicked.connect(lambda: self.reload_player_saves(notify=True))
        b_open = QPushButton("打开目录")
        b_open.setFixedWidth(84)
        b_open.setToolTip("打开选中存档目录；未选中则打开所选地图目录")
        b_open.clicked.connect(self.open_player_save_dir)
        self.b_del_slot = QPushButton("✖  删除选中存档")
        self.b_del_slot.setObjectName("danger")
        self.b_del_slot.setFixedWidth(128)
        self.b_del_slot.setToolTip("把整个 storage_N 存档（玩家 + 世界 + 模组数据）移入回收站，可还原")
        self.b_del_slot.clicked.connect(self.delete_selected_slot)
        h.addWidget(lab)
        h.addWidget(self.psave_map)
        h.addWidget(b_scan)
        h.addWidget(b_open)
        h.addStretch(1)
        h.addWidget(self.b_del_slot)
        body.addWidget(row)

        self.psave_info = QLabel("尚未扫描")
        self.psave_info.setObjectName("sub")
        self.psave_info.setWordWrap(False)
        body.addWidget(self.psave_info)

        # ---------- 存档槽表格 ----------
        self.psave_slots = QTableWidget(0, 6)
        self.psave_slots.setHorizontalHeaderLabels(
            ["地图", "存档目录", "大小", "文件数", "玩家数", "最后修改"])
        self._setup_save_table(self.psave_slots, {0: 158, 2: 84, 3: 74, 4: 70, 5: 138}, 1)
        self.psave_slots.setFixedHeight(176)
        self.psave_slots.setToolTip("一份存档 = 一个 storage_N 目录（含 data / players.db / 模组存档）")
        self.psave_slots.itemSelectionChanged.connect(self._on_slot_selected)
        self.psave_slots.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.psave_slots.customContextMenuRequested.connect(self._slot_menu)
        body.addWidget(self.psave_slots)

        # ---------- 选中存档里的玩家 ----------
        prow = QWidget()
        ph = QHBoxLayout(prow)
        ph.setContentsMargins(0, 2, 0, 0)
        ph.setSpacing(8)
        self.psave_players_title = QLabel("▶ 选中存档里的玩家")
        self.psave_players_title.setWordWrap(False)
        self.psave_players_title.setObjectName("cfgGroup")
        self.b_del_player = QPushButton("✖  删除选中玩家")
        self.b_del_player.setObjectName("cfg")
        self.b_del_player.setFixedWidth(128)
        self.b_del_player.setToolTip("只删该存档 players.db 里的玩家角色数据（会先备份 players.db）")
        self.b_del_player.clicked.connect(self.delete_selected_player_saves)
        ph.addWidget(self.psave_players_title)
        ph.addStretch(1)
        ph.addWidget(self.b_del_player)
        body.addWidget(prow)

        self.psave_table = QTableWidget(0, 6)
        self.psave_table.setHorizontalHeaderLabels(
            ["玩家名", "SteamID", "状态", "数据", "最后在线", "存档 UID"])
        self._setup_save_table(self.psave_table, {0: 140, 1: 150, 2: 58, 3: 76, 4: 134}, 5)
        self.psave_table.setToolTip("双击/右键可删除该玩家的角色数据")
        self.psave_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.psave_table.customContextMenuRequested.connect(self._psave_menu)
        body.addWidget(self.psave_table, 1)

        hint = QLabel(
            "说明：一份存档 = 地图下 storage_N 目录（data 世界里实体 + players.db 玩家 + 模组侧数据）。"
            "删除时整个目录进回收站，可从回收站还原；players.db 的 UID 是 base64(sha256(SteamID))，"
            "玩家名 / SteamID / 最后在线时间由 A_Profiles 下的 RPT 日志补齐，日志清理后会显示「未知」。")
        hint.setObjectName("warn")
        hint.setWordWrap(True)
        body.addWidget(hint)

        root.addWidget(box, 1)
        self._psave_rows = []       # 当前选中存档的玩家行
        self._psave_slots_rows = []  # 所有存档槽
        self._psave_loginfo = {}
        return page

    def _setup_save_table(self, table, widths, stretch_col):
        """两个存档相关表格共用的外观：单选行、只读、固定列宽 + 一列伸缩。"""
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setWordWrap(False)
        table.setShowGrid(True)
        hh = table.horizontalHeader()
        hh.setHighlightSections(False)
        for col, w in widths.items():
            hh.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            table.setColumnWidth(col, w)
        hh.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
        hh.setMinimumSectionSize(48)

    # ---------- 存档槽（storage_*） ----------
    def _fill_psave_maps(self, missions):
        """重建地图下拉（保留当前选择）。"""
        cur = self.psave_map.currentData() or ""
        self.psave_map.blockSignals(True)
        self.psave_map.clear()
        self.psave_map.addItem("全部地图", "")
        for name in missions:
            self.psave_map.addItem(name, name)
        idx = self.psave_map.findData(cur)
        self.psave_map.setCurrentIndex(idx if idx >= 0 else 0)
        self.psave_map.blockSignals(False)

    def reload_player_saves(self, notify=False):
        """扫描所有地图的 storage_* 存档，刷新存档表；玩家表跟随选中项。"""
        if not hasattr(self, "psave_slots"):
            return []
        all_slots = scan_storage_slots(storage_roots())
        maps = sorted({s["map"] for s in all_slots})
        if sorted(self.psave_map.itemData(i) for i in range(1, self.psave_map.count())) != maps:
            self._fill_psave_maps(maps)
        mission_filter = self.psave_map.currentData() or None

        keep = self._psave_selected_slot()
        keep_path = str(keep["path"]) if keep else ""
        mroot = storage_roots()[0] if storage_roots() else MISSION_DIR
        slots = [s for s in all_slots
                 if not mission_filter or s["map"] == mission_filter]
        self._psave_slots_rows = slots
        dirs = [self._profile_dir()]
        for d in rpt_profile_dirs():
            if d not in dirs:
                dirs.append(d)
        self._psave_loginfo = parse_rpt_players_many(dirs)

        table = self.psave_slots
        table.blockSignals(True)
        table.setRowCount(0)
        table.setRowCount(len(slots))
        restore_row = -1
        for i, s in enumerate(slots):
            cells = [
                s["map"], s["name"], human_size(s["size"]), str(s["files"]),
                str(s["players"]),
                s["mtime"].strftime("%m-%d %H:%M") if s["mtime"] else "--",
            ]
            for c, text in enumerate(cells):
                it = QTableWidgetItem(text)
                if c:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(i, c, it)
            tip = ("存档：%s\n地图：%s\n路径：%s\n大小：%s（%d 个文件）\n玩家：%d 人\n"
                   "模组数据：%s\n最后修改：%s"
                   % (s["name"], s["map"], s["path"], human_size(s["size"]), s["files"],
                      s["players"], "、".join(s["mods"]) or "无",
                      s["mtime"].strftime("%Y-%m-%d %H:%M:%S") if s["mtime"] else "--"))
            for c in range(6):
                if table.item(i, c) is not None:
                    table.item(i, c).setToolTip(tip)
            if keep_path and str(s["path"]) == keep_path:
                restore_row = i
        table.blockSignals(False)

        total_size = sum(s["size"] for s in slots)
        total_players = sum(s["players"] for s in slots)
        if slots:
            self.psave_info.setText(
                "共 %d 份存档 · 合计 %s · 玩家记录 %d 条%s"
                % (len(slots), human_size(total_size), total_players,
                   "（地图筛选：%s）" % mission_filter if mission_filter else ""))
        else:
            self.psave_info.setText(
                "未找到存档 —— %s 下没有 storage_* 目录（服务端首次开服后才会生成）" % mroot)
        self.psave_info.setToolTip(str(mroot))
        self.b_del_slot.setEnabled(bool(slots))

        if slots:
            table.selectRow(restore_row if restore_row >= 0 else 0)
        else:
            self._fill_player_table([])
        self.log("PSAVE :: 扫描完成，%d 份存档 / 合计 %s / 玩家记录 %d 条"
                 % (len(slots), human_size(total_size), total_players))
        if notify:
            if slots:
                msg = ("共 %d 份存档，合计 %s。\n\n玩家记录：%d 条\n最大一份：%s\n\n%s"
                       % (len(slots), human_size(total_size), total_players,
                          max(s["name"] + "（" + human_size(s["size"]) + "）" for s in slots),
                          mroot))
            else:
                msg = ("没有找到任何存档。\n\n目录：%s\n\n"
                       "服务端首次开服并保存世界后，才会生成 storage_N 目录。" % mroot)
            self._warn_dark("存档扫描", msg)
        return slots

    def _psave_selected_slot(self):
        table = getattr(self, "psave_slots", None)
        if table is None:
            return None
        sm = table.selectionModel()
        if sm is None:
            return None
        rows = sorted({i.row() for i in sm.selectedRows()})
        if not rows:
            return None
        i = rows[0]
        if 0 <= i < len(self._psave_slots_rows):
            return self._psave_slots_rows[i]
        return None

    def _on_slot_selected(self):
        slot = self._psave_selected_slot()
        if slot is None:
            self._fill_player_table([])
            return
        rows = read_player_rows(slot["db"]) if slot["db"].is_file() else []
        for r in rows:
            meta = self._psave_loginfo.get(r["uid"]) or {}
            r["name"] = meta.get("name") or ""
            r["steam"] = meta.get("steam") or ""
            r["last"] = meta.get("last")
            r["log"] = meta.get("log") or ""
            r.update({"map": slot["map"], "storage": slot["name"], "db": slot["db"]})
        self._fill_player_table(rows, slot)

    def _fill_player_table(self, rows, slot=None):
        self._psave_rows = rows
        table = self.psave_table
        table.setRowCount(0)
        table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            cells = [
                r["name"] or "未知",
                r["steam"] or "--",
                "存活" if r["alive"] else "死亡",
                human_size(r["size"]) if r["size"] else "无角色",
                r["last"].strftime("%m-%d %H:%M:%S") if r["last"] else "--",
                r["uid"][:18] + ("…" if len(r["uid"]) > 18 else ""),
            ]
            for c, text in enumerate(cells):
                it = QTableWidgetItem(text)
                if c:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c == 0 and not r["name"]:
                    it.setForeground(QBrush(QColor("#7b8399")))
                if c == 3 and not r["size"]:
                    it.setForeground(QBrush(QColor("#7b8399")))
                if c == 2 and r["alive"]:
                    it.setForeground(QBrush(QColor("#f0b429")))
                it.setToolTip("玩家名：%s\nSteamID：%s\nUID：%s\n状态：%s\n数据：%s\n最后在线：%s\n日志：%s"
                              % (r["name"] or "未知（RPT 里没有该 UID 记录）", r["steam"] or "--",
                                 r["uid"], "存活" if r["alive"] else "死亡",
                                 human_size(r["size"]) if r["size"] else "无角色数据",
                                 r["last"].strftime("%Y-%m-%d %H:%M:%S") if r["last"] else "--",
                                 r.get("log") or "--"))
                table.setItem(i, c, it)
        alive = sum(1 for r in rows if r["alive"])
        if slot is None:
            self.psave_players_title.setText("▶ 选中存档里的玩家")
        else:
            # 文案要短：这一行右侧还有固定宽度的删除按钮，太长会被挤压裁切
            self.psave_players_title.setText(
                "▶ %s：%d 名玩家（存活 %d）" % (slot["name"], len(rows), alive))
        self.b_del_player.setEnabled(bool(rows))

    def _slot_menu(self, pos):
        slot = self._psave_selected_slot()
        menu = QMenu(self)
        a_del = menu.addAction("删除这份存档（整个目录 → 回收站）")
        a_dir = menu.addAction("打开存档目录")
        a_copy = menu.addAction("复制存档路径")
        act = menu.exec(self.psave_slots.viewport().mapToGlobal(pos))
        if act is a_del:
            self.delete_selected_slot()
        elif act is a_dir:
            self.open_player_save_dir()
        elif act is a_copy and slot is not None:
            QGuiApplication.clipboard().setText(str(slot["path"]))
            self.log("PSAVE :: 已复制路径 %s" % slot["path"])

    def open_player_save_dir(self):
        slot = self._psave_selected_slot()
        if slot is not None:
            target = slot["path"]
        else:
            mission_filter = self.psave_map.currentData() or ""
            mroot = missions_root()
            target = mroot / mission_filter if mission_filter else mroot
        if not Path(target).is_dir():
            self._warn_dark("目录不存在", "目标目录不存在：\n%s" % target)
            return
        try:
            os.startfile(str(target))
            self.log("PSAVE :: 打开目录 %s" % target)
        except Exception as e:
            self._warn_dark("打开失败", "无法打开目录：\n%s\n%s" % (target, e))

    def delete_selected_slot(self):
        """删除整份存档（storage_N 目录）→ 回收站，可还原。"""
        slot = self._psave_selected_slot()
        if slot is None:
            self._warn_dark("未选择存档", "请先在上方表格里选中一份存档（storage_N 目录）。")
            return
        if self.server_proc is not None and self.server_proc.poll() is None:
            self._warn_dark(
                "服务端正在运行",
                "存档正被服务端占用：\n\n"
                "  · 现在删除会失败（文件被锁）；\n"
                "  · 即便删掉，服务端保存世界时会把目录重建回来。\n\n"
                "请先点「■ 关闭服务端」，等进程完全退出后再删除。")
            return
        body = ("将删除下面这份存档：\n\n"
                "  地图：%s\n  存档：%s\n  路径：%s\n"
                "  大小：%s（%d 个文件）\n  玩家：%d 人\n  模组数据：%s\n\n"
                "整个目录会移入回收站（可还原），不是直接抹掉。\n"
                "删掉后服务端下次启动会重新生成一份空世界（玩家从出生点重新开始）。\n\n"
                "确定删除吗？"
                % (slot["map"], slot["name"], slot["path"], human_size(slot["size"]),
                   slot["files"], slot["players"], "、".join(slot["mods"]) or "无"))
        dlg = HackerDialog(self, "确认删除存档", body, ["删除（进回收站）", "取消"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("PSAVE :: 已取消删除存档 %s" % slot["path"])
            return
        ok, err = move_to_recycle_bin(slot["path"])
        if not ok:
            self.log("PSAVE :: 删除失败 %s — %s" % (slot["path"], err))
            self._warn_dark("删除失败",
                            "无法移入回收站：\n%s\n\n%s\n\n"
                            "可能原因：服务端仍在写入、目录只读、或被资源管理器占用。"
                            % (slot["path"], err))
            return
        self.log("PSAVE :: 已把 %s（%s）移入回收站"
                 % (slot["path"], human_size(slot["size"])))
        self.reload_player_saves()
        self._warn_dark("已删除",
                        "已把 %s 移入回收站。\n\n大小：%s\n\n"
                        "需要恢复时：打开回收站 → 还原该 storage 目录（会回到原位置）。"
                        % (slot["name"], human_size(slot["size"])))

    # ---------- 单个玩家 ----------
    def _psave_selected_rows(self):
        sm = self.psave_table.selectionModel()
        if sm is None:
            return []
        idxs = sorted({i.row() for i in sm.selectedRows()})
        return [self._psave_rows[i] for i in idxs if 0 <= i < len(self._psave_rows)]

    def _psave_menu(self, pos):
        if not self._psave_rows:
            return
        menu = QMenu(self)
        a_del = menu.addAction("删除选中玩家存档（先备份 players.db）")
        menu.addSeparator()
        a_copy = menu.addAction("复制 SteamID / UID")
        act = menu.exec(self.psave_table.viewport().mapToGlobal(pos))
        if act is a_del:
            self.delete_selected_player_saves()
        elif act is a_copy:
            rows = self._psave_selected_rows()
            if rows:
                QGuiApplication.clipboard().setText(
                    "\n".join("%s\t%s" % (r["steam"] or "", r["uid"]) for r in rows))
                self.log("PSAVE :: 已复制 %d 条 SteamID / UID" % len(rows))

    def delete_selected_player_saves(self):
        rows = self._psave_selected_rows()
        if not rows:
            self._warn_dark("未选择玩家", "请先在下方玩家表格里选中要删除的玩家（按住 Ctrl 可多选）。")
            return
        if self.server_proc is not None and self.server_proc.poll() is None:
            self._warn_dark(
                "服务端正在运行",
                "玩家存档在服务端运行时是打开状态：\n\n"
                "  · 现在删除会被服务端稍后回写覆盖（白删）；\n"
                "  · 数据库也被独占，写入会失败。\n\n"
                "请先点「■ 关闭服务端」，确认进程退出后再删除。")
            return
        lines = []
        for r in rows[:12]:
            lines.append("  · %s  %s  (%s / %s)" % (
                r["name"] or "未知", r["steam"] or r["uid"][:16] + "…",
                r["map"], r["storage"]))
        if len(rows) > 12:
            lines.append("  · … 另有 %d 条" % (len(rows) - 12))
        body = ("将删除以下 %d 个玩家的角色数据（存档目录本身保留）：\n\n%s\n\n"
                "删除前会自动把整份 players.db 备份到 data\\backup_players\\。\n"
                "玩家下次进服会重新建号（从出生点开始）。\n"
                "模组侧数据（Expansion ATM / Market / 银行等）不会被清理。\n\n"
                "确定删除吗？" % (len(rows), "\n".join(lines)))
        dlg = HackerDialog(self, "确认删除玩家存档", body,
                           ["删除（先备份）", "取消"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("PSAVE :: 已取消删除玩家")
            return

        groups = {}
        for r in rows:
            groups.setdefault(Path(r["db"]), []).append(r["row_id"])
        total, fails = 0, []
        for db, ids in groups.items():
            try:
                bak = backup_player_db(db, DATA_DIR / "backup_players")
            except Exception as e:
                fails.append("%s 备份失败：%s" % (db.name, e))
                continue
            try:
                n = delete_player_rows(db, ids)
            except Exception as e:
                fails.append("%s 删除失败：%s" % (db, e))
                continue
            total += n
            self.log("PSAVE :: 从 %s 删除 %d 个玩家，备份 %s" % (db, n, bak.name))
        self.reload_player_saves()
        if fails:
            self._warn_dark("部分失败", "已删除 %d 个玩家，但有 %d 项失败：\n\n%s"
                            % (total, len(fails), "\n".join(fails)))
        else:
            self._warn_dark("删除完成",
                            "已删除 %d 个玩家存档。\n\n数据库备份在：\n%s\n\n"
                            "删错了就把备份改名回 players.db 覆盖恢复。"
                            % (total, DATA_DIR / "backup_players"))

    def _build_map_page(self):
        page = QWidget()
        page.setObjectName("cfgHolder")
        root = QVBoxLayout(page)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        for r, text in enumerate(("地图:", "模组配置:")):
            lab = QLabel(text)
            lab.setObjectName("statLabel")
            lab.setFixedWidth(88)
            lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(lab, r, 0)

        # 地图下拉：动态扫描 mpmissions 下的文件夹，新增地图（鹿岛等）自动出现
        self.mission_combo = QComboBox()
        self.mission_combo.setMinimumWidth(220)
        self.mission_combo.setToolTip("地图列表来自 DayZServer/mpmissions 文件夹；选好后须点右侧「保存」才真正生效")
        self.mission_combo.currentTextChanged.connect(self.on_mission_changed)
        grid.addWidget(self.mission_combo, 0, 1)
        self.btn_save_map = QPushButton("[+] 保存")
        self.btn_save_map.setObjectName("primary")
        self.btn_save_map.setFixedWidth(90)
        self.btn_save_map.setToolTip("点此才真正更换地图：同步 serverDZ.cfg 的 template 并自动备份")
        self.btn_save_map.clicked.connect(self.apply_map_change)
        grid.addWidget(self.btn_save_map, 0, 2)

        # 模组配置：留空=用默认 A_Profiles；「选择」=挑磁盘上已有的文件夹；「新建」=按地图生成专属目录
        self.profiles_edit = QLineEdit()
        self.profiles_edit.setMinimumWidth(220)
        self.profiles_edit.setPlaceholderText(
            "留空=默认 A_Profiles；点「选择」挑已有文件夹，或点「新建」生成专属目录")
        self.profiles_edit.setToolTip("服务端 -profiles 目录；留空用默认 A_Profiles。\n"
                                      "点「选择」可从磁盘上挑一个已经存在的文件夹（如 A_Profiles），\n"
                                      "DayZServer 目录内的存相对名，目录外的存绝对路径；\n"
                                      "也可以直接手打名字回车——目录不存在会自动新建，启动参数随之指定")
        self.profiles_edit.editingFinished.connect(self.on_profiles_edited)
        grid.addWidget(self.profiles_edit, 1, 1)
        self.btn_pick_prof = QPushButton("[>] 选择")
        self.btn_pick_prof.setObjectName("cfg")
        self.btn_pick_prof.setFixedWidth(90)
        self.btn_pick_prof.setToolTip("打开文件夹选择框，挑一个已存在的模组配置文件夹（服务端 -profiles 目录），\n"
                                      "选完立刻与该地图绑定并检查内容（ExpansionMod / VPP / Inedia / 存档）")
        self.btn_pick_prof.clicked.connect(self.choose_profile_folder)
        grid.addWidget(self.btn_pick_prof, 1, 2)
        self.btn_new_prof = QPushButton("[+] 新建")
        self.btn_new_prof.setObjectName("cfg")
        self.btn_new_prof.setFixedWidth(90)
        self.btn_new_prof.setToolTip("按当前地图新建一个专属模组配置文件夹，并与该地图绑定")
        self.btn_new_prof.clicked.connect(self.new_map_profile)
        grid.addWidget(self.btn_new_prof, 1, 3)
        root.addLayout(grid)

        note = QLabel(
            "约束规则：\n"
            "  1. 选地图后须点「保存」才真正更换（同步 CFG 的 template + 自动备份）\n"
            "  2. 模组配置留空 = 使用默认目录 A_Profiles（同样会自动新建）\n"
            "  3. 点「选择」= 从磁盘挑一个已有的模组配置文件夹（选完即与当前地图绑定）；\n"
            "     DayZServer 目录内的存相对名（-profiles=A_Profiles），目录外的存绝对路径\n"
            "  4. 纯净包没有模组配置文件夹：软件会按输入框里的名字自动新建，启动参数 -profiles= 随之指定；\n"
            "     改了名字（回车）或换图绑定后，新目录自动建好、启动参数自动改用新名字\n"
            "  5. 点「新建」= 生成与该地图绑定的专属模组配置文件夹（隔离各地图的模组/坐标）\n"
            "  6. 地图选项来自 mpmissions 文件夹，新增地图无需改程序")
        note.setObjectName("warn")
        note.setWordWrap(True)
        root.addWidget(note)
        root.addStretch(1)
        return page

    def _build_cleanup_page(self, kind):
        """三个清理页共用骨架：说明 + 按钮行(开始/仅预演) + 操作记录。"""
        spec = CLEANUP_KINDS[kind]
        page = QWidget()
        page.setObjectName("cfgHolder")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        title = QLabel("▶ " + spec["title"])
        title.setObjectName("cfgGroup")
        lay.addWidget(title)

        hint = QLabel(spec["hint"])
        hint.setObjectName("warn")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        row = QHBoxLayout()
        b_run = QPushButton("▶  开始清理")
        b_run.setObjectName("primary")
        b_run.setMinimumWidth(130)
        b_dry = QCheckBox("仅预演（只列清单，不删除）")
        b_dry.setChecked(True)   # 默认预演，防误删
        row.addWidget(b_run)
        row.addWidget(b_dry)
        row.addStretch(1)
        lay.addLayout(row)

        panel = Panel("操作记录", "")
        out = QTextEdit()
        out.setReadOnly(True)
        out.setPlaceholderText("// 等待操作…勾选「仅预演」可先核对清单")
        panel.body.addWidget(out, 1)
        lay.addWidget(panel, 1)

        b_run.clicked.connect(lambda: self._run_cleanup(kind, out, b_dry.isChecked()))
        return page

    # ---------- 日志管理（三个清理入口合并为一页） ----------
    LOG_KINDS = (
        ("client_cache", "客户端缓存"),
        ("server_log", "服务器日志"),
        ("client_log", "客户端日志"),
    )

    def _build_logs_page(self):
        """日志管理：顶部子切换 + 复用原有三个清理页骨架。"""
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        tools = QWidget()
        tools.setFixedHeight(30)
        h = QHBoxLayout(tools)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.log_kind_group = QButtonGroup(self)
        self.log_kind_group.setExclusive(True)
        for i, (_k, label) in enumerate(self.LOG_KINDS):
            b = QPushButton(label)
            b.setObjectName("subTab")
            b.setCheckable(True)
            self.log_kind_group.addButton(b, i)
            h.addWidget(b)
            if i == 0:
                b.setChecked(True)
        h.addStretch(1)
        tip = QLabel("三类范围互不重叠 · 建议先勾「仅预演」核对清单")
        tip.setObjectName("docState")
        h.addWidget(tip)
        lay.addWidget(tools)

        self.log_stack = QStackedWidget()
        for k, _label in self.LOG_KINDS:
            self.log_stack.addWidget(self._build_cleanup_page(k))
        lay.addWidget(self.log_stack, 1)
        self.log_kind_group.idClicked.connect(self.log_stack.setCurrentIndex)
        return page

    # ---------- 丧尸难度（Inedia Infected AI） ----------
    def _build_inedia_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        tools = QWidget()
        tools.setFixedHeight(30)
        h = QHBoxLayout(tools)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.inedia_state = QLabel("○ 未检测")
        self.inedia_state.setObjectName("docState")
        h.addWidget(self.inedia_state)
        h.addStretch(1)
        b_rebuild = QPushButton("以当前配置重建三档")
        b_rebuild.setObjectName("subTab")
        b_rebuild.setToolTip("把服务端正在用的 Inedia 配置抓成基准，再派生硬核 / 中等 / 休闲三份预设")
        b_rebuild.clicked.connect(self.rebuild_inedia_presets)
        h.addWidget(b_rebuild)
        b_back = QPushButton("写回基准配置")
        b_back.setObjectName("subTab")
        b_back.setToolTip("把基准（首次抓取的那份）写回服务端，相当于撤销所有难度改动")
        b_back.clicked.connect(self.restore_inedia_base)
        h.addWidget(b_back)
        lay.addWidget(tools)

        # 目标配置文件夹：默认跟随 CFG 的 -profiles，也可以指向别的模组配置文件夹
        sel = QWidget()
        sel.setFixedHeight(30)
        hs = QHBoxLayout(sel)
        hs.setContentsMargins(0, 0, 0, 0)
        hs.setSpacing(6)
        lbl = QLabel("目标配置文件夹")
        lbl.setObjectName("inediaKey")
        hs.addWidget(lbl)
        self.inedia_prof = QComboBox()
        self.inedia_prof.setObjectName("statCombo")
        self.inedia_prof.setFixedHeight(24)
        self.inedia_prof.setMinimumWidth(270)
        self.inedia_prof.setToolTip(
            "这份难度写到哪个模组配置文件夹（即 <profiles>\\Inedia\\%s）。\n"
            "第一项「跟随 CFG」= 用 CFG 页里模组配置输入框当前的值；\n"
            "下拉里的其它项 = DayZServer 目录下已有的模组配置文件夹\n"
            "（含 Inedia / ExpansionMod / VPPAdminTools / storage_1 的都会被列出来）；\n"
            "点「浏览」可临时指定任意目录（含服务器目录之外的绝对路径）。\n"
            "选择会被记住，下次打开仍是这个目标。" % INEDIA_FILE)
        self.inedia_prof.currentIndexChanged.connect(self.on_inedia_profile_changed)
        hs.addWidget(self.inedia_prof)
        b_pick = QPushButton("[>] 浏览")
        b_pick.setObjectName("subTab")
        b_pick.setToolTip("从磁盘挑一个模组配置文件夹当作本次难度的目标")
        b_pick.clicked.connect(self.browse_inedia_profile)
        hs.addWidget(b_pick)
        self.inedia_prof_hint = QLabel("")
        self.inedia_prof_hint.setObjectName("inediaDesc")
        self.inedia_prof_hint.setWordWrap(False)
        hs.addWidget(self.inedia_prof_hint, 1)
        lay.addWidget(sel)

        # 玩家疼痛总闸（独立于三档丧尸难度）：Inedia 自带疼痛系统会导致
        # 与 Terje 医疗的伤情等级叠加，治完一处仍显示受伤。关掉后由 TJ 独立接管。
        painrow = QWidget()
        painrow.setFixedHeight(30)
        ph = QHBoxLayout(painrow)
        ph.setContentsMargins(0, 0, 0, 0)
        ph.setSpacing(6)
        self.chk_inedia_pain = QCheckBox("Inedia 疼痛系统")
        self.chk_inedia_pain.setObjectName("modeToggle")
        self.chk_inedia_pain.setFixedHeight(24)
        self.chk_inedia_pain.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_inedia_pain.setToolTip(
            "对应 InediaInfectedAIConfig.json 的 Players.PainSystemIsActive（0/1）。\n"
            "关闭后：Inedia 的疼痛/耳鸣/画面模糊/EOnDamage 伤情覆盖全部停用，\n"
            "伤情表现由 Terje 医疗独立接管，避免「TJ 治完还要再等 Inedia 疼痛消退」。\n"
            "开启 = 1（模组默认），关闭 = 0。三档丧尸难度不受影响。")
        self.chk_inedia_pain.stateChanged.connect(self.on_inedia_pain_changed)
        ph.addWidget(self.chk_inedia_pain)
        self.inedia_pain_hint = QLabel("")
        self.inedia_pain_hint.setObjectName("inediaDesc")
        ph.addWidget(self.inedia_pain_hint, 1)
        lay.addWidget(painrow)

        cards = QHBoxLayout()
        cards.setSpacing(8)
        self.inedia_cards = {}
        for name, label, desc in INEDIA_LEVELS:
            cards.addWidget(self._make_inedia_card(name, label, desc), 1)
        lay.addLayout(cards)

        panel = Panel("参数对照", "28 项核心手感参数 · 未列出的参数任何档位都不改动")
        self.inedia_table = QTableWidget(0, 5)
        self.inedia_table.setObjectName("inediaTable")
        self.inedia_table.setHorizontalHeaderLabels(["参数", "硬核", "中等", "休闲", "当前"])
        self.inedia_table.verticalHeader().setVisible(False)
        self.inedia_table.verticalHeader().setDefaultSectionSize(25)
        self.inedia_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.inedia_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.inedia_table.setAlternatingRowColors(False)
        hh = self.inedia_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2, 3, 4):
            hh.setSectionResizeMode(c, QHeaderView.Fixed)
            self.inedia_table.setColumnWidth(c, 78)
        panel.body.addWidget(self.inedia_table, 1)
        lay.addWidget(panel, 1)
        return page


    # ---------- 钓鱼难度（NY FunFishing / FC FishEquip / Terje Skills） ----------
    def _build_fishing_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        tools = QWidget()
        tools.setFixedHeight(30)
        h = QHBoxLayout(tools)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.fishing_state = QLabel("○ 未检测")
        self.fishing_state.setObjectName("docState")
        h.addWidget(self.fishing_state)
        h.addStretch(1)
        b_init = QPushButton("从 A_Profiles 初始化")
        b_init.setObjectName("subTab")
        b_init.setToolTip("当前档案缺少钓鱼配置时，从 A_Profiles 复制三个配置文件过来（含父目录）")
        b_init.clicked.connect(self.init_fishing_profile)
        h.addWidget(b_init)
        b_restore = QPushButton("还原最新备份")
        b_restore.setObjectName("subTab")
        b_restore.setToolTip("把三个钓鱼配置从各自最新的 .bak 备份还原")
        b_restore.clicked.connect(self.restore_fishing)
        h.addWidget(b_restore)
        lay.addWidget(tools)

        # 目标配置文件夹：默认跟随 CFG 的 -profiles，也可指向别的档案
        sel = QWidget()
        sel.setFixedHeight(30)
        hs = QHBoxLayout(sel)
        hs.setContentsMargins(0, 0, 0, 0)
        hs.setSpacing(6)
        lbl = QLabel("目标配置文件夹")
        lbl.setObjectName("inediaKey")
        hs.addWidget(lbl)
        self.fishing_prof = QComboBox()
        self.fishing_prof.setObjectName("statCombo")
        self.fishing_prof.setFixedHeight(24)
        self.fishing_prof.setMinimumWidth(270)
        self.fishing_prof.setToolTip(
            "这份钓鱼难度写到哪个模组配置文件夹（即 <profiles>\\NY_FunFishing 等三处）。\n"
            "第一项「跟随 CFG」= 用 CFG 页里模组配置输入框当前的值；\n"
            "下拉里的其它项 = DayZServer 目录下已有的模组配置文件夹；\n"
            "带 ✘ 的表示这个档案还缺钓鱼配置，点上方「从 A_Profiles 初始化」补齐。")
        self.fishing_prof.currentIndexChanged.connect(self.on_fishing_profile_changed)
        hs.addWidget(self.fishing_prof)
        b_pick = QPushButton("[>] 浏览")
        b_pick.setObjectName("subTab")
        b_pick.setToolTip("从磁盘挑一个模组配置文件夹当作本次钓鱼难度的目标")
        b_pick.clicked.connect(self.browse_fishing_profile)
        hs.addWidget(b_pick)
        self.fishing_prof_hint = QLabel("")
        self.fishing_prof_hint.setObjectName("inediaDesc")
        self.fishing_prof_hint.setWordWrap(False)
        hs.addWidget(self.fishing_prof_hint, 1)
        lay.addWidget(sel)

        cards = QHBoxLayout()
        cards.setSpacing(8)
        self.fishing_cards = {}
        for name, label, desc in FISH_LEVELS:
            cards.addWidget(self._make_fishing_card(name, label, desc), 1)
        lay.addLayout(cards)

        panel = Panel("参数对照", "NY 小游戏 5 项 · Terje 渔猎 6 项 · 50 种鱼竿损耗；未列出的参数不改动")
        self.fishing_table = QTableWidget(0, 5)
        self.fishing_table.setObjectName("inediaTable")
        self.fishing_table.setHorizontalHeaderLabels(["参数", "硬核", "中等", "休闲", "当前"])
        self.fishing_table.verticalHeader().setVisible(False)
        self.fishing_table.verticalHeader().setDefaultSectionSize(25)
        self.fishing_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.fishing_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.fishing_table.setAlternatingRowColors(False)
        hh = self.fishing_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2, 3, 4):
            hh.setSectionResizeMode(c, QHeaderView.Fixed)
            self.fishing_table.setColumnWidth(c, 88)
        panel.body.addWidget(self.fishing_table, 1)
        lay.addWidget(panel, 1)
        return page

    def _make_fishing_card(self, name, label, desc):
        card = QFrame()
        card.setObjectName("inediaCard")
        card.setAttribute(Qt.WA_StyledBackground, True)
        card.setMinimumHeight(168)
        v = QVBoxLayout(card)
        v.setContentsMargins(11, 10, 11, 10)
        v.setSpacing(7)
        head = QHBoxLayout()
        head.setSpacing(6)
        t = QLabel(label)
        t.setObjectName("inediaTitle")
        head.addWidget(t)
        head.addStretch(1)
        badge = QLabel("")
        badge.setObjectName("inediaBadge")
        head.addWidget(badge)
        v.addLayout(head)
        d = QLabel(desc)
        d.setObjectName("inediaDesc")
        d.setWordWrap(True)
        v.addWidget(d)
        key = QLabel("--")
        key.setObjectName("inediaKey")
        key.setWordWrap(True)
        v.addWidget(key, 1)
        b = QPushButton("应用这一档")
        b.setObjectName("inediaApply")
        b.clicked.connect(lambda: self.apply_fishing_level(name))
        v.addWidget(b)
        self.fishing_cards[name] = {"frame": card, "btn": b, "key": key, "badge": badge}
        return card

    def fishing_target(self):
        """钓鱼难度写到哪个档案：页内选择优先，没选就跟随 CFG 的 -profiles。"""
        ov = (self.cfg.get("fishing_profile") or "").strip()
        return ov or self.resolve_profile_name()

    def _fishing_candidates(self):
        """DayZServer 下可能是模组配置文件夹的目录，供钓鱼页下拉选择。"""
        base = SERVER_EXE.parent
        names = []
        cur = self.resolve_profile_name()
        if cur:
            names.append(cur)
        try:
            for d in sorted(base.iterdir(), key=lambda p: p.name.lower()):
                n = d.name
                if not d.is_dir() or n.startswith((".", "@")) or n in PROFILE_SKIP or n in names:
                    continue
                like = any((d / rel).is_file() for rel in FISH_REL.values())
                if not like:
                    try:
                        like = not any(d.iterdir())   # 空目录也列出，方便先选后初始化
                    except OSError:
                        like = False
                if like:
                    names.append(n)
        except OSError:
            pass
        saved = (self.cfg.get("fishing_profile") or "").strip()
        if saved and saved not in names:
            names.append(saved)
        return names

    def _fill_fishing_profiles(self):
        box = getattr(self, "fishing_prof", None)
        if box is None:
            return
        names = self._fishing_candidates()
        saved = (self.cfg.get("fishing_profile") or "").strip()
        box.blockSignals(True)
        box.clear()
        box.addItem("跟随 CFG（-profiles）", "")
        for n in names:
            ok = not fish_missing(n)
            box.addItem(("✔ " if ok else "✘ ") + n, n)
        idx = box.findData(saved)
        box.setCurrentIndex(idx if idx >= 0 else 0)
        box.blockSignals(False)
        cur = self.fishing_target()
        miss = fish_missing(cur)
        hint = getattr(self, "fishing_prof_hint", None)
        if hint is not None:
            hint.setText(("✘ 缺少 %d 个配置，请先初始化" % len(miss)) if miss
                         else "✔ 三个钓鱼配置齐全")
        for n, info in getattr(self, "fishing_cards", {}).items():
            info["btn"].setEnabled(not miss)

    def on_fishing_profile_changed(self, idx):
        box = getattr(self, "fishing_prof", None)
        if box is None:
            return
        name = box.itemData(idx) or ""
        if (self.cfg.get("fishing_profile") or "") == name:
            self.reload_fishing(quiet=True)
            return
        self.cfg["fishing_profile"] = name
        self.save_config(quiet=True)
        self.log("FISH :: 目标配置文件夹 → %s" % (name or "跟随 CFG"))
        self.reload_fishing(quiet=True)

    def browse_fishing_profile(self):
        d = QFileDialog.getExistingDirectory(
            self, "选择钓鱼难度的目标模组配置文件夹", str(SERVER_EXE.parent))
        if not d:
            self.log("FISH :: 已取消选择目标配置文件夹")
            return
        name = Path(d).name
        self.cfg["fishing_profile"] = name
        self.save_config(quiet=True)
        self._fill_fishing_profiles()
        self.reload_fishing(quiet=True)
        self.log("FISH :: 目标配置文件夹 → %s" % name)

    def init_fishing_profile(self):
        prof = self.fishing_target()
        miss = fish_missing(prof)
        if not miss:
            HackerDialog(self, "无需初始化",
                         "当前档案「%s」的三个钓鱼配置已齐全。\n目录：%s"
                         % (prof, fish_base(prof)), ["知道了"]).exec()
            return
        if prof == DEFAULT_PROFILE:
            HackerDialog(self, "模板档案缺文件",
                         "当前目标就是模板档案 %s，但它自身缺少钓鱼配置：\n%s\n\n"
                         "请先确认 A_Profiles 下三份配置齐全，再初始化其它档案。"
                         % (DEFAULT_PROFILE, ", ".join(miss)), ["知道了"]).exec()
            return
        dlg = HackerDialog(
            self, "初始化钓鱼配置",
            "将把 %s 下的三个钓鱼配置复制到档案「%s」：\n%s\n\n%s\n\n"
            "只复制缺失/已有的这三份文件，不改动其它内容。"
            % (DEFAULT_PROFILE, prof, fish_base(prof),
               "\n".join("  · " + FISH_REL[k] for k in miss)),
            ["初始化", "取消"], default_index=0)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("FISH :: 已取消初始化")
            return
        try:
            done = fish_init(prof, DEFAULT_PROFILE)
        except Exception as e:
            self.log("FISH :: 初始化失败 %s" % e)
            HackerDialog(self, "初始化失败", str(e), ["知道了"]).exec()
            return
        self.log("FISH :: 已初始化 %d 个文件 → %s" % (len(done), prof))
        self.reload_fishing(quiet=True)

    def restore_fishing(self):
        prof = self.fishing_target()
        if fish_missing(prof):
            HackerDialog(self, "无法还原", "当前档案缺少钓鱼配置，请先初始化。", ["知道了"]).exec()
            return
        dlg = HackerDialog(
            self, "还原钓鱼配置",
            "把档案「%s」的三个钓鱼配置从各自最新的 .bak 备份还原。\n"
            "会覆盖当前三份文件的改动。" % prof,
            ["还原", "取消"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("FISH :: 已取消还原")
            return
        try:
            done = fish_restore(prof)
        except Exception as e:
            self.log("FISH :: 还原失败 %s" % e)
            return
        self.log("FISH :: 已还原 %d 个文件（可能没有备份）" % len(done))
        self.reload_fishing(quiet=True)

    def reload_fishing(self, quiet=False):
        """读目标档案 + 判定当前档位，刷新状态标签、卡片高亮与对照表。"""
        self._fill_fishing_profiles()
        prof = self.fishing_target()
        miss = fish_missing(prof)
        st = getattr(self, "fishing_state", None)
        if st is None:
            return
        if miss:
            st.setText("✘ 缺少 %d 个配置" % len(miss))
            st.setStyleSheet("color:#e5484d;")
            st.setToolTip("%s\n缺少：%s\n点「从 A_Profiles 初始化」补齐。"
                          % (fish_base(prof), ", ".join(miss)))
            for info in getattr(self, "fishing_cards", {}).values():
                info["badge"].setText("")
                info["key"].setText("--")
                info["frame"].setProperty("on", "0")
                info["frame"].style().unpolish(info["frame"])
                info["frame"].style().polish(info["frame"])
                info["btn"].setEnabled(False)
            if getattr(self, "fishing_table", None) is not None:
                self.fishing_table.setRowCount(0)
            if not quiet:
                self.log("FISH :: 未找到完整配置 %s" % fish_base(prof))
            return

        lvl = fish_probe(prof)
        lv_name = {"hard": "硬核", "medium": "中等", "easy": "休闲",
                   "custom": "自定义"}.get(lvl, "未检测")
        st.setText("● 当前：%s" % lv_name)
        st.setStyleSheet("color:#3fbf8f;" if lvl != "custom" else "color:#f0b429;")
        st.setToolTip(str(fish_base(prof)))

        for name, info in getattr(self, "fishing_cards", {}).items():
            on = (name == lvl)
            info["badge"].setText("● 当前" if on else "")
            info["frame"].setProperty("on", "1" if on else "0")
            info["frame"].style().unpolish(info["frame"])
            info["frame"].style().polish(info["frame"])
            info["btn"].setEnabled(True)
            p, tj = FISH_NY[name], FISH_TERJE[name]
            info["key"].setText(
                "命中 %d · 绿区 %g%% · 扫描 %.1fs\n钓中率 %g · 竿损 %d"
                % (p["PerfectStrikes"], p["GreenZoneWidthPercent"],
                   p["SweepDurationMs"] / 1000.0,
                   tj["FishingOverrideBaseCatchChance"], tj["FishingOverrideRodDamage"]))

        # 对照表：参数 / 硬核 / 中等 / 休闲 / 当前
        rows = []
        for key in ("PerfectStrikes", "SweepDurationMs", "GreenZoneWidthPercent",
                    "ZoneWidthOffsetPercent", "ImprovisedRodDifficultyPercent"):
            rows.append((key, [FISH_NY[n][key] for n in ("hard", "medium", "easy")], "ny"))
        for key in ("FishingOverrideBaseCatchChance", "FishingOverrideRodDamage",
                    "FishingOverrideHookDamage", "FishingOverrideKnifeDamage",
                    "FishingOverrideFilletMinQuantity", "FishingOverrideSkinningTime"):
            rows.append((key, [FISH_TERJE[n][key] for n in ("hard", "medium", "easy")], "terje"))
        rows.append(("damageRod", ["原版值", "原值÷2(最低2)", "全部=1"], "fc"))

        cur_ny = {}
        try:
            cur_ny = json.loads(fish_files(prof)["ny"].read_text(encoding="utf-8"))
        except Exception:
            pass
        cur_tj = ""
        try:
            cur_tj = fish_files(prof)["terje"].read_text(encoding="utf-8")
        except Exception:
            pass
        tbl = getattr(self, "fishing_table", None)
        if tbl is not None:
            tbl.setRowCount(len(rows))
            for i, (key, vals, src) in enumerate(rows):
                it_name = QTableWidgetItem(FISH_PARAM_LABEL.get(key, key))
                it_name.setToolTip(key)
                tbl.setItem(i, 0, it_name)
                for c, v in enumerate(vals, 1):
                    it = QTableWidgetItem(self._num(v))
                    it.setTextAlignment(Qt.AlignCenter)
                    tbl.setItem(i, c, it)
                if src == "ny":
                    cv = cur_ny.get(key)
                elif src == "terje":
                    m = re.search(r"Skills\." + re.escape(key) + r"\s*=\s*([^;]+)", cur_tj)
                    cv = m.group(1).strip() if m else None
                else:
                    cv = "见配置"
                tbl.setItem(i, 4, QTableWidgetItem(str(cv) if cv is not None else "--"))

    def apply_fishing_level(self, name):
        prof = self.fishing_target()
        miss = fish_missing(prof)
        if miss:
            HackerDialog(
                self, "缺少配置",
                "档案「%s」缺少：\n%s\n\n请先点上方「从 A_Profiles 初始化」。"
                % (prof, "\n".join(FISH_REL[k] for k in miss)), ["知道了"]).exec()
            return
        label = FISH_LABEL.get(name, name)
        running = self.server_proc is not None and self.server_proc.poll() is None
        body = ("目标档案：%s\n目录：%s\n\n将写入「%s」档：\n"
                "  · NY 小游戏 5 项\n  · Terje 渔猎 6 项\n  · 50 种鱼竿损耗\n"
                "写入前会自动留 .bak 备份。\n%s"
                % (prof, fish_base(prof), label,
                   "\n服务端正在运行：本次改动要重启服务端才生效。" if running else ""))
        dlg = HackerDialog(self, "切换钓鱼难度 · " + label, body, ["应用", "取消"], default_index=0)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("FISH :: 已取消，未改动配置")
            return
        try:
            backed, impacted = fish_apply(prof, name, do_backup=True)
        except Exception as e:
            self.log("FISH :: 写入失败 %s" % e)
            HackerDialog(self, "写入失败", "目标：%s\n\n错误：%s" % (fish_base(prof), e),
                         ["知道了"]).exec()
            return
        self.log("FISH :: 已切换到 %s → %s（%d 项，备份 %d 份）"
                 % (label, prof, impacted, len(backed)))
        self.reload_fishing(quiet=True)


    # ---------- Terje 设置（Core / Skills / Medicine 三档预设 + 参数微调） ----------
    def _build_terje_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        tools = QWidget()
        tools.setFixedHeight(30)
        h = QHBoxLayout(tools)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.terje_state = QLabel("○ 未检测")
        self.terje_state.setObjectName("docState")
        h.addWidget(self.terje_state)
        self.terje_dirty = QLabel("")
        self.terje_dirty.setObjectName("docState")
        h.addWidget(self.terje_dirty)
        h.addStretch(1)
        b_restore = QPushButton("还原最新备份")
        b_restore.setObjectName("subTab")
        b_restore.setToolTip("把 Core / Skills / Medicine 三份配置从各自最新的 .bak 备份还原")
        b_restore.clicked.connect(self.restore_terje_backup)
        h.addWidget(b_restore)
        b_reload = QPushButton("重新载入")
        b_reload.setObjectName("subTab")
        b_reload.setToolTip("丢弃未应用的改动，按磁盘当前内容重读三份 Terje 配置")
        b_reload.clicked.connect(lambda: self.reload_terje(quiet=True))
        h.addWidget(b_reload)
        self.btn_terje_apply = QPushButton("应用更改")
        self.btn_terje_apply.setObjectName("primary")
        self.btn_terje_apply.setFixedWidth(88)
        self.btn_terje_apply.setToolTip("把下方表单当前值写入 TerjeSettings 三份配置（写前自动留 .bak 备份）")
        self.btn_terje_apply.clicked.connect(self.apply_terje_changes)
        h.addWidget(self.btn_terje_apply)
        lay.addWidget(tools)

        # 目标配置文件夹：默认跟随 CFG 的 -profiles，也可指向别的档案
        sel = QWidget()
        sel.setFixedHeight(30)
        hs = QHBoxLayout(sel)
        hs.setContentsMargins(0, 0, 0, 0)
        hs.setSpacing(6)
        lbl = QLabel("目标配置文件夹")
        lbl.setObjectName("inediaKey")
        hs.addWidget(lbl)
        self.terje_prof = QComboBox()
        self.terje_prof.setObjectName("statCombo")
        self.terje_prof.setFixedHeight(24)
        self.terje_prof.setMinimumWidth(270)
        self.terje_prof.setToolTip(
            "这份 Terje 设置写到哪个模组配置文件夹（即 <profiles>\\TerjeSettings\\*.cfg）。\n"
            "第一项「跟随 CFG」= 用 CFG 页里模组配置输入框当前的值；\n"
            "下拉里的其它项 = DayZServer 下已有 TerjeSettings 的档案文件夹；\n"
            "带 ✘ 的表示这个档案缺 Core.cfg / Skills.cfg / Medicine.cfg。")
        self.terje_prof.currentIndexChanged.connect(self.on_terje_profile_changed)
        hs.addWidget(self.terje_prof)
        b_pick = QPushButton("[>] 浏览")
        b_pick.setObjectName("subTab")
        b_pick.setToolTip("从磁盘挑一个模组配置文件夹（如 DayZServer\\A_Profiles）当作本次 Terje 设置的目标")
        b_pick.clicked.connect(self.browse_terje_profile)
        hs.addWidget(b_pick)
        self.terje_prof_hint = QLabel("")
        self.terje_prof_hint.setObjectName("inediaDesc")
        self.terje_prof_hint.setWordWrap(False)
        hs.addWidget(self.terje_prof_hint, 1)
        lay.addWidget(sel)

        # 三档卡片：点「套用这一档」只把预设填进下方表单（预览），点「应用更改」才写盘
        cards = QHBoxLayout()
        cards.setSpacing(8)
        self.terje_cards = {}
        summaries = {
            "casual": "经验 ×3 · 感染↓↓ · 击倒终结 5 次",
            "standard": "全部恢复 [default] 默认值",
            "hardcore": "经验 ×0.5 · 感染↑↑ · 击倒终结 2 次",
        }
        for name, label, sub, desc in TERJE_TIERS:
            cards.addWidget(self._make_terje_card(name, label, sub, desc, summaries.get(name, "")), 1)
        lay.addLayout(cards)

        panel = Panel("关键参数微调",
                      "%d 项 · %d 组 · 未列出的设置项任何档位都不改动" % (len(TERJE_ITEMS), len(TERJE_GROUPS)))
        self.terje_search = QLineEdit()
        self.terje_search.setObjectName("cfgSearch")
        self.terje_search.setPlaceholderText("搜索参数：中文名 / 键名 / 说明（如 经验、感染、Medicine.）")
        self.terje_search.setFixedHeight(28)
        self.terje_search.setClearButtonEnabled(True)
        self.terje_search.textChanged.connect(self._filter_terje_rows)
        panel.body.addWidget(self.terje_search)

        scroll = QScrollArea()
        scroll.setObjectName("terjeScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.terje_scroll = scroll
        holder = QWidget()
        holder.setObjectName("cfgHolder")
        form = QVBoxLayout(holder)
        form.setContentsMargins(6, 4, 10, 8)
        form.setSpacing(2)
        self.terje_controls = {}
        self.terje_default_labels = {}
        self.terje_row_widgets = {}
        self.terje_group_widgets = {}
        for g in TERJE_GROUPS:
            gl = QLabel(g)
            gl.setObjectName("cfgGroup")
            gl.setStyleSheet("padding-top: 6px;")
            form.addWidget(gl)
            self.terje_group_widgets[g] = gl
            for it in TERJE_ITEMS:
                if it.group != g:
                    continue
                form.addWidget(self._make_terje_row(it))
        form.addStretch(1)
        scroll.setWidget(holder)
        panel.body.addWidget(scroll, 1)
        lay.addWidget(panel, 1)
        return page

    def _make_terje_row(self, it):
        row = QWidget()
        row.setFixedHeight(26)
        h = QHBoxLayout(row)
        h.setContentsMargins(4, 0, 0, 0)
        h.setSpacing(8)
        tip = it.key + ("\n" + it.desc if it.desc else "")
        lbl = QLabel(it.label)
        lbl.setObjectName("cfgLabel")
        lbl.setToolTip(tip)
        h.addWidget(lbl, 1)
        d = QLabel("默认 --")
        d.setObjectName("cfgKey")
        d.setFixedWidth(92)
        d.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(d)
        self.terje_default_labels[it.key] = d
        if it.is_bool:
            ctl = QCheckBox()
            ctl.setToolTip(tip)
            ctl.setFixedWidth(88)
            ctl.toggled.connect(self._terje_on_edited)
            h.addWidget(ctl)
        elif it.decimals == 0:
            ctl = QSpinBox()
            ctl.setObjectName("cfgInput")
            ctl.setRange(int(it.lo), int(it.hi))
            ctl.setSingleStep(max(1, int(it.step)))
            ctl.setFixedWidth(88)
            ctl.setAlignment(Qt.AlignmentFlag.AlignRight)
            ctl.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            ctl.setToolTip(tip)
            ctl.valueChanged.connect(self._terje_on_edited)
            h.addWidget(ctl)
        else:
            ctl = QDoubleSpinBox()
            ctl.setObjectName("cfgInput")
            ctl.setDecimals(int(it.decimals))
            ctl.setRange(float(it.lo), float(it.hi))
            ctl.setSingleStep(float(it.step))
            ctl.setFixedWidth(88)
            ctl.setAlignment(Qt.AlignmentFlag.AlignRight)
            ctl.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            ctl.setToolTip(tip)
            ctl.valueChanged.connect(self._terje_on_edited)
            h.addWidget(ctl)
        self.terje_controls[it.key] = ctl
        self.terje_row_widgets[it.key] = row
        return row

    def _make_terje_card(self, name, label, sub, desc, summary):
        card = QFrame()
        card.setObjectName("inediaCard")
        card.setAttribute(Qt.WA_StyledBackground, True)
        card.setMinimumHeight(132)
        v = QVBoxLayout(card)
        v.setContentsMargins(11, 8, 11, 8)
        v.setSpacing(3)
        head = QHBoxLayout()
        head.setSpacing(6)
        t = QLabel(label)
        t.setObjectName("inediaTitle")
        head.addWidget(t)
        st = QLabel(sub)
        st.setObjectName("inediaDesc")
        head.addWidget(st)
        head.addStretch(1)
        badge = QLabel("")
        badge.setObjectName("inediaBadge")
        head.addWidget(badge)
        v.addLayout(head)
        d = QLabel(desc)
        d.setObjectName("inediaDesc")
        d.setWordWrap(True)
        v.addWidget(d)
        key = QLabel(summary)
        key.setObjectName("inediaKey")
        key.setWordWrap(True)
        v.addWidget(key, 1)
        b = QPushButton("套用这一档")
        b.setObjectName("inediaApply")
        b.setToolTip("把「%s」档的预设值填进下方表单（只预览、不写盘），确认后再点右上角「应用更改」" % label)
        b.clicked.connect(lambda: self.preview_terje_tier(name))
        v.addWidget(b)
        self.terje_cards[name] = {"frame": card, "btn": b, "key": key, "badge": badge}
        return card

    def _filter_terje_rows(self, text):
        q = (text or "").strip().lower()
        vis = set()
        for it in TERJE_ITEMS:
            row = self.terje_row_widgets.get(it.key)
            if row is None:
                continue
            hay = (it.label + " " + it.key + " " + it.desc).lower()
            show = (not q) or (q in hay)
            row.setVisible(show)
            if show:
                vis.add(it.key)
        for g, gl in self.terje_group_widgets.items():
            gl.setVisible(any(it.group == g and it.key in vis for it in TERJE_ITEMS))

    def terje_target(self):
        """Terje 设置写到哪个档案：页内选择优先，没选就跟随 CFG 的 -profiles。"""
        ov = (self.cfg.get("terje_profile") or "").strip()
        return ov or self.resolve_profile_name()

    def _terje_candidates(self):
        """DayZServer 下含 TerjeSettings 的模组配置文件夹，供 Terje 页下拉选择。"""
        base = SERVER_EXE.parent
        names = []
        cur = self.resolve_profile_name()
        if cur:
            names.append(cur)
        try:
            for d in sorted(base.iterdir(), key=lambda p: p.name.lower()):
                n = d.name
                if not d.is_dir() or n.startswith((".", "@")) or n in PROFILE_SKIP or n in names:
                    continue
                if (d / TERJE_DIR).is_dir():
                    names.append(n)
        except OSError:
            pass
        saved = (self.cfg.get("terje_profile") or "").strip()
        if saved and saved not in names:
            names.append(saved)
        return names

    def _fill_terje_profiles(self):
        box = getattr(self, "terje_prof", None)
        if box is None:
            return
        names = self._terje_candidates()
        saved = (self.cfg.get("terje_profile") or "").strip()
        box.blockSignals(True)
        box.clear()
        box.addItem("跟随 CFG（-profiles）", "")
        for n in names:
            ok = not terje_missing(n)
            box.addItem(("✔ " if ok else "✘ ") + n, n)
        idx = box.findData(saved)
        box.setCurrentIndex(idx if idx >= 0 else 0)
        box.blockSignals(False)
        cur = self.terje_target()
        miss = terje_missing(cur)
        hint = getattr(self, "terje_prof_hint", None)
        if hint is not None:
            hint.setText(("✘ 缺少 %d 个配置" % len(miss)) if miss
                         else "✔ Terje 三份配置齐全")

    def on_terje_profile_changed(self, idx):
        box = getattr(self, "terje_prof", None)
        if box is None:
            return
        name = box.itemData(idx) or ""
        if (self.cfg.get("terje_profile") or "") == name:
            self.reload_terje(quiet=True)
            return
        self.cfg["terje_profile"] = name
        self.save_config(quiet=True)
        self.log("TERJE :: 目标配置文件夹 → %s" % (name or "跟随 CFG"))
        self.reload_terje(quiet=True)

    def browse_terje_profile(self):
        d = QFileDialog.getExistingDirectory(
            self, "选择 Terje 设置的目标模组配置文件夹（如 A_Profiles）", str(SERVER_EXE.parent))
        if not d:
            self.log("TERJE :: 已取消选择目标配置文件夹")
            return
        p = Path(d)
        name = p.parent.name if p.name == TERJE_DIR else p.name
        self.cfg["terje_profile"] = name
        self.save_config(quiet=True)
        self._fill_terje_profiles()
        self.reload_terje(quiet=True)
        self.log("TERJE :: 目标配置文件夹 → %s" % name)

    def _terje_sync_controls(self, entries):
        """按文件当前值填表单（blockSignals）；范围按文件值放宽，避免被 clamp 成假改动。"""
        for it in TERJE_ITEMS:
            e = entries.get(it.key)
            dlab = self.terje_default_labels.get(it.key)
            ctl = self.terje_controls.get(it.key)
            if ctl is None:
                continue
            ctl.blockSignals(True)
            if e is None:
                if dlab is not None:
                    dlab.setText("默认 --")
                ctl.setEnabled(False)
                if it.is_bool:
                    ctl.setChecked(False)
                else:
                    ctl.setValue(0)
            else:
                if dlab is not None:
                    dlab.setText("默认 " + (e["default"] or "--"))
                ctl.setEnabled(True)
                val = e["value"]
                if it.is_bool:
                    ctl.setChecked(str(val).strip().lower() in ("true", "1", "yes"))
                else:
                    num = _terje_num(val)
                    if num is None:
                        num = _terje_num(e["default"])
                    if num is None:
                        num = float(it.lo)
                    if it.decimals == 0:
                        iv = int(round(num))
                        ctl.setRange(min(int(it.lo), iv), max(int(it.hi), iv))
                        ctl.setValue(iv)
                    else:
                        ctl.setRange(min(float(it.lo), num), max(float(it.hi), num))
                        ctl.setValue(num)
            ctl.blockSignals(False)

    def _terje_form_values(self):
        out = {}
        for it in TERJE_ITEMS:
            ctl = self.terje_controls.get(it.key)
            if ctl is None or not ctl.isEnabled():
                continue
            if it.is_bool:
                out[it.key] = "true" if ctl.isChecked() else "false"
            elif it.decimals == 0:
                out[it.key] = str(int(ctl.value()))
            else:
                out[it.key] = terje_fmt_value(ctl.value(), "float")
        return out

    def _terje_set_highlight(self, cards_on):
        for name, info in getattr(self, "terje_cards", {}).items():
            badge = cards_on.get(name, "")
            info["badge"].setText(badge)
            info["frame"].setProperty("on", "1" if badge else "0")
            info["frame"].style().unpolish(info["frame"])
            info["frame"].style().polish(info["frame"])

    def _terje_on_edited(self, *_args):
        """表单变化：重算「未应用改动」数量与预览档位高亮。"""
        if getattr(self, "_terje_refreshing", False):
            return
        entries = getattr(self, "_terje_entries", None)
        if not entries:
            return
        vals = self._terje_form_values()
        dirty = [k for k, v in vals.items()
                 if k in entries and not terje_same(v, entries[k]["value"])]
        # 表单值匹配哪一档（不匹配 = 自定义微调）
        tier = ""
        for tid, _label, _sub, _desc in TERJE_TIERS:
            ok = True
            for it in TERJE_ITEMS:
                e = entries.get(it.key)
                if e is None or it.key not in vals:
                    continue
                if not terje_same(vals[it.key], terje_target(tid, it.key, e["default"], e["kind"])):
                    ok = False
                    break
            if ok:
                tier = tid
                break
        file_tier = getattr(self, "_terje_file_tier", "")
        cards_on = {}
        if tier:
            if tier == file_tier and not dirty:
                cards_on[tier] = "● 当前"
            else:
                cards_on[tier] = "● 预览"
        elif file_tier:
            pass
        self._terje_set_highlight(cards_on)
        dl = getattr(self, "terje_dirty", None)
        btn = getattr(self, "btn_terje_apply", None)
        if dl is not None:
            if dirty:
                dl.setText("未应用 %d 项改动" % len(dirty))
                dl.setStyleSheet("color:#f0b429;")
            else:
                dl.setText("与文件一致")
                dl.setStyleSheet("color:#3fbf8f;")
            dl.setToolTip("改动项：" + "、".join(dirty[:20]) + ("…" if len(dirty) > 20 else "")
                          if dirty else "表单当前值与磁盘上的三份配置一致")
        if btn is not None:
            btn.setEnabled(bool(dirty))

    def reload_terje(self, quiet=False):
        """读目标档案三份 cfg：刷新状态、卡片高亮与 58 项表单。"""
        self._fill_terje_profiles()
        prof = self.terje_target()
        miss = terje_missing(prof)
        st = getattr(self, "terje_state", None)
        if st is None:
            return
        self._terje_refreshing = True
        try:
            if miss:
                self._terje_entries = {}
                self._terje_file_tier = ""
                st.setText("✘ 缺少 %d 个配置" % len(miss))
                st.setStyleSheet("color:#e5484d;")
                st.setToolTip("%s\n缺少：%s\n该档案没有 TerjeSettings，请确认目标配置文件夹是否正确。"
                              % (terje_base(prof), ", ".join(miss)))
                self._terje_sync_controls({})
                self._terje_set_highlight({})
                dl = getattr(self, "terje_dirty", None)
                if dl is not None:
                    dl.setText("")
                    dl.setStyleSheet("")
                    dl.setToolTip("")
                btn = getattr(self, "btn_terje_apply", None)
                if btn is not None:
                    btn.setEnabled(False)
                for info in getattr(self, "terje_cards", {}).values():
                    info["btn"].setEnabled(False)
                if not quiet:
                    self.log("TERJE :: 未找到完整配置 %s" % terje_base(prof))
                return
            entries = terje_read_all(terje_base(prof))
            if not entries:
                st.setText("○ 未检测")
                st.setStyleSheet("color:#e5484d;")
                st.setToolTip("%s\n三份 cfg 均无法解析出配置项。" % terje_base(prof))
                if not quiet:
                    self.log("TERJE :: 配置解析为空 %s" % terje_base(prof))
                return
            lvl = terje_detect(entries)
            lv_name = {"casual": "休闲", "standard": "标准", "hardcore": "硬核",
                       "custom": "自定义"}.get(lvl, "未检测")
            self._terje_entries = entries
            self._terje_file_tier = lvl if lvl != "custom" else ""
            st.setText("● 当前：%s" % lv_name)
            st.setStyleSheet("color:#3fbf8f;" if lvl != "custom" else "color:#f0b429;")
            st.setToolTip("%s\n共读取 %d 项（其中关键项 %d 项）"
                          % (terje_base(prof), len(entries),
                             sum(1 for it in TERJE_ITEMS if it.key in entries)))
            self._terje_sync_controls(entries)
            for info in getattr(self, "terje_cards", {}).values():
                info["btn"].setEnabled(True)
            sc = getattr(self, "terje_scroll", None)
            if sc is not None:
                sc.verticalScrollBar().setValue(0)     # 进入页面 / 重载后回到表单顶部
        finally:
            self._terje_refreshing = False
        self._terje_on_edited()

    def preview_terje_tier(self, tier):
        """把某一档预设填进表单（只预览、不写盘）。"""
        entries = getattr(self, "_terje_entries", None)
        if not entries:
            return
        label = TERJE_LABEL.get(tier, tier)
        self._terje_refreshing = True
        try:
            for it in TERJE_ITEMS:
                e = entries.get(it.key)
                ctl = self.terje_controls.get(it.key)
                if e is None or ctl is None or not ctl.isEnabled():
                    continue
                want = terje_target(tier, it.key, e["default"], e["kind"])
                ctl.blockSignals(True)
                if it.is_bool:
                    ctl.setChecked(str(want).strip().lower() in ("true", "1", "yes"))
                else:
                    num = _terje_num(want)
                    if num is not None:
                        if it.decimals == 0:
                            iv = int(round(num))
                            ctl.setRange(min(ctl.minimum(), iv), max(ctl.maximum(), iv))
                            ctl.setValue(iv)
                        else:
                            ctl.setRange(min(ctl.minimum(), num), max(ctl.maximum(), num))
                            ctl.setValue(num)
                ctl.blockSignals(False)
        finally:
            self._terje_refreshing = False
        self.log("TERJE :: 已预览「%s」档（未写盘）" % label)
        self._terje_on_edited()

    def apply_terje_changes(self):
        prof = self.terje_target()
        miss = terje_missing(prof)
        if miss:
            HackerDialog(self, "缺少配置",
                         "档案「%s」缺少：\n%s\n\n请确认目标配置文件夹是否正确。"
                         % (prof, "\n".join(TERJE_DIR + "/" + f for f in miss)),
                         ["知道了"]).exec()
            return
        entries = getattr(self, "_terje_entries", None) or {}
        vals = self._terje_form_values()
        if not entries or not vals:
            return
        changes = [(k, entries[k]["value"], v) for k, v in vals.items()
                   if k in entries and not terje_same(entries[k]["value"], v)]
        if not changes:
            HackerDialog(self, "没有改动",
                         "当前表单与磁盘上的三份 Terje 配置一致，无需写入。",
                         ["知道了"]).exec()
            return
        running = self.server_proc is not None and self.server_proc.poll() is None
        lines = []
        for k, old, new in changes[:8]:
            it = TERJE_BY_KEY.get(k)
            lines.append("  · %s：%s → %s" % (it.label if it else k, old, new))
        if len(changes) > 8:
            lines.append("  … 等共 %d 项" % len(changes))
        body = ("目标档案：%s\n目录：%s\n\n将写入 %d 项改动：\n%s\n\n"
                "写入前会自动留 .bak 备份；只替换值，注释/格式保持不变。\n%s"
                % (prof, terje_base(prof), len(changes), "\n".join(lines),
                   "\n服务端正在运行：本次改动要重启服务端才生效。" if running else ""))
        dlg = HackerDialog(self, "应用 Terje 设置改动", body, ["应用", "取消"], default_index=0)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("TERJE :: 已取消，未改动配置")
            return
        try:
            chg, missing, backups, written = terje_apply(terje_base(prof), vals)
        except Exception as e:
            self.log("TERJE :: 写入失败 %s" % e)
            HackerDialog(self, "写入失败", "目标：%s\n\n错误：%s" % (terje_base(prof), e),
                         ["知道了"]).exec()
            return
        self.log("TERJE :: 已写入 %d 项改动 → %s（文件 %d 个，备份 %d 份）"
                 % (len(chg), prof, len(written), len(backups)))
        if missing:
            self.log("TERJE :: 以下键在配置文件中不存在，未写入：%s" % ", ".join(missing))
            HackerDialog(self, "部分键未找到",
                         "有 %d 个键在三份 cfg 里找不到，已跳过：\n%s"
                         % (len(missing), "\n".join("  · " + k for k in missing)),
                         ["知道了"]).exec()
        self.reload_terje(quiet=True)

    def restore_terje_backup(self):
        prof = self.terje_target()
        if terje_missing(prof):
            HackerDialog(self, "无法还原",
                         "档案「%s」缺少 Terje 配置：\n%s" % (prof, ", ".join(terje_missing(prof))),
                         ["知道了"]).exec()
            return
        dlg = HackerDialog(
            self, "还原 Terje 配置",
            "把档案「%s」的三份 Terje 配置从各自最新的 .bak 备份还原。\n"
            "会覆盖当前三份文件的改动。" % prof,
            ["还原", "取消"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("TERJE :: 已取消还原")
            return
        try:
            done = terje_restore(prof)
        except Exception as e:
            self.log("TERJE :: 还原失败 %s" % e)
            return
        self.log("TERJE :: 已从备份还原 %d 个文件：%s" % (len(done), ", ".join(done) or "无备份"))
        self.reload_terje(quiet=True)


    # ---------- 中央经济参数页（db/globals.xml，与地图绑定） ----------
    def _build_globals_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        # 工具行：状态 + 重新载入 + 保存
        tools = QWidget()
        tools.setFixedHeight(30)
        h = QHBoxLayout(tools)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.globals_state = QLabel("○ 未载入")
        self.globals_state.setObjectName("docState")
        h.addWidget(self.globals_state)
        h.addStretch(1)
        b_reload = QPushButton("重新载入")
        b_reload.setObjectName("subTab")
        b_reload.setToolTip("重新读取当前地图的 db/globals.xml")
        b_reload.clicked.connect(self.reload_globals)
        h.addWidget(b_reload)
        b_save = QPushButton("保存")
        b_save.setObjectName("primary")
        b_save.setFixedWidth(70)
        b_save.setToolTip("把可视化改动写入 db/globals.xml（自动留 .bak 备份）")
        b_save.clicked.connect(self.save_globals_visual)
        h.addWidget(b_save)
        lay.addWidget(tools)

        # 读取文件行：默认跟随当前地图，可手动指定
        dirrow = QWidget()
        dh = QHBoxLayout(dirrow)
        dh.setContentsMargins(0, 0, 0, 0)
        dh.setSpacing(8)
        k = QLabel("读取文件:")
        k.setObjectName("statLabel")
        k.setFixedWidth(88)
        k.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.globals_path_label = QLabel("未载入")
        self.globals_path_label.setObjectName("statValue")
        self.globals_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        b_open = QPushButton("打开目录")
        b_open.setObjectName("cfg")
        b_open.setFixedWidth(86)
        b_open.setToolTip("在资源管理器里打开 globals.xml 所在目录")
        b_open.clicked.connect(self.open_globals_dir)
        b_change = QPushButton("更换")
        b_change.setFixedWidth(86)
        b_change.setToolTip("默认跟随当前地图（换地图自动切换）；也可手动指定某个 globals.xml")
        b_change.clicked.connect(self.choose_globals_path)
        b_follow = QPushButton("跟随地图")
        b_follow.setObjectName("cfg")
        b_follow.setFixedWidth(86)
        b_follow.setToolTip("清除手动指定的路径，回到「跟随当前地图」模式")
        b_follow.clicked.connect(self.follow_globals_mission)
        dh.addWidget(k)
        dh.addWidget(self.globals_path_label, 1)
        dh.addWidget(b_open)
        dh.addWidget(b_change)
        dh.addWidget(b_follow)
        lay.addWidget(dirrow)

        self.globals_path_hint = QLabel("")
        self.globals_path_hint.setObjectName("sub")
        self.globals_path_hint.setWordWrap(True)
        lay.addWidget(self.globals_path_hint)

        # 搜索
        self.globals_search = QLineEdit()
        self.globals_search.setObjectName("cfgSearch")
        self.globals_search.setPlaceholderText("搜索参数：中文名 / 键名（如 丧尸、Cleanup、留存）")
        self.globals_search.setFixedHeight(28)
        self.globals_search.setClearButtonEnabled(True)
        self.globals_search.textChanged.connect(self._filter_globals_visual)
        lay.addWidget(self.globals_search)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setObjectName("cfgHolder")
        holder.setAttribute(Qt.WA_StyledBackground, True)
        self.globals_grid = QGridLayout(holder)
        self.globals_grid.setContentsMargins(2, 2, 10, 8)
        self.globals_grid.setHorizontalSpacing(12)
        self.globals_grid.setVerticalSpacing(0)
        scroll.setWidget(holder)
        lay.addWidget(scroll, 1)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        b_hint = QLabel("改的是服务端 <地图>/db/globals.xml，改动重启服务端后生效")
        b_hint.setObjectName("sub")
        foot.addWidget(b_hint)
        foot.addStretch(1)
        self.globals_count_label = QLabel("")
        self.globals_count_label.setObjectName("docState")
        foot.addWidget(self.globals_count_label)
        lay.addLayout(foot)

        self.globals_widgets = {}
        self.globals_values = {}
        self.globals_types = {}
        self.globals_path = None
        return page

    def _globals_default_path(self):
        """跟随当前地图：mpmissions/<地图>/db/globals.xml。"""
        mission = (self.mission_combo.currentText() or "").strip() \
            or str(self.cfg.get("mission", "") or "")
        if not mission:
            return None
        return missions_root() / mission / "db" / "globals.xml"

    def _globals_path(self):
        over = str(self.cfg.get("globals_path") or "").strip()
        if over:
            return Path(over)
        return self._globals_default_path()

    def reload_globals(self, quiet=False):
        p = self._globals_path()
        self.globals_path = p
        if p is None:
            self.globals_state.setText("✘ 未选择地图")
            self.globals_path_label.setText("（无）")
            self.globals_path_hint.setText("当前没有可选地图：先在「CFG设置 → 更换地图」里选一个，或点「更换」手动指定 globals.xml。")
            self._clear_globals_grid()
            return
        if not p.is_file():
            self.globals_state.setText("✘ 文件不存在")
            self.globals_path_label.setText(str(p))
            self.globals_path_label.setToolTip(str(p))
            self.globals_path_hint.setText("没有找到 %s：换一张地图，或点「更换」手动指定。" % p.name)
            self._clear_globals_grid()
            if not quiet:
                self.log("GLOBALS :: 未找到 %s" % p)
            return
        self.globals_values, self.globals_types, _ = load_globals(p)
        self.globals_path_label.setText(str(p))
        self.globals_path_label.setToolTip(str(p))
        self.globals_path_hint.setText("")
        self._render_globals_fields()
        if not quiet:
            self.log("GLOBALS :: 已载入 %s（%d 个参数）" % (p.name, len(self.globals_values)))

    def _clear_globals_grid(self):
        if not hasattr(self, "globals_grid"):
            return
        while self.globals_grid.count():
            it = self.globals_grid.takeAt(0)
            w = it.widget()
            if w:
                w.setParent(None)
        self.globals_widgets.clear()
        if hasattr(self, "globals_count_label"):
            self.globals_count_label.setText("")

    def _make_globals_control(self, spec, val_str):
        if spec.kind == "bool":
            w = QCheckBox("启用" if val_str == "1" else "关闭")
            w.setChecked(val_str == "1")
            w.setToolTip(spec.hint)
            w.toggled.connect(lambda checked, b=w: b.setText("启用" if checked else "关闭"))
        elif spec.kind == "int":
            w = QSpinBox()
            w.setRange(int(spec.minimum), int(spec.maximum))
            try:
                w.setValue(int(val_str))
            except (TypeError, ValueError):
                pass
            w.setToolTip(spec.hint)
        else:  # float：0~1 损耗用两位小数，避免 0.82 被四舍五入成 0.8
            w = QDoubleSpinBox()
            w.setRange(spec.minimum, spec.maximum)
            w.setDecimals(2)
            w.setSingleStep(0.01)
            try:
                w.setValue(float(val_str))
            except (TypeError, ValueError):
                pass
            w.setToolTip(spec.hint)
        w.setObjectName("cfgInput")
        return w

    def _render_globals_fields(self):
        if not hasattr(self, "globals_grid"):
            return
        if not hasattr(self, "_globals_hold"):
            self._globals_hold = []
        while self.globals_grid.count():
            it = self.globals_grid.takeAt(0)
            w = it.widget()
            if w:
                w.setParent(None)
                self._globals_hold.append(w)
        if not self.globals_widgets:
            for spec in GLOBALS_FIELDS:
                if spec.key in self.globals_values:
                    self.globals_widgets[spec.key] = self._make_globals_control(
                        spec, self.globals_values[spec.key])
        g = self.globals_grid
        for r in range(g.rowCount()):
            g.setRowMinimumHeight(r, 0)
        g.setColumnMinimumWidth(0, self.CFG_LABEL_MIN)
        g.setColumnMinimumWidth(1, self.CFG_KEY_MIN)
        g.setColumnMinimumWidth(2, self.CFG_CTRL_MIN)
        g.setColumnStretch(4, 1)
        g.setVerticalSpacing(2)
        self.globals_rows = []
        self.globals_heads = []
        r = 0
        for group in GLOBALS_GROUP_ORDER:
            specs = [s for s in GLOBALS_FIELDS if s.group == group and s.key in self.globals_widgets]
            if not specs:
                continue
            head = QWidget()
            hh = QHBoxLayout(head)
            hh.setContentsMargins(0, 10, 0, 4)
            hh.setSpacing(8)
            name = QLabel(group)
            name.setObjectName("cfgGroup")
            num = QLabel("%d 项" % len(specs))
            num.setObjectName("cfgGroup")
            hh.addWidget(name)
            hh.addStretch(1)
            hh.addWidget(num)
            g.addWidget(head, r, 0, 1, 5)
            self.globals_heads.append((head, group, num, len(specs)))
            r += 1
            for spec in specs:
                cells = []
                lab = ElideLabel(spec.label, Qt.TextElideMode.ElideRight)
                lab.setObjectName("cfgLabel")
                key = ElideLabel(spec.key, Qt.TextElideMode.ElideMiddle)
                key.setObjectName("cfgKey")
                ctrl = self.globals_widgets[spec.key]
                tip = "%s\n%s" % (spec.key, spec.hint) if spec.hint else spec.key
                for w in (lab, key, ctrl):
                    w.setToolTip(tip)
                g.addWidget(lab, r, 0)
                g.addWidget(key, r, 1)
                ctrl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                ctrl.setFixedWidth(self.CFG_CTRL_MIN)
                g.addWidget(ctrl, r, 2)
                if spec.kind != "bool" and spec.unit:
                    unit = QLabel(spec.unit)
                    unit.setObjectName("cfgUnit")
                    g.addWidget(unit, r, 3)
                g.setRowMinimumHeight(r, self.CFG_ROW_H)
                cells.extend([lab, key, ctrl])
                hay = ("%s %s %s" % (spec.label, spec.key, spec.group)).lower()
                self.globals_rows.append((cells, hay, group))
                r += 1
        self.globals_count_label.setText("共解析 %d 项" % len(self.globals_widgets))
        self._filter_globals_visual(self.globals_search.text())

    def _filter_globals_visual(self, text):
        q = text.strip().lower()
        hits = {}
        for cells, hay, group in getattr(self, "globals_rows", []):
            ok = (q in hay) if q else True
            for w in cells:
                w.setVisible(ok)
            hits[group] = hits.get(group, 0) + (1 if ok else 0)
        for head, group, num, total in getattr(self, "globals_heads", []):
            n = hits.get(group, 0)
            head.setVisible(n > 0)
            num.setText("%d/%d 项" % (n, total) if q else "%d 项" % total)

    def _ctl_globals_value(self, spec):
        w = self.globals_widgets.get(spec.key)
        if w is None:
            return None
        if spec.kind == "bool":
            return "1" if w.isChecked() else "0"
        if spec.kind == "int":
            return str(w.value())
        return "%g" % w.value()     # float：0.82 / 0.5 / 0，去掉多余尾零

    def save_globals_visual(self, quiet=False):
        p = self._globals_path()
        if p is None or not p.is_file():
            QMessageBox.information(
                self, "NO FILE",
                "没有可写入的 globals.xml。\n\n先选地图，或点「更换」手动指定。")
            return False
        updates = {}
        for spec in GLOBALS_FIELDS:
            if spec.key not in self.globals_widgets:
                continue
            newv = self._ctl_globals_value(spec)
            if newv is not None and newv != self.globals_values.get(spec.key):
                updates[spec.key] = newv
        if not updates:
            if not quiet:
                self.log("GLOBALS :: 无改动，未写盘。")
            return True
        try:
            save_globals(p, updates)
            self.globals_values.update(updates)
            self.log("GLOBALS :: 已写入 %d 项改动 → %s（已留 .bak）" % (len(updates), p.name))
            for k in updates:
                self.log("     %s = %s" % (k, updates[k]))
            return True
        except Exception as e:
            QMessageBox.critical(self, "GLOBALS SAVE FAIL", str(e))
            self.log("ERROR :: globals 保存失败：%s" % e)
            return False

    def choose_globals_path(self):
        start = str(self.globals_path.parent) if self.globals_path and self.globals_path.parent.is_dir() \
            else str(missions_root())
        f, _ = QFileDialog.getOpenFileName(self, "选择 globals.xml", start, "globals.xml (*.xml);;所有文件 (*.*)")
        if not f:
            return
        self.cfg["globals_path"] = f
        self.save_config(quiet=True)
        self.log("GLOBALS :: 已手动指定 %s" % f)
        self.reload_globals()

    def follow_globals_mission(self):
        self.cfg.pop("globals_path", None)
        self.save_config(quiet=True)
        self.log("GLOBALS :: 已回到「跟随当前地图」模式")
        self.reload_globals()

    def open_globals_dir(self):
        p = self.globals_path
        if p is None or not p.parent.is_dir():
            QMessageBox.information(self, "NO DIR", "还没有可用的 globals.xml 路径。")
            return
        try:
            os.startfile(str(p.parent))
        except OSError as e:
            QMessageBox.warning(self, "OPEN FAIL", "无法打开目录：%s" % e)

    def _make_inedia_card(self, name, label, desc):
        card = QFrame()
        card.setObjectName("inediaCard")
        card.setAttribute(Qt.WA_StyledBackground, True)
        card.setMinimumHeight(168)
        v = QVBoxLayout(card)
        v.setContentsMargins(11, 10, 11, 10)
        v.setSpacing(7)

        head = QHBoxLayout()
        head.setSpacing(6)
        t = QLabel(label)
        t.setObjectName("inediaTitle")
        head.addWidget(t)
        head.addStretch(1)
        badge = QLabel("")
        badge.setObjectName("inediaBadge")
        head.addWidget(badge)
        v.addLayout(head)

        d = QLabel(desc)
        d.setObjectName("inediaDesc")
        d.setWordWrap(True)
        v.addWidget(d)

        key = QLabel("--")
        key.setObjectName("inediaKey")
        key.setWordWrap(True)
        v.addWidget(key, 1)

        b = QPushButton("应用这一档")
        b.setObjectName("inediaApply")
        b.clicked.connect(lambda: self.apply_inedia_level(name))
        v.addWidget(b)

        self.inedia_cards[name] = {"frame": card, "btn": b, "key": key, "badge": badge}
        return card

    @staticmethod
    def _num(v):
        if v is None:
            return "--"
        if isinstance(v, str):
            return v
        if isinstance(v, bool):
            return "是" if v else "否"
        if isinstance(v, int):
            return "%d" % v
        return ("%g" % v)

    def _inedia_current_level(self):
        return inedia_probe(self.inedia_target())

    def inedia_target(self):
        """难度写到哪份配置：页内选择的文件夹优先，没选就跟随 CFG 的 -profiles。"""
        ov = (self.cfg.get("inedia_profile") or "").strip()
        return inedia_target_path(ov or self.resolve_profile_name())

    # ---------- 丧尸难度 · 目标配置文件夹选择 ----------
    def _inedia_profile_candidates(self):
        """DayZServer 下所有「可能是模组配置文件夹」的目录，供难度页下拉选择。

        判定：带 Inedia / ExpansionMod / VPPAdminTools / storage_1 / db 任一特征，
        或者是空目录（刚建好的配置文件夹）；@ 开头的模组包与系统目录一律排除。
        """
        base = SERVER_EXE.parent
        names = []
        cur = self.resolve_profile_name()
        if cur:
            names.append(cur)
        try:
            for d in sorted(base.iterdir(), key=lambda p: p.name.lower()):
                n = d.name
                if not d.is_dir() or n.startswith((".", "@")) or n in PROFILE_SKIP or n in names:
                    continue
                try:
                    like = ((d / INEDIA_SUBDIR).is_dir()
                            or (d / "expansion").is_dir()
                            or (d / "VPPAdminTools").is_dir()
                            or (d / "storage_1").is_dir()
                            or (d / "db").is_dir())
                    if not like:
                        like = not any(d.iterdir())      # 空目录也列出来，方便先选后建
                except OSError:
                    like = False
                if like:
                    names.append(n)
        except OSError:
            pass
        saved = (self.cfg.get("inedia_profile") or "").strip()
        if saved and saved not in names:
            names.append(saved)          # 手动指定的目录就算不在 server 根下也要能选回去
        return names

    def _fill_inedia_profiles(self):
        """重建下拉：第 0 项固定「跟随 CFG」，之后是磁盘上已存在的模组配置文件夹。"""
        combo = getattr(self, "inedia_prof", None)
        if combo is None:
            return
        cur = self.resolve_profile_name()
        saved = (self.cfg.get("inedia_profile") or "").strip()
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem("跟随 CFG 设置（%s）" % cur, "")
            for name in self._inedia_profile_candidates():
                if name == cur:
                    continue             # 已被「跟随」项覆盖，不重复列
                combo.addItem(name, name)
            idx = combo.findData(saved) if saved else 0
            combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            combo.blockSignals(False)
        self._update_inedia_prof_hint()

    def _update_inedia_prof_hint(self):
        lbl = getattr(self, "inedia_prof_hint", None)
        if lbl is None:
            return
        p = self.inedia_target()
        ok = p.is_file()
        # 只显示文件名：窄窗口下整条路径会被右边缘切掉，完整路径放 tooltip
        lbl.setText("✔ " + p.name if ok else "✘ 该文件夹还没有 Inedia 配置")
        lbl.setStyleSheet("color:#3fbf8f;" if ok else "color:#e5484d;")
        lbl.setToolTip("%s\n%s" % (
            p,
            "该文件夹里已有 Inedia 配置" if ok else
            "该文件夹里还没有 Inedia 配置：启动一次服务端后模组会自动生成"))
        lbl.setMinimumWidth(0)

    def on_inedia_profile_changed(self, idx):
        combo = getattr(self, "inedia_prof", None)
        if combo is None:
            return
        name = combo.itemData(idx) or ""
        if (self.cfg.get("inedia_profile") or "") == name:
            return
        self.cfg["inedia_profile"] = name
        self.save_config(quiet=True)
        self.log("INEDIA :: 目标配置文件夹 → %s"
                 % (name or "跟随 CFG（%s）" % self.resolve_profile_name()))
        self.reload_inedia(quiet=True)

    def browse_inedia_profile(self):
        """浏览：选定任意模组配置文件夹（server 目录内记相对名，外面记绝对路径）。"""
        base = SERVER_EXE.parent
        try:
            start = str(self.inedia_target().parent)
        except Exception:
            start = str(base)
        chosen = QFileDialog.getExistingDirectory(
            self, "选择丧尸难度的目标模组配置文件夹", start,
            QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks)
        if not chosen:
            self.log("INEDIA :: 已取消选择目标配置文件夹")
            return
        p = Path(chosen)
        if not p.is_dir():
            QMessageBox.warning(self, "选择配置文件夹", "该路径不是文件夹：\n%s" % p)
            return
        try:
            rel = p.resolve().relative_to(base.resolve())
        except Exception:
            rel = None
        if rel is not None:
            if str(rel) in ("", "."):
                QMessageBox.warning(
                    self, "选择配置文件夹",
                    "不能把 DayZServer 根目录本身当作模组配置目录，\n"
                    "请选择它下面的某个子文件夹（例如 A_Profiles）。")
                return
            name = str(rel)
        else:
            name = str(p)
        self.cfg["inedia_profile"] = name
        self.save_config(quiet=True)
        self._fill_inedia_profiles()
        self.reload_inedia(quiet=True)
        self.log("INEDIA :: 目标配置文件夹 → %s" % name)

    def reload_inedia(self, quiet=False):
        """读目标配置 + 基准 + 三档预设，刷新状态标签、卡片高亮与对照表。"""
        self._fill_inedia_profiles()
        path = self.inedia_target()
        self.inedia_path = path
        cur, err = inedia_read(path)

        # 疼痛闸门显示：blockSignals 防止刷新时 stateChanged 触发写回
        chk = getattr(self, "chk_inedia_pain", None)
        if chk is not None:
            chk.blockSignals(True)
            pv = inedia_pain_state(cur)
            chk.setChecked(pv == 1)
            chk.setEnabled(pv is not None)   # 缺 Players/PainSystemIsActive 键时禁用，不擅自补键
            chk.blockSignals(False)
            hint = getattr(self, "inedia_pain_hint", None)
            if hint is not None:
                if cur is None:
                    hint.setText("")
                else:
                    hint.setText("关闭可消除与 Terje 医疗的伤情叠加（当前 %s）"
                                 % ("开启 · 1" if pv == 1 else
                                    ("关闭 · 0" if pv == 0 else "未配置该键")))

        if cur is None:
            self.inedia_base = None
            self.inedia_state.setText("✘ 未找到 %s" % INEDIA_FILE)
            self.inedia_state.setStyleSheet("color:#e5484d;")
            self.inedia_state.setToolTip("%s\n%s\n\n启动一次服务端后，模组会自动生成该文件。"
                                         % (path, err or ""))
            for name, info in getattr(self, "inedia_cards", {}).items():
                info["badge"].setText("")
                info["frame"].setProperty("on", "0")
                info["frame"].style().unpolish(info["frame"])
                info["frame"].style().polish(info["frame"])
                info["btn"].setEnabled(False)
                info["key"].setText("--")
            self.inedia_table.setRowCount(0)
            if not quiet:
                self.log("INEDIA :: 未找到配置 %s" % path)
            return

        base_path = INEDIA_PRESET_DIR / "base.json"
        base = None
        if base_path.is_file():
            base, _e = inedia_read(base_path)
        if base is None:
            try:
                INEDIA_PRESET_DIR.mkdir(parents=True, exist_ok=True)
                base_path.write_bytes(inedia_serialize(cur))
                base = cur
                self.log("INEDIA :: 已建立基准 %s" % base_path)
            except Exception as e:
                base = cur
                self.log("INEDIA :: 基准写入失败（%s），本次以当前配置为准" % e)
        self.inedia_base = base

        made = []
        # 旧版本把「中等」档命名为 normal.json，这里静默改名为 medium.json
        legacy = INEDIA_PRESET_DIR / "normal.json"
        if legacy.is_file():
            try:
                legacy.replace(INEDIA_PRESET_DIR / "medium.json")
            except Exception:
                pass
        # 参数表指纹：一旦 28 项参数有改动，旧预设全部作废旧的重建
        sig = tuning_signature()
        sig_path = INEDIA_PRESET_DIR / "tuning.sig"
        try:
            old_sig = sig_path.read_text(encoding="utf-8").strip()
        except Exception:
            old_sig = ""
        stale = (old_sig != sig)
        for name, _l, _d in INEDIA_LEVELS:
            f = INEDIA_PRESET_DIR / ("%s.json" % name)
            if stale or not f.is_file():
                try:
                    inedia_snapshot(name, base)
                    made.append(name)
                except Exception as e:
                    self.log("INEDIA :: 预设 %s 生成失败：%s" % (name, e))
        if stale:
            try:
                sig_path.write_text(sig, encoding="utf-8")
            except Exception:
                pass
            self.log("INEDIA :: 参数表已更新，预设已重建 %s（若当前档位显示自定义，重新点一次即可）"
                     % " / ".join(made))
        elif made:
            self.log("INEDIA :: 已生成预设 %s" % " / ".join(made))

        level = inedia_probe(path)
        zbase = base.get("Zombies", {}) if isinstance(base, dict) else {}
        zcur = cur.get("Zombies", {}) if isinstance(cur, dict) else {}

        for name, info in self.inedia_cards.items():
            on = "1" if name == level else "0"
            info["frame"].setProperty("on", on)
            info["frame"].style().unpolish(info["frame"])
            info["frame"].style().polish(info["frame"])
            info["btn"].setEnabled(True)
            info["badge"].setText("▶ 生效中" if name == level else "")
            keys = []
            for key, label, ev, hv in INEDIA_TUNING:
                if key not in INEDIA_CARD_KEYS:
                    continue
                if name == "easy":
                    shown = ev
                elif name == "hard":
                    shown = hv
                else:  # medium
                    shown = INEDIA_MEDIUM.get(key)
                keys.append("%s  %s" % (label, self._num(shown)))
            info["key"].setText("\n".join(keys))

        label_map = {n: l for n, l, _d in INEDIA_LEVELS}
        if level:
            self.inedia_state.setText("● 当前生效：%s" % label_map[level])
            self.inedia_state.setStyleSheet("color:#f0b429;")
        else:
            self.inedia_state.setText("● 当前生效：自定义（与三档预设都不同）")
            self.inedia_state.setStyleSheet("color:#ffd24d;")
        self.inedia_state.setToolTip("%s\n基准：%s" % (path, base_path))

        # 对照表
        self.inedia_table.setRowCount(len(INEDIA_TUNING))
        for i, (key, label, ev, hv) in enumerate(INEDIA_TUNING):
            sc = zcur.get(key)
            mv = INEDIA_MEDIUM.get(key)
            cv = sc.get("all") if isinstance(sc, dict) else None
            it_name = QTableWidgetItem(label)
            it_name.setToolTip(key)
            self.inedia_table.setItem(i, 0, it_name)
            for c, val in ((1, hv), (2, mv), (3, ev), (4, cv)):
                it = QTableWidgetItem(self._num(val))
                it.setTextAlignment(Qt.AlignCenter)
                if c == 4:
                    same = (cv is not None and mv is not None and
                            abs(float(cv) - float(mv)) < 1e-6)
                    it.setForeground(QBrush(QColor("#f0b429" if same else "#ffd24d")))
                self.inedia_table.setItem(i, c, it)
        if not quiet:
            self.log("INEDIA :: %s | 档位=%s" % (path.name, level or "自定义"))

    def on_inedia_pain_changed(self, state):
        """切换玩家疼痛总闸：写当前配置 + base + 三档预设，保持档位判定不被冲掉。"""
        chk = getattr(self, "chk_inedia_pain", None)
        if chk is None or not chk.isEnabled():
            return
        enabled = (state == Qt.CheckState.Checked.value) if hasattr(Qt, "CheckState") else (state == 2)
        path = getattr(self, "inedia_path", None) or self.inedia_target()
        cur, err = inedia_read(path)
        if cur is None:
            HackerDialog(self, "无法修改", "读不到当前配置：\n%s\n\n%s" % (path, err or ""),
                         ["知道了"]).exec()
            self.reload_inedia(quiet=True)
            return

        old = inedia_pain_state(cur)
        if old == (1 if enabled else 0):
            return  # 状态没真变（例如 reload 的 programmatic 触发），不写盘

        want = "开启（模组默认，Inedia 疼痛与 TJ 叠加）" if enabled else \
               "关闭（Inedia 疼痛停用，伤情全由 Terje 医疗接管）"
        running = self.server_proc is not None and self.server_proc.poll() is None
        body = ("目标文件：\n%s\n\n玩家疼痛系统 → %s\n\n"
                "同步写入：当前配置 + 基准 + 硬核/中等/休闲三档预设。\n"
                "写入前自动留 .bak 备份；三档丧尸难度参数本身不变。\n%s"
                % (path, want,
                   "\n服务端正在运行：本次改动要重启服务端才生效。" if running else ""))
        dlg = HackerDialog(self, "Inedia 疼痛系统 · " + ("开启" if enabled else "关闭"),
                           body, ["应用", "取消"], default_index=0)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("INEDIA :: 已取消疼痛开关改动")
            self.reload_inedia(quiet=True)
            return

        try:
            new_cfg = inedia_with_pain(cur, enabled)
            payload = inedia_serialize(new_cfg)
            if path.is_file():
                safe_backup(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)

            # 同步基准与三档预设：它们原本由 base 派生，疼痛键须一并更新，
            # 否则 inedia_probe 逐字节比对会把当前档位误判成「自定义」。
            for p in [INEDIA_PRESET_DIR / "base.json"] + \
                     [INEDIA_PRESET_DIR / ("%s.json" % n) for n, _l, _d in INEDIA_LEVELS]:
                if p.is_file():
                    pc, _pe = inedia_read(p)
                    if pc is not None and inedia_pain_state(pc) != (1 if enabled else 0):
                        if p.is_file():
                            safe_backup(p)
                        p.write_bytes(inedia_serialize(inedia_with_pain(pc, enabled)))
        except Exception as e:
            self.log("INEDIA :: 疼痛开关写入失败 %s" % e)
            HackerDialog(self, "写入失败", "目标：\n%s\n\n错误：%s" % (path, e),
                         ["知道了"]).exec()
            self.reload_inedia(quiet=True)
            return

        self.log("INEDIA :: 玩家疼痛系统 → %s（%s）"
                 % ("开启" if enabled else "关闭", path))
        self.reload_inedia(quiet=True)

    def apply_inedia_level(self, name):
        path = getattr(self, "inedia_path", None) or self.inedia_target()
        preset = INEDIA_PRESET_DIR / ("%s.json" % name)
        label = {n: l for n, l, _d in INEDIA_LEVELS}.get(name, name)
        if not preset.is_file():
            HackerDialog(self, "预设缺失",
                         "找不到预设文件：\n%s\n\n先点「以当前配置重建三档」再试。" % preset,
                         ["知道了"]).exec()
            return
        running = self.server_proc is not None and self.server_proc.poll() is None
        body = ("目标文件：\n%s\n\n将写入「%s」档（%d 项参数）。\n"
                "写入前会自动留 .bak 备份。\n%s"
                % (path, label, len(INEDIA_TUNING),
                   "\n服务端正在运行：本次改动要重启服务端才生效。" if running else ""))
        dlg = HackerDialog(self, "切换丧尸难度 · " + label, body, ["应用", "取消"], default_index=0)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("INEDIA :: 已取消，未改动配置")
            return
        try:
            if path.is_file():
                safe_backup(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(preset.read_bytes())
        except Exception as e:
            self.log("INEDIA :: 写入失败 %s" % e)
            HackerDialog(self, "写入失败", "目标：\n%s\n\n错误：%s" % (path, e), ["知道了"]).exec()
            return
        self.log("INEDIA :: 已切换到 %s → %s" % (label, path))
        self.reload_inedia(quiet=True)

    def rebuild_inedia_presets(self):
        path = self.inedia_target()
        cfg, err = inedia_read(path)
        if cfg is None:
            HackerDialog(self, "无法重建",
                         "读不到当前配置：\n%s\n\n%s" % (path, err or ""), ["知道了"]).exec()
            return
        dlg = HackerDialog(
            self, "以当前配置重建三档",
            "会把服务端当前的 Inedia 配置抓成基准：\n%s\n\n"
            "基准作为结构骨架：%d 项难度参数之外的其余键随基准保留，\n"
            "三档的 28 项难度参数都是固定值（休闲 / 中等 / 硬核）。\n"
            "目标配置本身不会被修改。" % (path, len(INEDIA_TUNING)),
            ["重建", "取消"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("INEDIA :: 已取消重建")
            return
        try:
            INEDIA_PRESET_DIR.mkdir(parents=True, exist_ok=True)
            base_path = INEDIA_PRESET_DIR / "base.json"
            if base_path.is_file():
                safe_backup(base_path)
            base_path.write_bytes(inedia_serialize(cfg))
            for name, _l, _d in INEDIA_LEVELS:
                inedia_snapshot(name, cfg)
        except Exception as e:
            self.log("INEDIA :: 重建失败 %s" % e)
            return
        self.log("INEDIA :: 已以当前配置重建基准与三档预设")
        self.reload_inedia(quiet=True)

    def restore_inedia_base(self):
        path = self.inedia_target()
        base_path = INEDIA_PRESET_DIR / "base.json"
        if not base_path.is_file():
            HackerDialog(self, "没有基准", "基准文件不存在：\n%s" % base_path, ["知道了"]).exec()
            return
        dlg = HackerDialog(
            self, "写回基准配置",
            "会用基准覆盖：\n%s\n\n基准 = 首次建立预设时抓取的那份配置。\n"
            "写入前自动留 .bak 备份。" % path,
            ["写回", "取消"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("INEDIA :: 已取消写回基准")
            return
        try:
            if path.is_file():
                safe_backup(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(base_path.read_bytes())
        except Exception as e:
            self.log("INEDIA :: 写回失败 %s" % e)
            return
        self.log("INEDIA :: 已写回基准配置 → %s" % path)
        self.reload_inedia(quiet=True)

    def _run_cleanup(self, kind, out, dry):
        spec = CLEANUP_KINDS[kind]
        colors = {"ok": "#3fbf8f", "warn": "#f0b429", "error": "#e5484d",
                  "dim": "#7b8399", "info": "#35c2d4"}

        def report(level, text):
            out.append('<span style="color:%s">%s %s</span>' %
                       (colors.get(level, "#d5dae6"), ts(), text))

        out.clear()
        report("info", "▶ %s 开始（%s）" % (spec["title"], "仅预演" if dry else "实际清理"))
        files = collect_cleanup(kind, report)
        if not files:
            report("dim", "没有匹配到任何文件，无需清理。")
            self.log("CLEAN :: %s 无匹配文件" % spec["title"])
            return
        if dry:
            count, size = cleanup_scan(files, report)
            self.log("CLEAN :: %s 预演：%d 个文件 / %s（未删除）" %
                     (spec["title"], count, human_size(size)))
            return
        try:
            total = sum(f.stat().st_size for f in files)
        except OSError:
            total = 0
        dlg = HackerDialog(
            self, "确认清理 · " + spec["title"],
            "将把 %d 个文件（合计 %s）移入回收站（可还原）：\n"
            "目标目录：%s\n\n"
            "只清理日志/缓存类文件；.pbo / .exe / .dll / .cfg 等核心文件不会触碰。"
            "服务器正在写入的日志会自动跳过。是否继续？"
            % (len(files), human_size(total), ROOT / spec["root"]),
            ["开始清理", "取消"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            report("dim", "已取消，未删除任何文件。")
            self.log("CLEAN :: 已取消 %s" % spec["title"])
            return
        deleted, freed = cleanup_delete(files, report)
        report("ok", "完成：%d 个文件已移入回收站，释放 %s" % (deleted, human_size(freed)))
        self.log("CLEAN :: %s 完成：%d 个文件移入回收站，释放 %s" %
                 (spec["title"], deleted, human_size(freed)))

    def _on_func_changed(self, row):
        lst = getattr(self, "func_list", None)
        if lst is not None and 0 <= row < lst.count():
            it = lst.item(row)
            if it is not None and not (it.flags() & Qt.ItemFlag.ItemIsEnabled):
                return          # 客户端模式下被置灰的服务端功能：点/按方向键都不切页
        self.func_stack.setCurrentIndex(max(0, row))
        if row == 1:                       # VPP 管理：进入时重新探测目录与文件
            if self.vpp_is_dirty():
                self.log("VPP :: 有未保存改动，保留当前输入（可先保存再切页）")
            else:
                self.reload_vpp(quiet=True)
        elif row == 4:                     # 玩家存档：进入时按磁盘实况重扫
            self.reload_player_saves()
        elif row == 6:                     # 丧尸难度：进入时重读配置并判定当前档位
            self.reload_inedia(quiet=True)
        elif row == 7:                     # 经济参数：进入时按当前地图重读 db/globals.xml
            self.reload_globals(quiet=True)
        elif row == 8:                     # 钓鱼难度：进入时重读配置并判定当前档位
            self.reload_fishing(quiet=True)
        elif row == 9:                     # Terje 设置：进入时重读 Core/Skills/Medicine 并判定当前档位
            self.reload_terje(quiet=True)

    def _on_cfg_mode(self, idx):
        if idx == 2:  # 更换地图：载入当前地图绑定的模组配置（无绑定则留空=默认）
            self.cfg_stack.setCurrentIndex(2)
            self._load_map_profile_for_selection()
            return
        self.cfg_stack.setCurrentIndex(idx)
        if idx == 1:
            self._render_cfg_fields()

    def _load_map_profile_for_selection(self):
        """进入换图页：模组配置栏显示当前地图已绑定的目录；无绑定则留空（默认）。"""
        mission = self.mission_combo.currentText().strip()
        pmap = self.cfg.get("profile_map", {})
        bound = pmap.get(mission, "") if isinstance(pmap, dict) else ""
        self.profiles_edit.setText(bound or "")
        if bound:
            self.log("MAPCFG :: 当前地图已绑定模组配置 %s → %s" % (mission, bound))
        else:
            self.log("MAPCFG :: 当前地图未绑定模组配置（留空=默认 A_Profiles）")

    def _set_cfg_mode(self, visual):
        """兼容旧调用：True=可视化，False=文档。"""
        self._on_cfg_mode(1 if visual else 0)

    def update_status(self):
        self._sync_status_visibility()
        self._lan_status_cache = self._build_lan_status()
        self._update_env_row()
        mission = self.mission_combo.currentText().strip()
        # 当前地图：目录不存在时标红 + ✘，避免“环境都缺了地图还显示得好好的”
        lbl_map = self.status_labels["map"]
        # 面板固定 196px，可用宽度上限约 118px；布局未完成时 width() 不可靠，取上限兜底
        avail = max(50, min(lbl_map.width(), 118) - 2)
        map_ok = bool(mission) and (MISSION_DIR / mission).is_dir()
        # ✘ 放最前：地图名太长会被省略号截掉后缀，符号放后面就看不见了
        shown = ("" if (map_ok or not mission) else "✘ ") + (mission or "--")
        lbl_map.setText(lbl_map.fontMetrics().elidedText(
            shown, Qt.TextElideMode.ElideRight, avail))
        lbl_map.setStyleSheet("color:#e5484d;" if (mission and not map_ok) else "")
        lbl_map.setToolTip(
            ("%s\n目录：%s\n%s" % (mission, MISSION_DIR / mission,
                                  "✔ 地图目录存在" if map_ok else "✘ 地图目录不存在（服务端 mpmissions 缺失）"))
            if mission else "未选择地图")
        if self.client_mode:
            # 客户端模式：地图与模组配置都在服务器那台机器上，本机不校验
            lbl_map.setText(lbl_map.fontMetrics().elidedText(
                "由服务器决定", Qt.TextElideMode.ElideRight, avail))
            lbl_map.setStyleSheet("color:#7b8399;")
            lbl_map.setToolTip("客户端模式：地图由服务器决定（-connect 后自动跟随），本机不校验 mpmissions。")
        # 模组配置：目录不存在就当场补建（纯净包本来没有这个文件夹），保证 -profiles= 有落点
        lbl_mod = self.status_labels["mods"]
        prof = self.resolve_profile_name()
        prof_name = prof
        pdir = SERVER_EXE.parent / prof_name
        prof_ok = pdir.is_dir()
        if not prof_ok and not self.client_mode:
            prof_ok, pdir, _created = self.ensure_profile_dir(quiet=True)
        if self.client_mode:
            lbl_mod.setText(lbl_mod.fontMetrics().elidedText(
                prof_name, Qt.TextElideMode.ElideRight, avail))
            lbl_mod.setStyleSheet("color:#7b8399;")
            lbl_mod.setToolTip("客户端模式：模组配置（-profiles）只在开服那台机器上用，\n"
                               "本机不创建、不校验 DayZServer\\%s。" % prof_name)
        else:
            lbl_mod.setText(lbl_mod.fontMetrics().elidedText(
                ("" if prof_ok else "✘ ") + prof_name, Qt.TextElideMode.ElideRight, avail))
            lbl_mod.setStyleSheet("color:#e5484d;" if not prof_ok else "")
            lbl_mod.setToolTip("%s\n目录：%s\n%s\n启动参数：-profiles=%s" % (
                "当前地图绑定的专属配置" if self.profiles_edit.text().strip() else "默认模组配置（未绑定专属目录）",
                pdir,
                "✔ 存在（若原本没有，已由本软件自动新建）" if prof_ok else "✘ 无法创建（服务端目录缺失或无写入权限）",
                prof_name))
        # 挂载模组：客户端挂载数 / 服务端挂载数（服务端 = 通用模组在服务端 + 仅服务端模组）
        lbl_m = self.status_labels.get("mount")
        if lbl_m is not None:
            cli_cnt = self._mounted_count(self.mods_list, CLIENT_DIR)
            srv_common = self._mounted_count(self.mods_list, SERVER_DIR)
            srv_only = self._mounted_count(self.server_mods_list, SERVER_DIR)
            srv_cnt = srv_common + srv_only
            if self.client_mode:
                # 客户端模式：本机只挂客户端，服务端模组数不统计
                lbl_m.setText("客 %d 条" % cli_cnt)
                miss_cli = [Path(str(r)).name for r in self.list_items(self.mods_list)
                            if not (CLIENT_DIR / Path(str(r)).name).is_dir()]
                lbl_m.setStyleSheet("color:#ffd24d;" if miss_cli else "")
                lbl_m.setToolTip("客户端模式：只统计本机 DayZ 目录下已挂载的模组（%d 条）。%s"
                                 % (cli_cnt, ("\n缺：%s" % "、".join(miss_cli)) if miss_cli else ""))
            else:
                lbl_m.setText("客 %d · 服 %d" % (cli_cnt, srv_cnt))
                # 通用模组在两端缺、或仅服务端模组缺失 → 黄
                common_miss = [Path(str(r)).name for r in self.list_items(self.mods_list)
                               if not (CLIENT_DIR / Path(str(r)).name).is_dir()
                               or not (SERVER_DIR / Path(str(r)).name).is_dir()]
                srv_miss = [Path(str(r)).name for r in self.list_items(self.server_mods_list)
                            if not (SERVER_DIR / Path(str(r)).name).is_dir()]
                bad = common_miss or srv_miss
                lbl_m.setStyleSheet("color:#ffd24d;" if bad else "")
                tip = ("客户端挂载 %d 条 · 服务端挂载 %d 条（通用模组 %d + 仅服务端模组 %d）"
                       % (cli_cnt, srv_cnt, srv_common, srv_only))
                if common_miss:
                    tip += "\n通用模组缺目录：%s" % "、".join(common_miss)
                if srv_miss:
                    tip += "\n仅服务端模组缺目录：%s" % "、".join(srv_miss)
                if not CLIENT_DIR.is_dir():
                    tip += "\n\n客户端目录不存在：%s" % CLIENT_DIR
                if not SERVER_DIR.is_dir():
                    tip += "\n服务端目录不存在：%s" % SERVER_DIR
                lbl_m.setToolTip(tip)
        running = self.server_proc is not None and self.server_proc.poll() is None
        if self.client_mode:
            # 客户端模式：运行状态/就绪行由互联查询结果驱动（点 ⟳ 查询）
            st = getattr(self, "_client_server_status", None)
            if not getattr(self, "_verifying", False):
                run_lbl = self.status_labels.get("run")
                if run_lbl is not None:
                    if st is None:
                        run_lbl.setText("未连接（点 ⟳ 查询）")
                    elif st.get("verdict") == "ready":
                        run_lbl.setText("运行中")
                    elif st.get("verdict") == "loading":
                        run_lbl.setText("启动中")
                    elif st.get("verdict") in ("failed", "corrupt"):
                        run_lbl.setText("启动失败")
                    elif st.get("verdict") == "stopped":
                        run_lbl.setText("未启动")
                    else:
                        run_lbl.setText("未连接")
            state, ready_txt, color = self._client_mode_state()
            lbl = self.status_labels.get("ready")
            if lbl is not None:
                lbl.setToolTip("点「运行状态」右侧 ⟳ 向服务端启动器查询服务器状态。\n"
                               "服务器世界加载完成后，这里会显示「可以启动客户端」。")
        else:
            self.status_labels["run"].setText(
                "运行中 PID=%d" % self.server_proc.pid if running else "已停止")
            state, ready_txt, color = self._server_state(running)
        self.state_text.setText(state)
        # 「启动中」用 galaxy 移植的转圈灯，其余状态是实心点（每帧调用，set_state 幂等）
        self.dot.set_state(color, state == "启动中")
        lbl = self.status_labels.get("ready")
        if lbl is not None:
            lbl.setText(ready_txt)
            lbl.setStyleSheet("color:%s;" % color)
        # 存档拖死服务端：只提示一次，别每秒弹框
        if self._ready_verdict == "corrupt" and not self._corrupt_notified:
            self._corrupt_notified = True
            QTimer.singleShot(0, self._offer_rebuild_storage)

    # ---------- 环境体检 / 模组列表同步 ----------
    def _update_env_row(self):
        """左侧「环境」行：根目录缺客户端/服务端时立刻变色提示。"""
        lbl = self.status_labels.get("env")
        if lbl is None:
            return
        if self.client_mode:
            # 客户端模式只关心客户端本体；服务端目录缺失是正常现象，不报红
            m_client = [(n, p) for n, p in env_missing() if n.startswith("客户端")]
            if m_client:
                txt, color = "✘ 缺客户端(%d项)" % len(m_client), "#e5484d"
                tip = ("客户端模式下只校验客户端：\n"
                       + "\n".join("  · %s\n      %s" % (n, p) for n, p in m_client)
                       + "\n\n把 DayZ 目录放回 %s 后点「⟳ 刷新环境」。" % ROOT)
            else:
                txt, color = "✔ 客户端就绪", "#3fbf8f"
                tip = ("客户端模式：本机只当客户端，不校验 DayZServer 目录。\n"
                       "启动客户端会连「服务器状态」里的 IP:端口。")
        else:
            missing = env_missing()
            if missing:
                txt, color = "✘ %s(%d项)" % (env_summary()[0], len(missing)), "#e5484d"
                tip = ("缺少以下路径（整合包根目录 %s）：\n" % ROOT
                       + "\n".join("  · %s\n      %s" % (n, p) for n, p in missing)
                       + "\n\n把 DayZ / DayZServer 放回根目录后点「⟳ 刷新环境」。")
            else:
                txt, color = "✔ 完整", "#3fbf8f"
                tip = "客户端与服务端目录齐全。"
        if lbl.text() != txt:
            lbl.setText(txt)
            lbl.setStyleSheet("color:%s;" % color)
        if lbl.toolTip() != tip:
            lbl.setToolTip(tip)
        # 三个主按钮的可用状态 / 提示统一由 _sync_server_buttons 维护
        self._sync_server_buttons()

    def _purge_missing(self, widget, root, label):
        """把 root 下已不存在的模组条目从列表移除，返回被移除的名字（不动文件）。

        列表即磁盘实况：文件夹没了（含整个客户端/服务端目录不在）就同步移出，
        不保留“两端均缺失”之类的纪念条目——缺了自然就没有模组。
        """
        gone = []
        for i in range(widget.count() - 1, -1, -1):
            it = widget.item(i)
            nm = Path(str(it.data(Qt.UserRole))).name
            if not (root / nm).is_dir():
                gone.append(nm)
                widget.takeItem(i)
        if gone:
            self.log("SYNC :: %s 下已不存在，移出列表 %d 项：%s"
                     % (label, len(gone), ", ".join(gone)))
        return gone

    def _mount_stats(self, widget, primary, secondary):
        """统计一个挂载列表：总数 / 两端齐全 / 只在一端 / 两端都缺。"""
        total = both = part = none = 0
        for i in range(widget.count()):
            it = widget.item(i)
            if it is None:
                continue
            nm = Path(str(it.data(Qt.UserRole))).name
            total += 1
            hp = (primary / nm).is_dir()
            hs = (secondary / nm).is_dir()
            if hp and hs:
                both += 1
            elif hp or hs:
                part += 1
            else:
                none += 1
        return total, both, part, none

    def _mounted_count(self, widget, root):
        """统计某个挂载列表里，root 目录下真实存在的模组条目数（= 该端实际挂载数）。"""
        n = 0
        for i in range(widget.count()):
            it = widget.item(i)
            if it is None:
                continue
            if (root / Path(str(it.data(Qt.UserRole))).name).is_dir():
                n += 1
        return n

    def refresh_mod_marks(self):
        """按实际存在情况给条目打标记（仅客户端 / 仅服务端 / 两端均缺失）。"""
        if getattr(self, "client_mode", False):
            # 客户端模式只看本机 DayZ：另一端不存在是常态，不能标成黄色「仅客户端」误导
            for i in range(self.mods_list.count()):
                it = self.mods_list.item(i)
                nm = Path(str(it.data(Qt.UserRole))).name
                p = CLIENT_DIR / nm
                if p.is_dir():
                    it.setText(nm)
                    it.setForeground(QBrush(QColor("#d5dae6")))
                    it.setToolTip("%s\n  %s\n（客户端模式：只挂本机 DayZ，不校验服务端）" % (nm, p))
                else:
                    it.setText("%s  （客户端缺失）" % nm)
                    it.setForeground(QBrush(QColor("#e5484d")))
                    it.setToolTip("%s\n客户端目录里找不到：\n  %s" % (nm, p))
            return
        pairs = ((self.mods_list, CLIENT_DIR, SERVER_DIR, "仅客户端"),
                 (self.server_mods_list, SERVER_DIR, CLIENT_DIR, "仅服务端"))
        for widget, primary, secondary, only_txt in pairs:
            for i in range(widget.count()):
                it = widget.item(i)
                nm = Path(str(it.data(Qt.UserRole))).name
                has_p = (primary / nm).is_dir()
                has_s = (secondary / nm).is_dir()
                if has_p and has_s:
                    it.setText(nm)
                    it.setForeground(QBrush(QColor("#d5dae6")))
                    it.setToolTip("%s\n  %s\n  %s" % (nm, primary / nm, secondary / nm))
                elif has_p:
                    it.setText("%s  （%s）" % (nm, only_txt))
                    it.setForeground(QBrush(QColor("#ffd24d")))
                    it.setToolTip("%s 只存在于 %s，另一端缺失：\n  %s"
                                  % (nm, primary.name, secondary / nm))
                else:
                    it.setText("%s  （两端均缺失）" % nm)
                    it.setForeground(QBrush(QColor("#e5484d")))
                    it.setToolTip("%s\n两端都找不到：\n  %s\n  %s"
                                  % (nm, primary / nm, secondary / nm))

    def _record_lost(self, mods, smods):
        """把被同步移除的条目记到 data/lost_mods.json（只做记录，方便以后手工恢复）。"""
        p = DATA_DIR / "lost_mods.json"
        try:
            data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else []
            if not isinstance(data, list):
                data = []
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for n in mods:
                data.append({"time": stamp, "side": "客户端 DayZ", "name": n})
            for n in smods:
                data.append({"time": stamp, "side": "服务端 DayZServer", "name": n})
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(data[-500:], ensure_ascii=False, indent=2), encoding="utf-8")
            self.log("SYNC :: 被移除的条目已记入 data/lost_mods.json（共 %d 条记录）" % len(data[-500:]))
        except Exception as e:
            self.log("WARN :: 记录失效模组失败：%s" % e)

    def sync_mod_lists(self, notify=False):
        """按磁盘实况同步两个挂载列表：文件夹没了就移除条目，并刷新两端标记。"""
        if getattr(self, "client_mode", False):
            # 客户端模式：本机没有 DayZServer，若照常同步会把「服务端模组」整张表清空并落盘
            gone_mods = self._purge_missing(self.mods_list, CLIENT_DIR, "客户端 DayZ")
            self.refresh_mod_marks()
            self.log("SYNC :: 客户端模式 — 模组 %d 条（只统计本机 DayZ；服务端模组不由本机管理）"
                     % self.mods_list.count())
            if gone_mods:
                self._record_lost(gone_mods, [])
                self.save_config(quiet=True)
            if notify and gone_mods:
                self._warn_dark("模组列表已同步",
                                "以下模组文件夹已不存在，已从挂载列表移除（未删除任何文件）：\n\n"
                                + "\n".join("  · " + n for n in gone_mods)
                                + "\n\n需要重新挂载时用「+ 链接模组文件夹」或右键「导入已安装模组」。")
            return gone_mods, []
        gone_mods = self._purge_missing(self.mods_list, CLIENT_DIR, "客户端 DayZ")
        gone_smods = self._purge_missing(self.server_mods_list, SERVER_DIR, "服务端 DayZServer")
        self.refresh_mod_marks()
        ct, cb, cp, cn = self._mount_stats(self.mods_list, CLIENT_DIR, SERVER_DIR)
        st_, sb, sp, sn = self._mount_stats(self.server_mods_list, SERVER_DIR, CLIENT_DIR)
        self.log("SYNC :: 挂载现状 — 模组 %d 条（齐全 %d / 缺一端 %d / 两端都缺 %d）｜"
                 "服务端模组 %d 条（齐全 %d / 缺一端 %d / 两端都缺 %d）"
                 % (ct, cb, cp, cn, st_, sb, sp, sn))
        if gone_mods or gone_smods:
            self._record_lost(gone_mods, gone_smods)
            self.save_config(quiet=True)
        if notify and (gone_mods or gone_smods):
            body = ("以下模组文件夹已不存在，已从挂载列表移除（未删除任何文件）：\n\n"
                    + ("模组：\n" + "\n".join("  · " + n for n in gone_mods) + "\n\n" if gone_mods else "")
                    + ("服务端模组：\n" + "\n".join("  · " + n for n in gone_smods) + "\n\n" if gone_smods else "")
                    + "需要重新挂载时用「+ 链接模组文件夹」或右键「导入已安装模组」。")
            self._warn_dark("模组列表已同步", body)
        return gone_mods, gone_smods

    def _warn_dark(self, title, body, buttons=("知道了",), default_index=0):
        dlg = HackerDialog(self, title, body, list(buttons), default_index=default_index)
        dlg.exec()
        return dlg.result_index

    def _vpp_brief(self):
        """一行说明 VPP 现状，供刷新汇总用。"""
        root = getattr(self, "vpp_root", None)
        if root is None:
            return "未找到 VPPAdminTools 目录"
        if not getattr(self, "_vpp_perm_ok", False):
            return "%s（缺 %s 目录）" % (root, VPP_PERM)
        return "%s（密码：%s；管理员 %d 个）" % (
            root, VPP_STATE_CN.get(getattr(self, "_vpp_cred_state", ""), "?"),
            len(vpp_split_ids(getattr(self, "_vpp_saved_ids", ""))))

    def refresh_all(self, interactive=False):
        """重新体检：环境 → 地图 → 模组挂载 → 模组配置 → VPP → CFG。

        每一项都单独写一行日志（[OK]/[MISS]），并弹「刷新完成」明细框，
        保证界面上不出现“只更新一半、看不出缺什么”的情况。
        """
        checks = []          # (是否正常, 项目, 现状, 补充说明)
        # 1) 环境（客户端/服务端目录、exe、CFG、mpmissions）
        missing = env_missing()
        self._update_env_row()
        if missing:
            checks.append((False, "环境", "%s，缺 %d 项" % (env_summary()[0], len(missing)),
                           "\n".join("· %s → %s" % (n, p) for n, p in missing)))
        else:
            checks.append((True, "环境", "完整（客户端 + 服务端 + CFG + 地图目录）", ""))
        # 2) 地图列表（保留当前选择；目录没了就退回 CFG 里的 template）
        missions = detect_missions()
        cur = self.mission_combo.currentText()
        self.mission_editing = True
        self.mission_combo.clear()
        if missions:
            self.mission_combo.addItems(missions)
            idx = self.mission_combo.findText(cur)
            self.mission_combo.setCurrentIndex(idx if idx >= 0 else 0)
        else:
            self.mission_combo.addItem(self.cfg.get("mission", ""))
        self.mission_editing = False
        cur = self.mission_combo.currentText().strip()
        map_ok = bool(cur) and (MISSION_DIR / cur).is_dir()
        if missions:
            shown = "、".join(missions[:4]) + ("…" if len(missions) > 4 else "")
            checks.append((True, "地图列表", "%d 个：%s" % (len(missions), shown),
                           "当前选择：%s%s" % (cur, "" if map_ok else "（目录已不存在）")))
        else:
            checks.append((False, "地图列表", "0 个（%s 不存在）" % MISSION_DIR,
                           "界面沿用 %s 里记录的地图 %s；把 DayZServer 放回根目录后会自动重新扫描"
                           % (CONFIG_NAME, cur or "（空）")))
        # 3) 模组挂载（列表即磁盘实况：文件夹没了就移出，不做“保留记录”那套）
        gone_mods, gone_smods = self.sync_mod_lists()
        ct, cb, cp, cn = self._mount_stats(self.mods_list, CLIENT_DIR, SERVER_DIR)
        st_, sb, sp, sn = self._mount_stats(self.server_mods_list, SERVER_DIR, CLIENT_DIR)
        bits = []
        if cp + sp:
            bits.append("缺一端 %d 条" % (cp + sp))
        if gone_mods or gone_smods:
            bits.append("已移出 %d 条（文件夹已不存在）" % (len(gone_mods) + len(gone_smods)))
        extra = "；".join(bits)
        checks.append((True, "模组挂载",
                       "模组 %d 条｜服务端模组 %d 条" % (ct, st_), extra))
        # 列表空但磁盘有模组（例如刚把 DayZ 目录放回来）→ 询问是否导入
        if interactive and not ct and not st_ and self.installed_mod_names():
            self._maybe_offer_import()
        # 4) 模组配置（profiles 目录）：不在就现建，保证 -profiles= 永远指向真实目录
        prof = self.resolve_profile_name()
        prof_ok, pdir, created = self.ensure_profile_dir(quiet=True)
        if prof_ok:
            setup = "已自动新建" if created else "已存在"
            checks.append((True, "模组配置", "%s（%s）" % (prof, setup),
                           "目录：%s；启动参数 -profiles=%s" % (pdir, prof)))
        else:
            checks.append((False, "模组配置", prof,
                           "目录：%s（无法创建：服务端目录不存在或无写入权限）" % pdir))
        # 5) VPP（有未保存改动就不覆盖输入）
        if not self.vpp_is_dirty():
            self.reload_vpp(quiet=True)
        vpp_root = getattr(self, "vpp_root", None)
        checks.append((bool(vpp_root) and getattr(self, "_vpp_perm_ok", False),
                       "VPP", self._vpp_brief(), "页面：服务器功能 → VPP管理"))
        # 6) CFG：文件在才重载，避免把界面内容清空
        if SERVER_CFG.is_file():
            self.reload_cfg_doc(quiet=True)
            checks.append((True, "CFG", "已重载 %s" % SERVER_CFG.name,
                           "字段 %d 个" % len(getattr(self.cfg_doc, "keys", lambda: [])())))
        else:
            checks.append((False, "CFG", "不存在，未重载", str(SERVER_CFG)))
        # 7) 签名密钥：verifySignatures=2 时缺 .bikey 会把客户端踢出（0x00040074）
        key_ok, key_txt, key_hint = self.key_state()
        checks.append((key_ok, "签名密钥", key_txt, key_hint))
        # 7) 落日志 + 刷新界面 + 弹明细
        self.update_status()
        for ok, title, detail, hint in checks:
            self.log("REFRESH :: %s %s — %s%s"
                     % ("[OK]  " if ok else "[MISS]", title, detail,
                        ("；" + hint.replace("\n", " / ")) if hint else ""))
        bad = [c for c in checks if not c[0]]
        summary = "；".join("%s %s" % ("✔" if c[0] else "✘", c[1]) for c in checks)
        self.log("REFRESH :: 汇总 %d/%d 项正常%s"
                 % (len(checks) - len(bad), len(checks),
                    "" if not bad else "，缺：" + "、".join(c[1] for c in bad)))
        if interactive:
            lines = ["根目录：%s" % ROOT, ""]
            for ok, title, detail, hint in checks:
                lines.append("%s %s：%s" % ("✔" if ok else "✘", title, detail))
                if hint:
                    for ln in hint.splitlines():
                        lines.append("      " + ln)
            lines.append("")
            if bad:
                lines.append("缺 %d 项：%s" % (len(bad), "、".join(c[1] for c in bad)))
                lines.append("把 DayZ / DayZServer 放回根目录后，再点「⟳ 刷新环境」。")
            else:
                lines.append("全部正常，可以直接启动%s。"
                             % ("客户端（客户端模式，连局域网服务器）"
                                if self.client_mode else "服务端"))
            self._warn_dark("刷新完成", "\n".join(lines))
        return summary

    def _startup_env_check(self):
        """启动后体检：缺目录就提示，再决定要不要询问导入模组。"""
        missing = env_missing()
        if self.client_mode:
            # 客户端模式：只校验客户端本体，服务端目录不在本机是正常现象
            missing = [(n, p) for n, p in missing if n.startswith("客户端")]
        if missing:
            body = ("整合包根目录 %s 下缺少：\n\n" % ROOT
                    + "\n".join("  · %s\n      %s" % (n, p) for n, p in missing)
                    + "\n\n此时「启动服务端 / 启动客户端」无法执行，"
                      "模组挂载列表也会按磁盘实况同步。\n\n"
                      "把 DayZ / DayZServer 放回根目录后，点标题栏「⟳ 刷新环境」重新体检。")
            self._warn_dark("环境不完整", body)
        self._maybe_offer_import()

    # ---------- 服务端就绪检测（判断何时可以启动客户端） ----------
    READY_MARKERS = ("Init sequence finished", "[IdleMode] Entering IN")
    FATAL_MARKERS = ("Mission script has no main function",)
    # 引擎致命退出（存档里的实体反序列化失败后常见）
    CRASH_MARKERS = ("(F): Crashed", "(F):  Crashed")
    RPT_RE = re.compile(
        r"DayZServer_x64_(\d{4})-(\d{2})-(\d{2})_(\d{2})-(\d{2})-(\d{2})\.RPT$", re.I)

    def _profile_dir(self):
        prof = self.profiles_edit.text().strip() or DEFAULT_PROFILE
        return SERVER_EXE.parent / prof

    def _latest_server_rpt(self):
        """只在本次启动产生的 RPT 里找最新的一个，避免读到上一次运行的结论。"""
        d = self._profile_dir()
        if not d.is_dir():
            return None
        best = None
        for p in d.glob("DayZServer_x64_*.RPT"):
            m = self.RPT_RE.search(p.name)
            ts = None
            if m:
                try:
                    ts = time.mktime(time.strptime(
                        "%s-%s-%s %s:%s:%s" % m.groups(), "%Y-%m-%d %H:%M:%S"))
                except (ValueError, OverflowError):
                    ts = None
            if ts is None:
                try:
                    ts = p.stat().st_mtime
                except OSError:
                    continue
            if self.server_launch_ts and ts < self.server_launch_ts - 120:
                continue
            if best is None or ts > best[0]:
                best = (ts, p)
        return best[1] if best else None

    @staticmethod
    def _read_tail(path, size=512 * 1024):
        """只读文件尾部，RPT 长到几十 MB 也不至于卡界面。"""
        try:
            with open(path, "rb") as f:
                f.seek(0, os.SEEK_END)
                total = f.tell()
                f.seek(max(0, total - size))
                return f.read().decode("utf-8", errors="ignore")
        except OSError:
            return ""

    def _probe_ready(self):
        """返回 loading / ready / failed / corrupt；结论一旦判定即锁定。"""
        if self._ready_verdict in ("ready", "failed", "corrupt"):
            return self._ready_verdict
        rpt = self._latest_server_rpt()
        if rpt is None:
            return "loading"
        tail = self._read_tail(rpt)
        if any(m in tail for m in self.FATAL_MARKERS):
            self._ready_verdict = "failed"
            self.log("READY :: 检测到 Mission script has no main function — 服务端拒绝玩家连接，客户端会卡在加载界面。")
            return "failed"
        # 存档与当前模组集不匹配：实体带的是已删除模组的脚本变量 → 反序列化抛异常 → 引擎 Crash
        bad, cnt, crashed, _name = self._archive_diagnosis(rpt, tail)
        if bad:
            self._ready_verdict = "corrupt"
            self.log("READY :: 存档与当前模组集不匹配 — %d 个实体的脚本变量损坏%s，服务端会在加载世界时崩溃/卡死。"
                     % (cnt, "，并出现引擎 Crash" if crashed else ""))
            return "corrupt"
        if any(m in tail for m in self.READY_MARKERS):
            self._ready_verdict = "ready"
            self.log("READY :: 世界加载完成（%s），此时可以启动客户端。" % rpt.name)
            return "ready"
        return "loading"

    def _archive_diagnosis(self, rpt, tail=None):
        """判断这次启动是不是被旧存档拖死的，返回 (是否异常, 坏实体数, 是否引擎崩溃, RPT 名)。

        典型日志：
          !!! Scripted variables corrupted upon "CZ550"     ← 实体带已删模组的脚本变量
          Reason: Weapon.OnStoreLoad ... trying to set muzzle index ... while it only has 1 muzzles!
          ENGINE    (F): Crashed                            ← 随后引擎直接崩
        """
        if tail is None:
            tail = self._read_tail(rpt)
        cnt = tail.count("Scripted variables corrupted")
        crashed = bool(re.search(r"\(F\):\s*Crashed", tail))
        # 最后一句 Fatal 往往只写进 error_*.log（RPT 缓冲还没刷），一起看
        try:
            logs = sorted(rpt.parent.glob("error_*.log"),
                          key=lambda p: p.stat().st_mtime, reverse=True)[:1]
        except OSError:
            logs = []
        for lg in logs:
            if self.server_launch_ts:
                try:
                    if lg.stat().st_mtime < self.server_launch_ts - 120:
                        continue
                except OSError:
                    continue
            try:
                t = lg.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            cnt = max(cnt, t.count("Scripted variables corrupted"))
            crashed = crashed or bool(re.search(r"\(F\):\s*Crashed", t))
        return (crashed or cnt >= 3), cnt, crashed, rpt.name
        if any(m in tail for m in self.READY_MARKERS):
            self._ready_verdict = "ready"
            self.log("READY :: 世界加载完成（%s），此时可以启动客户端。" % rpt.name)
            return "ready"
        return "loading"

    def _server_state(self, running):
        """返回 (顶部状态文字, 就绪行文字, 颜色)；未就绪前每 2 秒才读一次 RPT。"""
        if not running:
            # 进程已经退出（崩了不会一直挂着）：本次启动且未判成功 → 回头看一眼日志
            if self.server_launch_ts and self._ready_verdict != "ready":
                now = time.time()
                stamp, verdict = self._ready_cache
                if verdict != "corrupt" and (verdict is None or now - stamp > 5.0):
                    rpt = self._latest_server_rpt()
                    if rpt is not None:
                        bad, cnt, crashed, _n = self._archive_diagnosis(rpt)
                        if bad:
                            self._ready_verdict = "corrupt"
                            self.log("READY :: 服务端已退出，日志显示存档与模组不匹配"
                                     "（%d 条 Scripted variables corrupted%s）"
                                     % (cnt, "，引擎 Crash" if crashed else ""))
                            return "启动失败", "✘ 存档与模组不匹配", "#e5484d"
                    self._ready_cache = (now, None)
            return "已停止", "--", "#7b8399"
        now = time.time()
        stamp, verdict = self._ready_cache
        if verdict is None or now - stamp > 2.0:
            verdict = self._probe_ready()
            self._ready_cache = (now, verdict)
        if verdict == "failed":
            return "启动失败", "✘ 任务脚本异常", "#e5484d"
        if verdict == "corrupt":
            return "启动失败", "✘ 存档与模组不匹配", "#e5484d"
        if verdict == "ready":
            return "启动成功", "✔ 可以启动客户端", "#3fbf8f"
        return "启动中", "加载世界 …", "#ffd24d"

    def _storage_dir(self):
        """当前地图的世界存档目录：mpmissions/<地图>/storage_1。"""
        mission = (self.mission_combo.currentText() or "").strip() \
            or str(self.cfg.get("mission", "") or "")
        return MISSION_DIR / mission / "storage_1"

    def _offer_rebuild_storage(self):
        """存档拖死服务端时的处置弹窗：备份重建 / 直接删除 / 先不管。"""
        sdir = self._storage_dir()
        rpt = self._latest_server_rpt()
        bad, cnt, crashed, name = self._archive_diagnosis(rpt) if rpt else (False, 0, False, "")
        running = self.server_proc is not None and self.server_proc.poll() is None
        size = 0
        if sdir.is_dir():
            for p in sdir.rglob("*"):
                if p.is_file():
                    try:
                        size += p.stat().st_size
                    except OSError:
                        pass
        body = ("这次服务端没能把世界加载起来%s。\n\n"
                "日志依据（%s）：\n"
                "  · Scripted variables corrupted 共 %d 条\n"
                "  · %s\n\n"
                "原因：存档（storage_1）里存着旧模组造出来的物品 / 载具 / 附挂，\n"
                "      相关模组已经被删掉，加载时脚本变量反序列化失败，\n"
                "      随后引擎直接 Crash。跟启动参数无关（-mod 已经是空的）。\n\n"
                "当前存档：%s（%s）%s\n\n"
                "处理办法：让服务端重建一份干净世界。\n"
                "  · 备份重建 → storage_1 改名成 storage_1.bak_<时间>，随时可改回来\n"
                "  · 直接删除 → 彻底删掉，不可恢复\n"
                "代价：玩家进度、基地、载具、世界刷新的物资都会重置。"
                % ("（引擎 Crash）" if crashed else "",
                   name or "无 RPT",
                   cnt,
                   "ENGINE (F): Crashed" if crashed else "未捕获到 Crash 标记",
                   sdir, "%.1f MB" % (size / 1048576.0) if sdir.is_dir() else "不存在，无需处理",
                   "\n服务端正在运行，需要先「关闭服务端」才能操作。" if running else ""))
        dlg = HackerDialog(self, "存档与模组不匹配", body,
                           ["备份并重建", "直接删除", "先不管"], default_index=2)
        dlg.exec()
        if dlg.result_index == 0:
            self.rebuild_world_storage(backup=True)
        elif dlg.result_index == 1:
            self.rebuild_world_storage(backup=False)

    def rebuild_world_storage(self, backup=True):
        """把当前地图的 storage_1 改名备份（或删除），服务端下次启动重建世界。"""
        if self.server_proc is not None and self.server_proc.poll() is None:
            self._warn_dark("先关闭服务端",
                            "服务端正在运行，存档文件被占用。\n\n"
                            "请先点「■ 关闭服务端」，再执行重建。")
            return False
        sdir = self._storage_dir()
        if not sdir.is_dir():
            self._warn_dark("无需重建", "存档目录不存在：\n%s\n\n"
                                       "服务端下次启动会自动生成新世界。" % sdir)
            self._ready_verdict = None
            self._ready_cache = (0.0, None)
            self._corrupt_notified = False
            self.update_status()
            return False
        try:
            if backup:
                dst = sdir.with_name("storage_1.bak_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
                shutil.move(str(sdir), str(dst))
                prune_backups(sdir, keep=1, include_dirs=True)   # 存档备份只留前一版
                self.log("STORAGE :: 存档已改名备份 → %s（服务端下次启动重建世界）" % dst.name)
                tip = "旧存档已改名备份：\n%s\n\n想还原就把它改回 storage_1。" % dst.name
            else:
                shutil.rmtree(str(sdir))
                self.log("STORAGE :: 已删除存档 %s（服务端下次启动重建世界）" % sdir)
                tip = "存档已删除，服务端下次启动会生成全新世界。"
        except Exception as e:
            self._warn_dark("重建失败", "操作存档目录失败：\n%s\n\n%s" % (sdir, e))
            return False
        self._ready_verdict = None
        self._ready_cache = (0.0, None)
        self._corrupt_notified = False
        self.update_status()
        self._warn_dark("存档已重建", tip + "\n\n现在可以点「▶ 启动服务端」了（首次加载 5-8 分钟）。")
        return True

    def make_list_box(self, title, hint, parent_layout, key):
        box = Panel(title, hint)
        empty_text = {
            "mods": (
                "还没有链接任何模组\n\n"
                "① 点下方「+ 链接模组文件夹」\n"
                "   选一个装着 @模组 的文件夹\n"
                "② 或右键空白处「导入 DayZ 目录下已安装模组」\n\n"
                "链接只建目录，不复制文件；改一处两端同时生效。"
            ),
            "server_mods": (
                "没有仅服务端模组\n\n"
                "这里只放「客户端不需要」的模组，\n"
                "它们只以 -serverMod 传给服务端。\n\n"
                "两边都要用的通用模组请放左边「模组」。"
            ),
        }.get(key, "列表为空")
        lst = EmptyHintList(empty_text)
        lst.setSelectionMode(QAbstractItemView.ExtendedSelection)
        lst.setToolTip("双击条目 = 解除链接：只拆客户端+服务端链接，模组实体保留在「模组」文件夹")
        # 双击条目直接解除链接（旧版是移入回收站，会丢实体）
        lst.itemDoubleClicked.connect(lambda item, w=lst: self.remove_item(w, item))
        lst.setContextMenuPolicy(Qt.CustomContextMenu)
        lst.customContextMenuRequested.connect(lambda pos, w=lst: self._mod_list_menu(w, pos))
        box.body.addWidget(lst, 1)
        h = QHBoxLayout()
        h.setSpacing(4)
        b_folder = QPushButton("+ 链接模组文件夹")
        b_folder.setToolTip(
            "选择一个装着 @ 模组的文件夹 → 为其中每个模组在客户端+服务端建立目录链接。\n"
            "不复制文件，瞬间完成；模组实体只保留一份，改一处两端同时生效。")
        b_folder.clicked.connect(lambda: self.link_mods_from_folder(lst, key))
        b_rm = QPushButton("- 删除链接模组")
        b_rm.setToolTip(
            "解除选中模组在客户端+服务端的目录链接，并从挂载列表移除。\n"
            "只删链接，模组实体文件仍保留在「模组」文件夹里（不会丢），等效双击。")
        b_rm.clicked.connect(lambda: self.unlink_mod(lst))
        for btn in (b_folder, b_rm):
            h.addWidget(btn)
        # 存引用：客户端模式下要把「服务端模组」那组按钮置灰
        if not hasattr(self, "_mod_box_buttons"):
            self._mod_box_buttons = {}
            self._mod_box_panels = {}
        self._mod_box_buttons[key] = (b_folder, b_rm)
        self._mod_box_panels[key] = box
        box.body.addLayout(h)
        parent_layout.addWidget(box)
        return lst

    def log(self, msg):
        self.log_edit.append("%s %s" % (ts(), msg))

    # ---------- CFG 可视化 ----------
    def reload_cfg_doc(self, quiet=False):
        if not SERVER_CFG.is_file():
            if not quiet:
                QMessageBox.critical(self, "CFG MISSING", "找不到 %s" % SERVER_CFG)
            return
        # 旧控件先脱离布局再销毁，避免分组切换时残留
        if hasattr(self, "cfg_grid"):
            while self.cfg_grid.count():
                it = self.cfg_grid.takeAt(0)
                w = it.widget()
                if w:
                    w.setParent(None)
                    self._cfg_hold.append(w)
        for w in self.cfg_widgets.values():
            w.setParent(None)
            w.deleteLater()
        self.cfg_widgets.clear()
        self.cfg_doc, self.cfg_enc = load_cfg_doc(SERVER_CFG)
        self.cfg_doc_view.setPlainText(self.cfg_doc.text())
        self._render_cfg_fields()
        if not quiet:
            self.log("CFG :: 已载入 %s（%d 个字段）" % (SERVER_CFG.name, len(self.cfg_doc.keys())))

    # 可视化表格的尺寸常量：列宽交给 QGridLayout 按内容算，这里只留下限
    CFG_LABEL_MIN = 132        # 中文名一列的最小宽度
    CFG_KEY_MIN = 96           # 键名一列的最小宽度（窄窗口时省略中间）
    CFG_CTRL_MIN = 150         # 值控件一列的最小宽度（够放下 5 位数 + 微调箭头）
    CFG_ROW_H = 28             # 单行高度（含 QSS 的 2px 上下内边距）

    def _render_cfg_fields(self):
        """全部分组平铺成一张表：分组表头 + 「中文名 / 键名 / 值 / 单位」四列。

        旧版每行各自用 QHBoxLayout + 固定列宽（150/198），两个毛病：
          1) 值控件不给最小宽度 → 带箭头按钮的 QSpinBox 被 QSS 的 padding 挤窄，
             数字被硬裁成 "2("、"137("；选项框同理只露半个字；
          2) 键名一列固定 198，`serverNightTimeAcceleration` 这类长键名直接被切掉尾巴。
        改成一张跨组共用的 QGridLayout：列宽自动取最宽内容，行与行天然对齐。
        """
        if not hasattr(self, "cfg_grid") or self.cfg_doc is None:
            return
        if not hasattr(self, "_cfg_hold"):
            self._cfg_hold = []
        while self.cfg_grid.count():
            it = self.cfg_grid.takeAt(0)
            w = it.widget()
            if w:
                w.setParent(None)
                self._cfg_hold.append(w)   # 保活，避免连带控件被 GC 删除
        if not self.cfg_widgets:
            for spec in FIELDS:
                if spec.key in self.cfg_doc.keys():
                    self._make_control(spec)
        g = self.cfg_grid
        for r in range(g.rowCount()):                 # 清掉上一轮可能残留的行高
            g.setRowMinimumHeight(r, 0)
        g.setColumnMinimumWidth(0, self.CFG_LABEL_MIN)
        g.setColumnMinimumWidth(1, self.CFG_KEY_MIN)
        g.setColumnMinimumWidth(2, self.CFG_CTRL_MIN)
        g.setColumnStretch(4, 1)        # 末列吃掉剩余宽度，值列不会被拉成一条
        g.setVerticalSpacing(2)
        self.cfg_rows = []
        self.cfg_heads = []
        r = 0
        for group in GROUP_ORDER:
            specs = [s for s in FIELDS if s.group == group and s.key in self.cfg_widgets]
            if not specs:
                continue
            # ---- 分组表头（跨 5 列） ----
            head = QWidget()
            hh = QHBoxLayout(head)
            hh.setContentsMargins(0, 10, 0, 4)
            hh.setSpacing(8)
            name = QLabel(group)
            name.setObjectName("cfgGroup")
            num = QLabel("%d 项" % len(specs))
            num.setObjectName("cfgGroup")
            hh.addWidget(name)
            hh.addStretch(1)
            hh.addWidget(num)
            g.addWidget(head, r, 0, 1, 5)
            self.cfg_heads.append((head, group, num, len(specs)))
            r += 1
            # ---- 字段行 ----
            for spec in specs:
                cells = []
                lab = ElideLabel(spec.label, Qt.TextElideMode.ElideRight)
                lab.setObjectName("cfgLabel")
                key = ElideLabel(spec.key, Qt.TextElideMode.ElideMiddle)
                key.setObjectName("cfgKey")
                ctrl = self.cfg_widgets[spec.key]
                ctrl.setObjectName("cfgInput")
                tip = "%s\n%s" % (spec.key, spec.hint) if spec.hint else spec.key
                for w in (lab, key, ctrl):
                    w.setToolTip(tip)
                g.addWidget(lab, r, 0)
                g.addWidget(key, r, 1)
                if spec.kind == "text":
                    # 文本类（服务器名 / 描述 / 地图任务）占满右侧剩余宽度
                    ctrl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                    g.addWidget(ctrl, r, 2, 1, 3)
                else:
                    ctrl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                    ctrl.setFixedWidth(self.CFG_CTRL_MIN)   # 统一宽度：数值/选项/开关左边界与右边界都齐
                    g.addWidget(ctrl, r, 2)
                    if spec.kind != "bool" and spec.unit:
                        unit = QLabel(spec.unit)
                        unit.setObjectName("cfgUnit")
                        g.addWidget(unit, r, 3)
                g.setRowMinimumHeight(r, self.CFG_ROW_H)
                cells.extend([lab, key, ctrl])
                hay = ("%s %s %s" % (spec.label, spec.key, spec.group)).lower()
                self.cfg_rows.append((cells, hay, group))
                r += 1
        self.cfg_count_label.setText("共解析 %d 项" % len(self.cfg_widgets))
        self._filter_cfg_visual(self.cfg_search.text())

    def _filter_cfg_visual(self, text):
        q = text.strip().lower()
        hits = {}
        for cells, hay, group in getattr(self, "cfg_rows", []):
            ok = (q in hay) if q else True
            for w in cells:
                w.setVisible(ok)       # QGridLayout 会把「整行都隐藏」的行高度收成 0
            hits[group] = hits.get(group, 0) + (1 if ok else 0)
        for head, group, num, total in getattr(self, "cfg_heads", []):
            n = hits.get(group, 0)
            head.setVisible(n > 0)
            num.setText("%d/%d 项" % (n, total) if q else "%d 项" % total)

    def _make_control(self, spec):
        val = self.cfg_doc.value(spec.key)
        if spec.kind == "bool":
            w = QCheckBox("启用" if val else "关闭")
            w.setChecked(bool(val))
            w.setToolTip(spec.hint)
            w.toggled.connect(lambda checked, b=w: b.setText("启用" if checked else "关闭"))
        elif spec.kind == "int":
            w = QSpinBox()
            w.setRange(int(spec.minimum), int(spec.maximum))
            try:
                w.setValue(int(val))
            except (TypeError, ValueError):
                pass
            w.setToolTip(spec.hint)
        elif spec.kind == "float":
            w = QDoubleSpinBox()
            w.setRange(spec.minimum, spec.maximum)
            w.setDecimals(1)            # 这些参数都是 0.1 步进，2 位小数显示成 "3.00" 太啰嗦
            w.setSingleStep(0.1)
            try:
                w.setValue(float(val))
            except (TypeError, ValueError):
                pass
            w.setToolTip(spec.hint)
        elif spec.kind == "choice":
            w = QComboBox()
            for raw, disp in spec.options:
                w.addItem(disp, raw)
            cur = "" if val is None else str(val)
            idx = w.findData(cur)
            if idx < 0:
                w.insertItem(0, "%s · 未知" % cur, cur)
                w.setCurrentIndex(0)
            else:
                w.setCurrentIndex(idx)
            w.setToolTip(spec.hint)
        else:  # text
            w = QLineEdit("" if val is None else str(val))
            w.setToolTip(spec.hint)
            w.setMinimumWidth(200)      # 文本类跨 3 列，太短会看不见内容
        self.cfg_widgets[spec.key] = w
        return w

    def _ctl_value(self, spec):
        w = self.cfg_widgets.get(spec.key)
        if w is None:
            return None
        if spec.kind == "bool":
            return 1 if w.isChecked() else 0
        if spec.kind == "int":
            return w.value()
        if spec.kind == "float":
            return w.value()
        if spec.kind == "choice":
            return w.currentData()
        return w.text()

    def save_cfg_visual(self, quiet=False):
        if self.cfg_doc is None:
            self.reload_cfg_doc(quiet=True)
        if self.cfg_doc is None:
            return False
        changed = []
        for spec in FIELDS:
            if spec.key not in self.cfg_widgets:
                continue
            if self.cfg_doc.set_value(spec.key, self._ctl_value(spec)):
                changed.append(spec.key)
        if not changed:
            if not quiet:
                self.log("CFG :: 无改动，未写盘。")
            return True
        try:
            save_cfg_doc(self.cfg_doc, SERVER_CFG, self.cfg_enc, backup=True)
            self.log("CFG :: 已写入 %d 项改动 → %s（已留 .bak）" % (len(changed), SERVER_CFG.name))
            for k in changed:
                self.log("     %s = %s" % (k, self.cfg_doc.value(k)))
            return True
        except Exception as e:
            QMessageBox.critical(self, "CFG SAVE FAIL", str(e))
            self.log("ERROR :: CFG 保存失败：%s" % e)
            return False

    def backup_cfg_now(self):
        if not SERVER_CFG.is_file():
            QMessageBox.critical(self, "CFG MISSING", "找不到 %s" % SERVER_CFG)
            return
        bak = SERVER_CFG.with_name(SERVER_CFG.name + ".bak")
        shutil.copy2(SERVER_CFG, bak)
        prune_backups(SERVER_CFG, keep=1)
        self.log("CFG :: 已备份 → %s" % bak.name)

    def on_mission_changed(self, mission):
        """选地图：只载入该地图已绑定的模组配置，不立即改 CFG；须点「保存」才生效。"""
        if not mission or self.mission_editing:
            return
        pmap = self.cfg.get("profile_map", {})
        bound = pmap.get(mission, "") if isinstance(pmap, dict) else ""
        self.profiles_edit.setText(bound or "")
        if bound:
            self.log("MAP :: 已选择 %s（绑定模组配置 %s）— 须点「保存」才生效" % (mission, bound))
        else:
            self.log("MAP :: 已选择 %s（模组配置默认）— 须点「保存」才生效" % mission)

    def new_map_profile(self):
        """新建与该地图绑定的专属模组配置文件夹。"""
        mission = self.mission_combo.currentText().strip()
        if not mission:
            QMessageBox.warning(self, "新建模组配置", "请先选择一个地图。")
            return
        name = suggest_profile(mission)  # 默认代号，或按地形名生成（新地图也支持）
        target = SERVER_EXE.parent / name
        if target.is_dir():
            QMessageBox.information(
                self, "新建模组配置",
                "目录 %s 已存在，已直接选用并与当前地图绑定。" % name)
        else:
            try:
                target.mkdir(parents=True, exist_ok=True)
                self.log("MAPCFG :: 已创建模组配置目录 %s" % target)
            except Exception as e:
                QMessageBox.critical(self, "新建失败", "创建目录失败：%s\n%s" % (target, e))
                return
        self.profiles_edit.setText(name)
        pmap = self.cfg.get("profile_map", {})
        if not isinstance(pmap, dict):
            pmap = {}
        pmap[mission] = name
        self.cfg["profile_map"] = pmap
        self.cfg["profiles"] = name
        self.save_config(quiet=True)
        self.log("MAPCFG :: 已新建 %s 并与地图 %s 绑定（点「保存」后随地图一起生效）" % (name, mission))

    def choose_profile_folder(self):
        """「选择」按钮：从磁盘挑一个已存在的模组配置文件夹（服务端 -profiles 目录）。

        DayZServer 目录内的文件夹存相对名（-profiles=A_Profiles，跟包走、换机器不改）；
        目录外的存绝对路径（Popen 传列表，路径带空格也不会被拆开）。
        选完立即与当前地图绑定，并探测目录里有没有 ExpansionMod / VPP / Inedia / 存档。
        """
        mission = self.mission_combo.currentText().strip()
        if not mission:
            QMessageBox.warning(self, "选择模组配置", "请先选择一个地图。")
            return
        base = SERVER_EXE.parent
        start = str(base)
        try:
            ok, cur, _created = self.ensure_profile_dir(quiet=True)
            if ok and cur.is_dir():
                start = str(cur)
        except Exception:
            pass
        chosen = QFileDialog.getExistingDirectory(
            self, "选择模组配置文件夹（服务端 -profiles 目录）", start,
            QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks)
        if not chosen:
            self.log("MAPCFG :: 已取消选择模组配置文件夹")
            return
        p = Path(chosen)
        if not p.is_dir():
            QMessageBox.warning(self, "选择模组配置", "该路径不是文件夹：\n%s" % p)
            return
        rel = None
        try:
            rel = p.resolve().relative_to(base.resolve())
        except Exception:
            rel = None
        if rel is not None:
            if str(rel) in ("", "."):
                QMessageBox.warning(
                    self, "选择模组配置",
                    "不能把 DayZServer 根目录本身当作模组配置目录，\n"
                    "请选择它下面的某个子文件夹（例如 A_Profiles）。")
                return
            name = str(rel)
        else:
            reply = QMessageBox.question(
                self, "模组配置在服务器目录之外",
                "所选文件夹不在 DayZServer 目录内：\n%s\n\n"
                "将按绝对路径使用，启动参数为 -profiles=%s\n"
                "（换机器或挪动目录后会失效，需重新选择）。\n\n继续吗？" % (p, p),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply != QMessageBox.Yes:
                self.log("MAPCFG :: 已取消使用目录外路径 %s" % p)
                return
            name = str(p)

        self.profiles_edit.setText(name)
        ok, pdir, created = self.ensure_profile_dir(quiet=True)
        # 目录内容探测：让用户一眼确认选中的是不是真正在用的那份配置
        marks = []
        for probe, label in (("ExpansionMod", "Expansion"),
                             ("VPPAdminTools", "VPP"),
                             ("Inedia", "Inedia AI"),
                             ("bliss", "原版存档"),
                             ("db", "db")):
            if (pdir / probe).is_dir():
                marks.append(label)
        rpts = len(list(pdir.glob("*.RPT")))
        if rpts:
            marks.append("%d 个 RPT" % rpts)
        pmap = self.cfg.get("profile_map", {})
        if not isinstance(pmap, dict):
            pmap = {}
        pmap[mission] = name
        self.cfg["profile_map"] = pmap
        self.cfg["profiles"] = name
        self.save_config(quiet=True)
        self.log("MAPCFG :: 已选择模组配置 %s%s  ->  %s" % (
            name, "（本次新建）" if created else "（已存在）", pdir))
        if marks:
            self.log("MAPCFG :: 目录内容：%s" % " / ".join(marks))
        else:
            self.log("MAPCFG :: 提示：该目录暂无 ExpansionMod / VPPAdminTools / Inedia / 存档，"
                     "若为空目录则服务端首次启动会自动初始化")
        self.log("MAPCFG :: 已与地图 %s 绑定（点「保存」后随地图一起生效）" % mission)
        self.update_status()

    def apply_map_change(self):
        """保存按钮：确认后才真正换图——同步 CFG template + 备份 + 绑定模组配置。"""
        mission = self.mission_combo.currentText().strip()
        if not mission:
            QMessageBox.warning(self, "更换地图", "请先选择一个地图。")
            return
        prof = self.profiles_edit.text().strip()
        cur_template = self.cfg_doc.value("template") if self.cfg_doc else ""
        pmap = self.cfg.get("profile_map", {})
        if not isinstance(pmap, dict):
            pmap = {}
        if prof:
            detail = "· 模组配置：%s（与该地图绑定）" % prof
        else:
            detail = "· 模组配置：默认 A_Profiles（不绑定）"
        reply = QMessageBox.question(
            self, "保存并更换地图",
            "确认更换地图为：%s\n\n"
            "当前生效地图：%s\n"
            "此操作会：\n"
            "  · 修改 serverDZ.cfg 的 template 字段（自动备份原 CFG）\n"
            "  · %s\n\n"
            "点 Yes 后地图才真正切换。是否继续？" %
            (mission, str(cur_template) or "(无)", detail),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            self.log("MAP :: 已取消换图，template 保持 %s" % (str(cur_template) or "(无)"))
            return
        # 先把 CFG 页已有改动落盘，再改 template（保证不丢失其它编辑）
        if self.cfg_widgets:
            self.save_cfg_visual(quiet=True)
        if self.cfg_doc and "template" in self.cfg_doc.entries:
            self.cfg_doc.set_value("template", mission)
            try:
                save_cfg_doc(self.cfg_doc, SERVER_CFG, self.cfg_enc, backup=True)
                self.log("MAP :: 已保存并切换地图 template = %s（原 CFG 已备份）" % mission)
            except Exception as e:
                QMessageBox.critical(self, "CFG SYNC FAIL", str(e))
                self.log("ERROR :: 地图同步 CFG 失败：%s" % e)
                return
        w = self.cfg_widgets.get("template")
        if isinstance(w, QLineEdit):
            w.setText(mission)
        # 绑定或解除绑定模组配置
        if prof:
            pmap[mission] = prof
            self.log("MAPCFG :: %s 绑定模组配置 %s" % (mission, prof))
        else:
            pmap.pop(mission, None)
            self.log("MAPCFG :: %s 使用默认模组配置（A_Profiles）" % mission)
        self.cfg["profile_map"] = pmap
        self.cfg["mission"] = mission
        self.cfg["profiles"] = prof or DEFAULT_PROFILE
        self.save_config(quiet=True)
        ok, pdir, created = self.ensure_profile_dir(quiet=True)   # 换图/换配置后立刻建好新目录
        if created:
            self.log("PROFILE :: 已为新绑定新建目录 %s（启动参数 -profiles=%s）" % (pdir, pdir.name))
        elif not ok:
            self.log("PROFILE :: 新目录不可用 %s" % pdir)
        self.update_status()

    def resolve_profile_name(self):
        """当前生效的 -profiles 名字；留空回落默认 A_Profiles（不再建 !Server-Profiles）。"""
        return self.profiles_edit.text().strip() or DEFAULT_PROFILE

    def ensure_profile_dir(self, quiet=False, interactive=False):
        """确保 -profiles 指向的目录真实存在（纯净包本来没有这个文件夹，由软件代建）。

        返回 (ok, 目录, 是否本次新建)。任何“要用这个目录”的场合都调它：
        启动程序、点刷新、改输入框、换图绑定、启动服务端——参数与目录永远一致。
        """
        # 客户端模式：本机不开服，profiles 是服务端专属目录，一律不创建
        if getattr(self, "client_mode", False):
            return False, SERVER_EXE.parent / self.resolve_profile_name(), False
        prof = self.resolve_profile_name()
        if not self.profiles_edit.text().strip():
            self.profiles_edit.setText(prof)        # 空值落成默认名，参数才不会是空字符串
        target = SERVER_EXE.parent / prof
        if target.is_dir():
            return True, target, False
        if not SERVER_DIR.is_dir():
            if not quiet:
                self.log("PROFILE :: 服务端目录不存在，暂不创建 %s" % target)
            return False, target, False
        try:
            target.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            self.log("ERROR :: 创建模组配置目录失败 %s（%s）" % (target, e))
            if interactive:
                QMessageBox.critical(self, "PROFILE MKDIR FAIL", "无法创建模组配置目录：\n%s\n\n%s"
                                     % (target, e))
            return False, target, False
        self.log("PROFILE :: 纯净包没有该文件夹，已自动新建 %s（启动参数 -profiles=%s）" % (target, prof))
        return True, target, True

    def on_profiles_edited(self):
        """手改了模组配置名：立刻按新名字建目录，启动参数下次启动自动跟随。

        留空也走这里：落成默认 A_Profiles 并建目录，参数才不会传空字符串。
        """
        ok, pdir, created = self.ensure_profile_dir(quiet=True)
        if created:
            self.log("PROFILE :: 已切换到新目录，启动参数将使用 -profiles=%s" % pdir.name)
        elif ok:
            self.log("PROFILE :: 模组配置目录已存在 %s，启动参数 -profiles=%s" % (pdir, pdir.name))
        else:
            self.log("PROFILE :: 目录不可用 %s" % pdir)
        self.update_status()

    # ---------- MOD ----------
    def _mod_targets(self, raw):
        """由列表里的模组路径，算出要操作的端。

        ★客户端模式下只有客户端这一端：那台机器上根本没有 DayZServer，
          若仍按双端建链接，会在 DayZ\\ 旁边凭空长出一个 DayZServer\\@XXX 目录。
        """
        name = Path(raw).name
        if not name.startswith("@"):
            name = "@" + name
        if getattr(self, "client_mode", False):
            return name, [ROOT / "DayZ" / name]
        return name, [ROOT / "DayZ" / name, ROOT / "DayZServer" / name]

    # ---------- 签名密钥（verifySignatures=2 时缺 key 会把客户端踢出） ----------
    def install_mod_keys(self, mod_dir):
        """把模组自带 keys/*.bikey 装进服务端（和客户端）的 keys 目录。

        返回 (新增, 已存在, 失败)；不改动模组本身，只补 key 文件。
        """
        files = mod_key_files(mod_dir)
        added, existed, failed = [], [], []
        if not files:
            return added, existed, failed
        # 服务端必装（verifySignatures=2 就是在服务端做校验）；
        # 客户端只在它本来就有 keys 目录时才补，避免凭空造客户端目录改变其行为。
        # ★客户端模式：本机没有服务端，只补客户端 keys（有才补），别在 DayZServer 下造目录。
        if getattr(self, "client_mode", False):
            bases = [CLIENT_DIR] if (CLIENT_DIR / "keys").is_dir() else []
        else:
            bases = [SERVER_DIR]
            if (CLIENT_DIR / "keys").is_dir():
                bases.append(CLIENT_DIR)
        for base in bases:
            for f in files:
                dst = base / "keys" / f.name
                if dst.exists():
                    existed.append("%s/%s" % (base.name, f.name))
                    continue
                try:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst)
                    added.append("%s/%s" % (base.name, f.name))
                except Exception as e:
                    failed.append("%s/%s（%s）" % (base.name, f.name, e))
        return added, existed, failed

    def sync_mod_keys(self, quiet=False):
        """按当前挂载列表补齐所有模组签名密钥；返回 (新增数, 相关模组数, 失败数, 缺 key 模组)。

        ★ verifySignatures = 0 时服务端根本不校验签名，装 .bikey 毫无意义：
          直接短路返回，单机离线整合包就不用为这堆密钥操心。
        """
        if cfg_verify_signatures() == 0:
            if not quiet:
                self.log("KEYS :: serverDZ.cfg 已关闭签名校验（verifySignatures = 0），无需安装密钥")
            return 0, 0, 0, []
        if getattr(self, "client_mode", False):
            # 客户端模式：本机没有服务端，别往 DayZServer\keys 里造目录
            if not quiet:
                self.log("KEYS :: 客户端模式，跳过签名密钥安装（密钥装在开服那台机器上）")
            return 0, 0, 0, []
        records, seen = [], set()
        for widget in (self.mods_list, self.server_mods_list):
            for rec in self.list_items(widget):
                norm = str(rec).lower()
                if norm not in seen:
                    seen.add(norm)
                    records.append(str(rec))
        added_total, mods_hit, failed_total, no_key = 0, [], 0, []
        for rec in records:
            name = Path(rec).name
            src = None
            for cand in (CLIENT_DIR / name, SERVER_DIR / name, ROOT / "模组" / name):
                if cand.is_dir() and mod_key_files(cand):
                    src = cand
                    break
            if src is None:
                # 有 .bisign 却找不到 keys → 无法自动修，只能提示
                for cand in (CLIENT_DIR / name, SERVER_DIR / name):
                    if cand.is_dir() and mod_has_signature(cand):
                        no_key.append(name)
                        break
                continue
            added, _existed, failed = self.install_mod_keys(src)
            if added:
                added_total += len(added)
                mods_hit.append(name)
                self.log("KEYS :: %s 缺少签名密钥，已自动安装 %d 个（%s）"
                         % (name, len(added), ", ".join(sorted({Path(a).name for a in added}))))
            failed_total += len(failed)
            for f in failed:
                self.log("ERROR :: 安装签名密钥失败 %s" % f)
        if no_key:
            self.log("WARN :: 以下模组带 .bisign 但找不到 keys\\*.bikey，服务端无法校验：%s"
                     % ", ".join(no_key))
        if not quiet and added_total == 0 and not no_key:
            self.log("KEYS :: 所有已挂载模组的签名密钥均已就位")
        return added_total, len(mods_hit), failed_total, no_key

    def key_state(self):
        """签名密钥体检：返回 (是否正常, 现状文字, 补充说明)。"""
        vs = cfg_verify_signatures()
        if vs == 0:
            return True, "已关闭校验（verifySignatures = 0）", \
                   "服务端不校验 PBO 签名，模组无需 .bikey；单机离线整合包推荐保持 0"
        _, hit, failed, no_key = self.sync_mod_keys(quiet=True)
        recs = []
        for widget in (self.mods_list, self.server_mods_list):
            recs += self.list_items(widget)
        if not recs:
            return True, "无模组需要密钥", ""
        kdir = SERVER_DIR / "keys"
        cnt = len(list(kdir.glob("*.bikey"))) if kdir.is_dir() else 0
        if failed:
            return False, "安装失败 %d 个" % failed, "检查 DayZServer\\keys 写入权限"
        detail = "服务端 keys 共 %d 个 .bikey" % cnt
        if hit:
            detail += "；本次补装 %d 个模组的密钥" % hit
        if no_key:
            # 模组自带 .bisign 却没有 keys 目录：实测 1.30 服务端会跳过校验（如 @EXP），
            # 所以不当失败处理，只在明细里点名，便于出问题时定位。
            detail += "；%d 个模组自带签名但未提供 keys（%s）" % (
                len(no_key), "、".join(no_key[:4]))
        if vs is None:
            return True, detail, "serverDZ.cfg 里没读到 verifySignatures，按默认（2）处理"
        return True, detail, "verifySignatures=%d 时缺 .bikey 的模组会让客户端被踢（0x00040074）；本项会自动补齐，或把签名校验改成 0" % vs


    def _pick_mod_dirs(self):
        """调用 Windows 系统原生目录框；循环选择实现多选（原生框本身一次只能选一个）。

        原生 getExistingDirectory 单选返回的是用户点中的目录本身（不是父目录），
        所以不会有 Qt 仿系统框 selectedFiles() 只认输入框的坑。
        """
        start = str(ROOT / "DayZ")
        if not Path(start).is_dir():
            start = str(ROOT)
        picked = []
        while True:
            caption = "选择 MOD 文件夹（已选 %d 个，取消即结束）" % len(picked)
            d = QFileDialog.getExistingDirectory(self, caption, start)
            if not d:
                break
            if d in picked:
                self.log("ADD :: 已选过，跳过重复目录：%s" % d)
                start = str(Path(d).parent)
                continue
            picked.append(d)
            start = str(Path(d).parent)
            dlg = HackerDialog(
                self, "继续添加模组？",
                "已选择 %d 个：\n%s\n\n是否继续选择下一个模组文件夹？" %
                (len(picked), "\n".join("  · %s" % Path(p).name for p in picked)),
                ["继续添加", "完成"], default_index=1)
            dlg.exec()
            if dlg.result_index != 0:  # 点「完成」或取消
                break
        return picked

    def add_mod(self, widget, key):
        """选择模组文件夹（可多选）→ 后台复制到客户端/服务端两端，避免大目录卡死 GUI。"""
        if self._copy_worker is not None and self._copy_worker.isRunning():
            QMessageBox.information(self, "BUSY", "还有模组正在复制，请稍候。")
            return
        dirs = self._pick_mod_dirs()
        if not dirs:
            return
        self._add_mod_paths(widget, key, dirs)

    def _pick_mod_container(self):
        """原生目录框：选择一个「装着多个 @ 模组」的父文件夹。"""
        start = ROOT / "模组"
        if not start.is_dir():
            start = ROOT / "DayZ"
        if not start.is_dir():
            start = ROOT
        return QFileDialog.getExistingDirectory(
            self, "选择包含 @ 模组的文件夹（只扫描选中目录的下一级）", str(start))

    @staticmethod
    def _scan_mod_container(folder):
        """返回目录下所有 @ 开头的模组子目录；若选中的目录本身就是 @ 模组则用其自身。"""
        root = Path(folder)
        if not root.is_dir():
            return []
        if root.name.startswith("@"):
            return [str(root)]
        try:
            return [str(p) for p in sorted(root.iterdir(), key=lambda x: x.name.casefold())
                    if p.is_dir() and p.name.startswith("@")]
        except OSError:
            return []

    def add_mods_from_folder(self, widget, key):
        """选择一个文件夹 → 扫描其中所有 @ 模组 → 复用后台双端复制流程。"""
        if self._copy_worker is not None and self._copy_worker.isRunning():
            QMessageBox.information(self, "BUSY", "还有模组正在复制，请稍候。")
            return
        folder = self._pick_mod_container()
        if not folder:
            return
        dirs = self._scan_mod_container(folder)
        if not dirs:
            self.log("ADD-FOLDER :: %s 下没有 @ 开头的模组文件夹（仅扫描下一级）。" % folder)
            QMessageBox.information(
                self, "未找到模组",
                "所选文件夹的下一级没有 @ 开头的模组目录。\n\n"
                "请选择包含 @XXX 子文件夹的目录，例如整合包里的「模组」文件夹。")
            return
        names = [Path(p).name for p in dirs]
        self.log("ADD-FOLDER :: 在 %s 扫描到 %d 个 @ 模组：%s" %
                 (folder, len(dirs), ", ".join(names)))
        self._add_mod_paths(widget, key, dirs)

    # ---------- 链接式模组管理：双端共享一份实体，不复制 ----------
    def link_mods_from_folder(self, widget, key):
        """选择一个文件夹 → 为其中每个 @ 模组建立目录链接（客户端模式只建客户端端）。"""
        if getattr(self, "client_mode", False) and key == "server_mods":
            self._warn_dark(
                "客户端模式",
                "当前是「客户端模式」：本机不部署服务端，因此不管理「服务端模组」。\n\n"
                "服务端模组只在开服那台机器上链接（在那边取消客户端模式后操作）。\n"
                "本机只需要把模组链接进 DayZ 目录即可进服。")
            return
        folder = self._pick_mod_container()
        if not folder:
            return
        dirs = self._scan_mod_container(folder)
        if not dirs:
            self.log("LINK :: %s 下没有 @ 开头的模组文件夹（仅扫描下一级）。" % folder)
            self._warn_dark("未找到模组",
                            "所选文件夹的下一级没有 @ 开头的模组目录。\n\n"
                            "请选择包含 @XXX 子文件夹的目录，例如整合包里的「模组」文件夹。")
            return
        tag = "MODULES" if key == "mods" else "SERVER-MOD"
        self.log("LINK :: 在 %s 扫描到 %d 个 @ 模组：%s"
                 % (folder, len(dirs), ", ".join(Path(p).name for p in dirs)))
        linked, dup, failed, real_dirs = [], [], [], []
        repaired = []          # 已在列表、但缺某一端 → 这次补齐的条目
        for d in dirs:
            src = Path(d)
            name = src.name
            record = str(ROOT / "DayZ" / name)
            already = record in self.list_items(widget)
            targets = self._mod_targets(name)[1]
            real_ends, err, done, created = [], None, 0, 0
            for t in targets:
                try:
                    same_src = t.resolve() == src.resolve()
                except OSError:
                    same_src = False
                if is_junction(t):
                    try:
                        same_tgt = Path(junction_target_real(t)).resolve() == src.resolve()
                    except OSError:
                        same_tgt = False
                    if same_tgt:
                        done += 1
                        continue
                    remove_junction(t)          # 指向别处 → 先拆再建
                elif t.exists():
                    if same_src:
                        done += 1
                    else:
                        real_ends.append((str(t), count_files(t)))
                    continue                    # 另一端也要检查，不能 break
                ok, msg = make_junction(t, src)
                if ok:
                    done += 1
                    created += 1
                else:
                    err = "%s → %s：%s" % (name, t, msg)
                    break
            if real_ends:
                real_dirs.append((name, str(src), real_ends))
                continue
            if err:
                failed.append(err)
                self.log("LINK :: 失败 %s" % err)
                continue
            if not created:
                # 这一端（或多端）本来就齐，无需补
                dup.append(name)
                continue
            if not already:
                self.add_item(widget, record)
                linked.append(name)
            else:
                # ★切模式后回到本函数：条目已在列表，但缺某一端 —— 必须把缺的那端补上
                repaired.append(name)
            if getattr(self, "client_mode", False):
                self.log("LINK [%s] %s → 客户端链接已建立（%d/%d 端，客户端模式不碰服务端）"
                         % (tag, name, done, len(targets)))
            else:
                self.log("LINK [%s] %s → 双端链接已建立（%d/2 端）" % (tag, name, done))
            added, _existed, kfail = self.install_mod_keys(src)
            if added:
                self.log("     ↳ 已安装签名密钥 %d 个" % len(added))
            if kfail:
                self.log("     ↳ 签名密钥安装失败：%s" % ", ".join(kfail))

        # 已存在真实目录副本 → 可选转成链接（释放第二份空间）
        converted, convert_names = [], []
        if real_dirs:
            body = ("以下位置已经是真实目录副本（不是链接）：\n\n"
                    + "\n".join("  · %s → %s（%d 个文件）" % (nm, tp, nd)
                                for nm, _s, ends in real_dirs[:15] for tp, nd in ends)
                    + ("\n  …（共 %d 个模组）" % len(real_dirs) if len(real_dirs) > 15 else "")
                    + "\n\n要不要把它们改成链接？\n"
                      "· 会删除副本，再建立指向源模组文件夹的链接\n"
                      "· 源目录不受影响，文件数会逐个校验，不一致的直接跳过\n"
                      "· 改完后双端共用一份实体，可释放大量空间\n\n"
                      "如果还想保留副本（例如要直接打包发给别人），选「保持不动」。")
            if self._warn_dark("发现真实目录副本", body,
                               buttons=("改为链接", "保持不动"), default_index=1) == 0:
                for nm, src_str, ends in real_dirs:
                    sp = Path(src_str)
                    ns = count_files(sp)
                    if ns == 0:
                        failed.append("%s：源目录为空或不可读，未转换" % nm)
                        continue
                    ok_all = True
                    for tp, nd in ends:
                        if nd != ns:
                            failed.append("%s：%s 有 %d 个文件 / 源 %d 个，不一致，未动"
                                          % (nm, tp, nd, ns))
                            self.log("LINK :: 跳过转换 %s（文件数 %d != %d）" % (tp, nd, ns))
                            ok_all = False
                            continue
                        real = Path(tp)
                        try:
                            shutil.rmtree(real)
                        except OSError as e:
                            failed.append("%s：删除副本失败（%s）" % (tp, e))
                            ok_all = False
                            continue
                        ok, msg = make_junction(real, sp)
                        if ok:
                            converted.append(str(real))
                            self.log("LINK :: %s 已由实体副本转为链接（释放 %d 个文件）"
                                     % (tp, nd))
                        else:
                            failed.append("%s：建链接失败（%s）" % (tp, msg))
                            ok_all = False
                    if ok_all:
                        convert_names.append(nm)
                        record = str(ROOT / "DayZ" / nm)
                        if record not in self.list_items(widget):
                            self.add_item(widget, record)
                        self.install_mod_keys(sp)

        self.save_config(quiet=True)
        try:
            self.refresh_mod_marks()
        except Exception:
            pass
        self.update_status()

        lines = []
        if linked:
            lines.append("已建立链接 %d 个：\n  · %s" % (len(linked), "\n  · ".join(linked)))
        if repaired:
            lines.append("已补齐缺失的一端 %d 个（例：切回服务端模式后补上服务端链接）：\n  · %s"
                         % (len(repaired), "\n  · ".join(repaired)))
        if converted:
            lines.append("已把 %d 处实体副本转为链接：\n  · %s"
                         % (len(converted), "\n  · ".join(converted)))
        if dup:
            lines.append("已在列表，跳过 %d 个：\n  · %s" % (len(dup), "\n  · ".join(dup)))
        if real_dirs and not converted:
            kept_list = [tp for _nm, _s, ends in real_dirs for tp, _nd in ends]
            lines.append("保留未动的真实目录 %d 处：\n  · %s"
                         % (len(kept_list), "\n  · ".join(kept_list)))
        if failed:
            lines.append("失败 %d 个：\n  · %s" % (len(failed), "\n  · ".join(failed)))
        if not lines:
            lines.append("没有需要处理的模组。")
        self._warn_dark("链接结果", "\n\n".join(lines))

    def unlink_mod(self, widget):
        """解除选中模组的目录链接，并从挂载列表移除（实体文件不动）。"""
        items = list(widget.selectedItems())
        if not items:
            return
        if getattr(self, "client_mode", False) and widget is getattr(self, "server_mods_list", None):
            self._warn_dark("客户端模式",
                            "当前是「客户端模式」：本机没有服务端，不操作「服务端模组」。\n\n"
                            "需要清理服务端模组请到开服那台机器上操作。")
            return
        names = [Path(it.data(Qt.UserRole)).name for it in items]
        where = "客户端" if getattr(self, "client_mode", False) else "客户端+服务端"
        dlg = HackerDialog(
            self, "解除模组链接",
            "将解除以下模组在【%s】的目录链接，并从挂载列表移除：\n\n" % where
            + "\n".join("  · %s" % n for n in names)
            + "\n\n只删除链接本身，模组实体文件仍保留在「模组」文件夹里（不会丢）。\n"
              "如果某一端是真实目录副本，会保留不动并单独提示。\n\n是否继续？",
            ["Yes", "No"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("UNLINK :: 已取消 %s" % ", ".join(names))
            return
        for it in items:
            name, removed, kept = self._unlink_mod_dirs(it)
            self.log("UNLINK %s" % it.data(Qt.UserRole))
            if removed:
                self.log("     ↳ 已拆链接：%s" % "; ".join(removed))
            if kept:
                self.log("     ↳ 保留真实目录（未删除）：%s" % "; ".join(kept))
                self._warn_dark("保留真实目录",
                                "以下位置是真实目录（不是链接），已保留未删除：\n\n  · "
                                + "\n  · ".join(kept)
                                + "\n\n需要清理请手动删除。")
            widget.takeItem(widget.row(it))
        self.save_config(quiet=True)
        self.update_status()

    def _unlink_mod_dirs(self, item):
        """拆掉两端链接（真实目录一律保留），返回 (name, removed, kept)。"""
        name, targets = self._mod_targets(item.data(Qt.UserRole))
        removed, kept = [], []
        for t in targets:
            if is_junction(t):
                ok, err = remove_junction(t)
                if ok:
                    removed.append(str(t))
                else:
                    self.log("ERROR :: 拆链接失败 %s（%s）" % (t, err))
            elif t.exists():
                kept.append(str(t))
        return name, removed, kept

    def _add_mod_paths(self, widget, key, dirs):
        """共用的入列逻辑：过滤重复/无效目录，启动后台复制。"""
        if self._copy_worker is not None and self._copy_worker.isRunning():
            QMessageBox.information(self, "BUSY", "还有模组正在复制，请稍候。")
            return
        jobs, dup, invalid = [], [], []
        for d in dirs:
            src = Path(d)
            name, targets = self._mod_targets(str(src))
            if not src.is_dir():
                invalid.append(src.name)
                continue
            record = str(ROOT / "DayZ" / name)
            if record in self.list_items(widget):
                dup.append(name)
                continue
            jobs.append((str(src), name, targets, record))
        if invalid:
            self.log("ADD :: 跳过非文件夹：%s" % ", ".join(invalid))
        if dup:
            self.log("ADD :: 已在列表中，跳过：%s" % ", ".join(dup))
        if not jobs:
            QMessageBox.information(self, "EXISTS", "所选模组都已在列表或无效，没有可添加的项。")
            return
        names = [j[1] for j in jobs]
        self.log("ADD :: 开始后台复制 %d 个模组：%s（界面保持可用）" % (len(jobs), ", ".join(names)))
        self._copy_ctx = (widget, key)
        worker = ModCopyWorker(jobs, self)
        worker.progress.connect(self.log)
        worker.all_done.connect(self._on_mod_copy_done)
        self._copy_worker = worker
        worker.start()

    def _on_mod_copy_done(self, items, errors):
        """后台复制完成回调（主线程执行）：更新列表与日志。"""
        widget, key = getattr(self, "_copy_ctx", (None, None))
        tag = "MODULES" if key == "mods" else "SERVER-MOD"
        for name, record, copied, skipped in items:
            if widget is not None and record not in self.list_items(widget):
                self.add_item(widget, record)
            self.log("ADD [%s] %s" % (tag, name))
            if copied:
                self.log("     ↳ 已复制到双端：%s" % ", ".join(copied))
            if skipped:
                self.log("     ↳ 跳过：%s" % ", ".join(skipped))
            self.log("     ↳ 双端 -mod 均挂载 %s（%s）" % (name, "客户端+服务端" if key == "mods" else "服务端"))
            # 关键：模组自带 keys/*.bikey 必须进 DayZServer\keys，否则 verifySignatures=2
            # 时客户端会被踢（0x00040074 数据验证错误，报“客户端使用了服务器没有的模组”）。
            added, _existed, kfail = self.install_mod_keys(Path(record))
            if added:
                self.log("     ↳ 已安装签名密钥 %d 个：%s"
                         % (len(added), ", ".join(sorted({Path(a).name for a in added}))))
            if kfail:
                self.log("     ↳ 签名密钥安装失败：%s" % ", ".join(kfail))
        for e in errors:
            self.log("ERROR :: %s" % e)
        if errors:
            QMessageBox.warning(self, "COPY FAIL", "有 %d 个模组复制失败（已回滚）：\n\n%s" %
                                (len(errors), "\n".join(errors)))
        self.log("ADD :: 后台复制结束，成功 %d / 失败 %d。" % (len(items), len(errors)))
        self.save_config(quiet=True)   # 立即落盘，避免下次打开列表丢失
        self._copy_worker = None

    def _purge_mod_dirs(self, item):
        """把某条模组在客户端+服务端的目录移入回收站，返回被清理的路径列表。"""
        name, targets = self._mod_targets(item.data(Qt.UserRole))
        purged = []
        for t in targets:
            if not t.exists():
                continue
            ok, err = move_to_recycle_bin(t)
            if ok:
                purged.append(str(t))
            else:
                QMessageBox.warning(self, "回收站失败", "无法移入回收站：%s\n%s\n\n请手动删除该目录。" % (t, err))
        return name, purged

    def remove_mod(self, widget):
        items = list(widget.selectedItems())
        if not items:
            return
        names = [Path(it.data(Qt.UserRole)).name for it in items]
        dlg = HackerDialog(
            self, "删除模组",
            "将把以下模组从列表移除，并把它们在【客户端+服务端】的文件夹移入回收站（可还原）：\n\n"
            + "\n".join("  · %s" % n for n in names)
            + "\n\n是否继续？",
            ["Yes", "No"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("DELMOD :: 已取消删除 %s" % ", ".join(names))
            return
        for it in items:
            name, purged = self._purge_mod_dirs(it)
            self.log("REMOVE %s" % it.data(Qt.UserRole))
            if purged:
                self.log("     ↳ 已移入回收站：%s" % "; ".join(purged))
            widget.takeItem(widget.row(it))
        self.save_config(quiet=True)

    def remove_item(self, widget, item):
        """双击单条 = 解除链接：与「删除链接模组」按钮共用同一套逻辑（实体不动）。"""
        if item is None or widget.row(item) < 0:
            return
        widget.setCurrentItem(item)
        self.unlink_mod(widget)

    # ---------- Steam ID / 账号名 ----------
    def do_scan_ids(self):
        sid, src = scan_steam_id()
        if not sid:
            self.scan_results = []
            self.id_display.setText("未找到 Steam64 ID")
            self.id_detail.setText("C 盘 Goldberg 存档尚未生成 ID。")
            QMessageBox.information(
                self, "未找到 Steam64 ID",
                "C 盘 Goldberg SteamEmu Saves 目录里还没有生成 ID 文件。\n\n"
                "这个 ID 是游戏/服务端启动后才生成的，请先运行一次服务端或客户端，"
                "再到这里点 SCAN ID。\n\n路径：%s" %
                (gse_user_base() / "settings" / "user_steam_id.txt"))
            self.log("SCAN :: 未找到 C 盘生成的 Steam64 ID — 请先运行一次服务端/客户端。")
            return
        self.scan_results = [(src, sid, True)]
        self.id_display.setText(sid)
        self.id_detail.setText("[生成] %s → %s" % (sid, src))
        self.log("SCAN :: C盘生效ID = %s" % sid)
        self.log("     @ %s" % src)

    def copy_id(self):
        if not self.scan_results:
            self.do_scan_ids()
        if not self.scan_results:
            QMessageBox.information(self, "NO ID", "没有可复制的 Steam64 ID（请先运行一次服务端）。")
            return
        QGuiApplication.clipboard().setText(self.scan_results[0][1])
        self.log("COPY :: 已复制 Steam64 ID 到剪贴板。")

    def reload_account_name(self):
        self.account_edit.setText(read_gse_account())

    def save_account_name(self):
        name = self.account_edit.text().strip()
        if not name:
            QMessageBox.information(self, "EMPTY", "账号名不能为空。")
            return
        try:
            p = write_gse_account(name)
            self.log("ACCOUNT :: 已写入 GSE 账号名 '%s' → %s（重启游戏生效）" % (name, p))
        except Exception as e:
            QMessageBox.critical(self, "ACCOUNT FAIL", str(e))

    # ---------- 启动 ----------
    def _live_mod_paths(self, widget, root, label):
        """只返回 root 下真实存在的模组路径，缺失的从启动参数里剔除并记日志。"""
        ok, gone = [], []
        for p in self.list_items(widget):
            nm = Path(str(p)).name
            if (root / nm).is_dir():
                ok.append(str(root / nm))
            else:
                gone.append(nm)
        if gone:
            self.log("CMD :: %s 下缺失，已从启动参数剔除 %d 项：%s"
                     % (label, len(gone), ", ".join(gone)))
        return ok

    def build_server_cmd(self):
        mods = join_mods(self._live_mod_paths(self.mods_list, SERVER_DIR, "服务端 DayZServer"))
        server_mods = join_mods(self._live_mod_paths(self.server_mods_list, SERVER_DIR, "服务端 DayZServer"))
        port = self.port_edit.text().strip() or "2302"
        # profiles 目录由软件负责创建/切换：参数里永远写当前生效的名字，目录不存在就先建
        ok, pdir, created = self.ensure_profile_dir(quiet=True)
        profiles = self.resolve_profile_name()
        if created:
            self.log("PROFILE :: 启动前新建模组配置目录 %s" % pdir)
        elif not ok:
            self.log("WARN :: 模组配置目录不可用 %s，服务端将自行创建" % pdir)
        # 1.30 实测：绝对不能传 -mission=<任务名>。传了会让脚本虚拟机里的 $mission: 解析失败
        # （RPT：File does not exist: '$mission:cfgeconomycore.xml' →
        #  'Mission script has no main function, player connect will stay disabled!'），
        # 客户端就会卡在加载进度。任务改由 serverDZ.cfg 的 template 决定。
        cmd = [str(SERVER_EXE), "-config=serverDZ.cfg",
               "-profiles=" + profiles, "-port=" + port]
        if mods:
            cmd.append("-mod=" + mods)
        if server_mods:
            cmd.append("-serverMod=" + server_mods)
        return cmd

    def sync_template_for_launch(self):
        """启动前确保 CFG 的 template 与界面选择的地图一致；不一致则询问后同步。

        返回 True=可以启动。
        """
        mission = self.mission_combo.currentText().strip()
        if not mission:
            QMessageBox.warning(self, "地图未选择", "请先在「CFG 设置 → 更换地图」里选择地图。")
            return False
        if self.cfg_doc is None:
            self.reload_cfg_doc(quiet=True)
        cur = str(self.cfg_doc.value("template") or "").strip() if self.cfg_doc else ""
        if cur == mission:
            return True
        dlg = HackerDialog(
            self, "地图与 CFG 不一致",
            "界面选择的地图：%s\n"
            "serverDZ.cfg 的 template：%s\n\n"
            "服务端只认 CFG 里的 template（1.30 传 -mission 会导致任务脚本无 main、玩家无法连接）。\n"
            "是否把 template 改成 %s 并启动？（原 CFG 会自动备份）" %
            (mission, cur or "(空)", mission),
            ["同步并启动", "取消"], default_index=0)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("MAP :: 已取消启动，template 保持 %s" % (cur or "(空)"))
            return False
        if self.cfg_doc and "template" in self.cfg_doc.entries:
            self.cfg_doc.set_value("template", mission)
            try:
                save_cfg_doc(self.cfg_doc, SERVER_CFG, self.cfg_enc, backup=True)
            except Exception as e:
                QMessageBox.critical(self, "CFG SYNC FAIL", str(e))
                return False
            self.log("MAP :: 已同步 template = %s（原 CFG 已备份）" % mission)
        w = self.cfg_widgets.get("template")
        if isinstance(w, QLineEdit):
            w.setText(mission)
        self.cfg["mission"] = mission
        self.save_config(quiet=True)
        return True

    def build_client_cmd(self):
        mods = join_mods(self._live_mod_paths(self.mods_list, CLIENT_DIR, "客户端 DayZ"))
        name = self.player_edit.text().strip() or "Player"
        cmd = [str(CLIENT_EXE)]
        if self.client_mode:
            # 客户端模式：-connect=IP:PORT 直连进服（LAN 表选中/双击后已填好 IP:端口）
            ip = self.ip_edit.text().strip() or "127.0.0.1"
            port = self.port_edit.text().strip() or "2302"
        else:
            # 服务端模式：直连本机服务端
            ip = "127.0.0.1"
            port = self.port_edit.text().strip() or "2302"
        cmd += ["-connect=%s:%s" % (ip, port), "-name=" + name]
        if mods:
            cmd.append("-mod=" + mods)
        return cmd

    def check_files(self, exe, cfg=None):
        """启动前校验；缺文件时用深色提示说明缺什么、怎么恢复。"""
        missing = []
        if not exe.is_file():
            missing.append(exe)
        if cfg and not cfg.is_file():
            missing.append(cfg)
        if not missing:
            return True
        side = "客户端" if exe == CLIENT_EXE else "服务端"
        body = ("找不到%s程序，无法启动：\n\n" % side
                + "\n".join("  · %s" % p for p in missing)
                + "\n\n整合包根目录：%s\n" % ROOT
                + "\n请把 DayZ / DayZServer 目录放回根目录，\n"
                  "或点标题栏「⟳ 刷新环境」重新体检。")
        self._warn_dark("%s程序缺失" % side, body)
        self.log("ERROR :: %s程序缺失：%s" % (side, ", ".join(str(p) for p in missing)))
        return False

    def start_server(self):
        if self.client_mode:
            self._warn_dark("当前是客户端模式",
                            "「客户端模式」下本机不开服，只连局域网里那台服务器。\n\n"
                            "这台机器要开服的话，先取消左侧的「◻  客户端模式」，\n"
                            "再点「▶ 启动服务端」。")
            self.log("MODE :: 客户端模式下拒绝了启动服务端的请求。")
            return
        if not self.check_files(SERVER_EXE, SERVER_CFG):
            return
        if self.server_proc and self.server_proc.poll() is None:
            QMessageBox.information(self, "RUNNING", "服务端已在运行。")
            return
        self.ensure_profile_dir(interactive=True)
        self.sync_mod_keys(quiet=True)   # 启动前再兜一次：缺 key 会导致客户端被踢
        if not self.sync_template_for_launch():
            return
        cmd = self.build_server_cmd()
        self.save_config()
        self.log("START SERVER :: cwd=%s" % SERVER_EXE.parent)
        self.log("CMD :: " + " ".join('"%s"' % c if " " in c else c for c in cmd))
        try:
            self.server_launch_ts = time.time()
            self._ready_verdict = None
            self._ready_cache = (0.0, None)
            self._corrupt_notified = False
            self.server_proc = subprocess.Popen(cmd, cwd=str(SERVER_EXE.parent))
            self.log("SERVER UP :: PID=%d" % self.server_proc.pid)
            self.log("READY :: 世界加载完成前请勿启动客户端（预计 5-8 分钟，RPT 长时间不刷新属正常）。")
        except Exception as e:
            QMessageBox.critical(self, "START FAIL", str(e))
            self.log("ERROR :: 服务端启动失败：%s" % e)

    def stop_server(self):
        if self.client_mode:
            self._warn_dark("当前是客户端模式",
                            "客户端模式下本机没有服务端进程（服务器在局域网另一台机器上）。\n\n"
                            "要关服请到那台机器上操作。")
            return
        try:
            subprocess.run(["taskkill", "/IM", "DayZServer_x64.exe", "/F", "/T"],
                           capture_output=True, text=True,
                           creationflags=0x08000000)
            self.log("STOP :: 已结束 DayZServer_x64.exe 进程树。")
            self.server_proc = None
            self.server_launch_ts = 0.0
            self._ready_verdict = None
            self._ready_cache = (0.0, None)
        except Exception as e:
            self.log("ERROR :: 停止失败：%s" % e)

    def _missing_mod_keys(self):
        """已挂载模组里，服务端 keys 目录还缺哪些 .bikey（返回 "模组/key" 列表）。"""
        kdir = SERVER_DIR / "keys"
        have = {p.name.lower() for p in kdir.glob("*.bikey")} if kdir.is_dir() else set()
        out, seen = [], set()
        for rec in self.list_items(self.mods_list) + self.list_items(self.server_mods_list):
            nm = Path(str(rec)).name
            if nm.lower() in seen:
                continue
            seen.add(nm.lower())
            for cand in (CLIENT_DIR / nm, SERVER_DIR / nm, ROOT / "模组" / nm):
                if cand.is_dir():
                    for k in mod_key_files(cand):
                        if k.name.lower() not in have:
                            out.append("%s → %s" % (nm, k.name))
                    break
        return out

    def _client_mod_guard(self):
        """进服前的硬校验：两端模组不一致或缺 .bikey → 必定被踢，先拦下来讲清楚。"""
        issues = self._client_mod_consistency()
        if not issues:
            return True
        body = ("进服前检测到以下问题，进游戏后一定会在连接阶段被踢"
                "（0x00040074 数据验证错误）：\n\n"
                + "\n".join("  · " + i for i in issues)
                + "\n\n处理办法：\n"
                  "  · 模组只缺一端 → 用「+ 链接模组文件夹」重新链接该模组（会自动补到两端）\n"
                  "  · 缺 .bikey → 在模组列表右键「安装签名密钥」，或点「⟳ 刷新环境」自动补\n"
                  "  · 服务端已在运行的话，补完密钥必须重启服务端才生效\n\n"
                  "仍要启动客户端吗？")
        dlg = HackerDialog(self, "模组/签名不一致", body, ["仍然启动", "取消"], default_index=1)
        dlg.exec()
        if dlg.result_index != 0:
            self.log("CLIENT :: 已取消启动（模组或签名密钥不一致）。")
            return False
        self.log("CLIENT :: 用户选择仍然启动（可能被踢）。")
        return True

    def _client_mod_consistency(self):
        """进服前的一致性检查：两端 -mod 必须一致，模组自带的 .bikey 必须已进服务端 keys。

        这两种不一致都会让客户端在连接阶段被踢（0x00040074 数据验证错误），
        表现为“客户端使用了服务器设置里没有的模组”。
        """
        cli = [Path(p).name for p in self._live_mod_paths(self.mods_list, CLIENT_DIR, "客户端 DayZ")]
        srv = [Path(p).name for p in self._live_mod_paths(self.mods_list, SERVER_DIR, "服务端 DayZServer")]
        issues = []
        only_cli = [m for m in cli if m not in srv]
        only_srv = [m for m in srv if m not in cli]
        if only_cli:
            issues.append("客户端有、服务端没有：%s" % "、".join(only_cli))
        if only_srv:
            issues.append("服务端有、客户端没有：%s" % "、".join(only_srv))
        if cfg_verify_signatures() == 0:
            return issues                        # 关闭签名校验：不必管 keys
        self.sync_mod_keys(quiet=True)          # 先自动补一次，再检查还缺什么
        missing = self._missing_mod_keys()
        if missing:
            issues.append("服务端 keys 缺少 .bikey：%s" % "、".join(missing))
        return issues

    def _client_launch_check(self):
        """启动客户端前确认服务端是否已就绪；仅在明确判定失败时要求二次确认。"""
        running = self.server_proc is not None and self.server_proc.poll() is None
        if not running:
            self.log("CLIENT :: 未检测到由本程序启动的服务端，直接启动客户端。")
            return self._client_mod_guard()
        self._ready_cache = (0.0, None)          # 强制重新探测一次
        self._server_state(True)
        verdict = self._ready_verdict
        if verdict == "failed":
            dlg = HackerDialog(
                self, "服务端未就绪",
                "本次服务端 RPT 中出现「Mission script has no main function」，\n"
                "服务端不会接受玩家连接，此时启动客户端会一直卡在加载界面。\n\n"
                "建议先关闭服务端，核对 serverDZ.cfg 的 template 与当前地图、\n"
                "以及模组是否与地图配套，再重新启动服务端。\n\n"
                "仍要启动客户端吗？",
                ["仍然启动", "取消"], default_index=1)
            dlg.exec()
            if dlg.result_index != 0:
                self.log("CLIENT :: 已取消启动（服务端任务脚本异常）。")
                return False
            self.log("CLIENT :: 用户选择仍然启动（预计会卡在加载界面）。")
            return self._client_mod_guard()
        if verdict != "ready":
            self.log("CLIENT :: 服务端世界仍在加载，进服可能卡加载；建议等「服务端就绪 = 可以启动客户端」再进。")
        return self._client_mod_guard()

    def _client_mode_guard(self):
        """客户端模式的启动前校验：只查服务器地址 + 本机客户端模组，不碰 DayZServer。"""
        ip = self.ip_edit.text().strip()
        port = self.port_edit.text().strip() or "2302"
        if not ip or ip in ("127.0.0.1", "localhost"):
            dlg = HackerDialog(
                self, "还没选服务器",
                "现在是「客户端模式」，本机不开服，必须连局域网里那台服务器。\n\n"
                "在「服务器状态」面板里点「LAN 服务器」右侧的 ⟳ 刷新，\n"
                "双击列表里的服务器名即可直接进服（自动直连）。\n\n"
                "仍按 127.0.0.1 启动吗？（本机没开服，会一直卡在连接中）",
                ["仍然启动", "取消"], default_index=1)
            dlg.exec()
            if dlg.result_index != 0:
                self.log("CLIENT :: 已取消（客户端模式未选服务器）。")
                return False
            self.log("CLIENT :: 用户选择按 127.0.0.1 启动（预期连不上）。")
        missing = [Path(str(r)).name for r in self.list_items(self.mods_list)
                   if not (CLIENT_DIR / Path(str(r)).name).is_dir()]
        if missing:
            dlg = HackerDialog(
                self, "本机客户端缺模组",
                "下面这些模组在本机 DayZ 目录里找不到，进服会在连接阶段被踢：\n\n"
                + "\n".join("  · " + m for m in missing)
                + "\n\n处理：点「+ 链接模组文件夹」把它们链接进 DayZ 目录\n"
                  "（模组实体在整合包的「模组」文件夹里，链接即可，不用复制）。\n\n"
                  "仍要启动客户端吗？",
                ["仍然启动", "取消"], default_index=1)
            dlg.exec()
            if dlg.result_index != 0:
                self.log("CLIENT :: 已取消（本机缺 %d 个模组）。" % len(missing))
                return False
            self.log("CLIENT :: 用户选择带缺模组启动。")
        self.log("CLIENT :: 客户端模式 → 连接 %s:%s" % (ip or "127.0.0.1", port))
        return True

    def start_client(self):
        if not self.check_files(CLIENT_EXE):
            return
        if self.client_mode:
            if not self._client_mode_guard():
                return
        elif not self._client_launch_check():
            return
        cmd = self.build_client_cmd()
        self.save_config()
        self.log("START CLIENT :: cwd=%s" % CLIENT_EXE.parent)
        self.log("CMD :: " + " ".join('"%s"' % c if " " in c else c for c in cmd))
        try:
            self.client_proc = subprocess.Popen(cmd, cwd=str(CLIENT_EXE.parent))
            self.log("CLIENT UP :: PID=%d" % self.client_proc.pid)
        except Exception as e:
            QMessageBox.critical(self, "START FAIL", str(e))
            self.log("ERROR :: 客户端启动失败：%s" % e)

    # ---------- 系统托盘 / 关闭行为 ----------

    def _init_tray(self):
        """创建常驻托盘图标：左键恢复窗口，右键菜单可恢复 / 重置关闭询问 / 退出。"""
        if self._tray is not None:
            return self._tray
        try:
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return None
        except Exception:
            return None
        icon = self.windowIcon()
        if icon.isNull():
            p = app_icon_path()
            if p is not None:
                icon = QIcon(str(p))
        tray = QSystemTrayIcon(icon, self)
        tray.setObjectName("bmTrayIcon")
        tray.setToolTip(APP_TITLE)
        menu = QMenu(self)
        menu.setObjectName("trayMenu")
        act_show = QAction("显示主窗口", menu)
        act_show.triggered.connect(self._restore_from_tray)
        menu.addAction(act_show)
        act_reset = QAction("关闭时重新询问方式", menu)
        act_reset.triggered.connect(self._reset_close_action)
        menu.addAction(act_reset)
        menu.addSeparator()
        act_quit = QAction("退出", menu)
        act_quit.triggered.connect(self._quit_from_tray)
        menu.addAction(act_quit)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray
        self._tray_menu = menu      # 持有引用，防止被 GC
        return tray

    def _on_tray_activated(self, reason):
        try:
            if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                          QSystemTrayIcon.ActivationReason.DoubleClick):
                self._restore_from_tray()
        except Exception:
            pass

    def _restore_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _start_activate_watcher(self):
        """单实例：定时检查“再次启动”信号文件，收到就自己恢复窗口。

        用 QTimer 轮询而不是从第二个进程调 ShowWindow，原因是被 hide() 到托盘的
        Qt 窗口被外部强行显示时 Qt 不知道它已显示，不会重绘 → 白屏。
        """
        try:
            if ACTIVATE_FLAG.exists():
                ACTIVATE_FLAG.unlink()
        except Exception:
            pass
        try:
            t = QTimer(self)
            t.setInterval(250)
            t.timeout.connect(self._poll_activate_request)
            t.start()
            self._activate_timer = t
        except Exception:
            self._activate_timer = None

    def _poll_activate_request(self):
        try:
            if not ACTIVATE_FLAG.exists():
                return
            print("SINGLE :: watcher saw flag", flush=True)
            try:
                ACTIVATE_FLAG.unlink()
            except Exception:
                pass
            self._restore_from_tray()
            self.log("SINGLE :: 收到再次启动请求，已恢复窗口到前台")
            print("SINGLE :: restored from tray", flush=True)
        except Exception as e:
            print("SINGLE :: watcher error: %r" % (e,), flush=True)

    def _hide_to_tray(self):
        if self._tray is None:
            self._init_tray()
        self.hide()
        if self._tray is not None:
            self._tray.show()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                try:
                    self._tray.showMessage(
                        APP_TITLE,
                        "已退出到系统托盘。左键点图标恢复窗口，右键菜单点「退出」可完全关闭。",
                        QSystemTrayIcon.MessageIcon.Information, 4000)
                except Exception:
                    pass
        self.log("TRAY :: 已退出到系统托盘（右键托盘图标 → 退出 可完全关闭）")

    def _reset_close_action(self):
        self.cfg["close_action"] = ""
        self.save_config(quiet=True)
        self.log("TRAY :: 关闭行为已重置为「每次询问」")
        if self._tray is not None:
            try:
                self._tray.showMessage(APP_TITLE, "已重置：下次点 X 会重新询问关闭方式。",
                                       QSystemTrayIcon.MessageIcon.Information, 2500)
            except Exception:
                pass

    def _quit_from_tray(self):
        self._explicit_quit = True
        try:
            self.save_config(quiet=True)
        except Exception:
            pass
        if self._tray is not None:
            self._tray.hide()
        self.close()
        try:
            QApplication.instance().quit()
        except Exception:
            pass

    def closeEvent(self, event):
        print("closeEvent triggered", flush=True)
        self.save_config()
        if self._explicit_quit:
            if self._tray is not None:
                self._tray.hide()
            super().closeEvent(event)
            return

        pref = str(self.cfg.get("close_action", "") or "").strip().lower()
        if pref not in ("tray", "exit"):
            dlg = CloseActionDialog(self)
            dlg.exec()
            choice = dlg.choice
            if choice not in ("tray", "exit"):
                # 点了「取消」或对话框右上角 X：留在窗口内，不关
                event.ignore()
                return
            pref = choice
            if dlg.remember:
                self.cfg["close_action"] = pref
                self.save_config(quiet=True)
                self.log("TRAY :: 已记住关闭方式：%s（托盘右键「关闭时重新询问方式」可重置）"
                         % ("退出到系统托盘" if pref == "tray" else "直接关闭"))
            else:
                if self.cfg.get("close_action"):
                    self.cfg["close_action"] = ""
                    self.save_config(quiet=True)
                    self.log("TRAY :: 关闭行为重置为「每次询问」")

        if pref == "tray":
            event.ignore()
            self._hide_to_tray()
        else:
            self._explicit_quit = True
            if self._tray is not None:
                self._tray.hide()
            self.log("EXIT :: 直接关闭启动器")
            super().closeEvent(event)


CRASH_LOG = DATA_DIR / "launcher_crash.log"
STDERR_LOG = DATA_DIR / "launcher_stderr.log"
_stream_holder = []


class _Tee(object):
    """同时写多个流；任一目标失效都不影响其它目标。"""

    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            try:
                st.write(s)
            except Exception:
                pass
        return len(s)

    def flush(self):
        for st in self.streams:
            try:
                st.flush()
            except Exception:
                pass

    def fileno(self):
        for st in self.streams:
            try:
                return st.fileno()
            except Exception:
                continue
        raise OSError("no fileno")


def detach_console():
    """--console 打包后双击会带一个黑框。

    不能用 ShowWindow 隐藏：控制台被隐藏后 conhost 会判定窗口已关闭，
    向附加的进程投递 CTRL_CLOSE_EVENT，Qt 收到后把主窗口 close 掉（实测 10-70 秒内必退）。
    正确做法是 FreeConsole 彻底脱离控制台，控制台窗口随之销毁，进程独立存活。
    脱离前 ensure_streams 已把 stdout/stderr 复制到文件，脱离后仍能落日志。
    """
    if not getattr(sys, "frozen", False):
        return
    try:
        ctypes.windll.kernel32.FreeConsole()
    except Exception:
        pass


def ensure_streams():
    """把 stdout / stderr 同时落到 data/launcher_stderr.log。

    控制台被隐藏后看不到任何输出；--windowed 打包时这两个流干脆是 None，
    print 与 Qt 警告都会被静默丢弃。两条路都只剩这份文件日志可查，
    再配合 faulthandler 捕获原生崩溃（段错误 / abort）。
    """
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        f = open(STDERR_LOG, "a", encoding="utf-8", errors="replace")
        _stream_holder.append(f)
        if sys.stdout is None:
            sys.stdout = f
        else:
            sys.stdout = _Tee(sys.__stdout__, f)
        if sys.stderr is None:
            sys.stderr = f
        else:
            sys.stderr = _Tee(sys.__stderr__, f)
        f.write("\n===== %s 启动 =====\n" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        f.flush()
        try:
            import faulthandler
            faulthandler.enable(file=f, all_threads=True)
        except Exception:
            pass
    except Exception:
        pass


def dump_crash(exc_info=None):
    """把未捕获异常落到 data/launcher_crash.log。

    --windowed 打包后没有控制台，stderr 为 None，崩溃时什么都看不到；
    落一份文件日志是唯一能在买家机器上定位问题的手段。
    """
    import traceback
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if exc_info is None:
            text = traceback.format_exc()
        else:
            text = "".join(traceback.format_exception(*exc_info))
        with open(CRASH_LOG, "a", encoding="utf-8") as f:
            f.write("\n===== %s =====\n%s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), text))
    except Exception:
        pass


SINGLE_INSTANCE_MUTEX = "Local\\BM_DayZ_Launcher_SingleInstance"
ACTIVATE_FLAG = DATA_DIR / "launcher_activate.flag"


def activate_existing_instance():
    """单实例：已有 BM整合包启动器 在运行时，通知它自己把窗口显示到前台，并返回 True。

    用命名互斥量判断是否有实例在跑（进程退出/崩溃时系统自动释放）。
    注意：不能从外部 ShowWindow 强行显示 Qt 窗口——如果原窗口是 hide() 缩在托盘里的，
    Qt 内部仍是隐藏状态，不会重绘，会变成一片空白。所以这里只写一个信号文件，
    由运行中的实例自己的 QTimer 收到后调用 Qt 的 showNormal()/raise_()/activateWindow()。
    """
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        k32.CreateMutexW.restype = ctypes.c_void_p
        h = k32.CreateMutexW(None, False, SINGLE_INSTANCE_MUTEX)
        err = k32.GetLastError()
        if not h or err != 183:          # 183 = ERROR_ALREADY_EXISTS → 没有别的实例
            return False
    except Exception:
        return False
    # 通知运行中的实例：自己恢复窗口（Qt 原生方式，不会白屏）
    notified = False
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ACTIVATE_FLAG.write_text("%d\n" % os.getpid(), encoding="utf-8")
        notified = True
        print("SINGLE :: wrote flag %s" % ACTIVATE_FLAG, flush=True)
    except Exception as e:
        print("SINGLE :: write flag failed: %r" % (e,), flush=True)
    if not notified:
        # 兜底：信号文件写不进去时才退回 Win32 显示（旧实例可能是没有该机制的版本）
        try:
            u32 = ctypes.windll.user32
            u32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
            u32.FindWindowW.restype = ctypes.c_void_p
            hwnd = 0
            for _ in range(20):
                hwnd = u32.FindWindowW(None, APP_TITLE)
                if hwnd:
                    break
                time.sleep(0.1)
            if hwnd:
                u32.ShowWindow(hwnd, 9)
                u32.SetForegroundWindow(hwnd)
                u32.BringWindowToTop(hwnd)
        except Exception:
            pass
    return True


def main():
    ensure_streams()
    detach_console()

    if activate_existing_instance():
        print("SINGLE :: 已有实例在运行，已唤起到前台，本实例退出", flush=True)
        return

    def _hook(t, v, tb):
        dump_crash((t, v, tb))
        try:
            sys.__excepthook__(t, v, tb)
        except Exception:
            pass
    sys.excepthook = _hook

    app = QApplication(sys.argv)
    app.setFont(QFont("Consolas", 10))
    app.setStyleSheet(STYLE)
    try:
        w = Launcher()
        w.show()
        print("UI shown", flush=True)
    except BaseException:
        dump_crash()
        raise
    rc = app.exec()
    print("event loop exit rc=%s" % rc, flush=True)
    sys.exit(rc)


if __name__ == "__main__":
    main()
