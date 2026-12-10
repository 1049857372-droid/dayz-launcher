# DAYZ // CONTROL TERMINAL

DayZ 私服整合包启动器（PySide6 单文件 GUI）。管理客户端/服务端模组挂载、VPP 管理员、serverDZ.cfg、玩家存档、日志、丧尸 AI 难度，并支持局域网客户端模式。

> 本仓库**只放启动器源码**。游戏本体、模组、地图、经济配置都不在这里（体积大且含整合包商业内容），只随整合包分发。

## 下载

| 项 | 地址 |
|---|---|
| 最新版 Release | https://github.com/1049857372-droid/dayz-launcher/releases/latest |
| 本版 exe 直链 | [DayZ-Launcher-v1.30.1.exe](https://github.com/1049857372-droid/dayz-launcher/releases/download/v1.30.1/DayZ-Launcher-v1.30.1.exe)（38 MB） |
| 版本清单 | [`version.json`](version.json) |
| 镜像（国内加速） | 在直链前加 `https://ghproxy.net/` 或 `https://gh-proxy.com/` |

```
SHA256: a74391e11fbb9f56e394731e2c3c4e18fb624c5d7e70f49d7a89b3a9a227db0f
大小  : 38192051 字节
```

下载后核对：`certutil -hashfile DayZ-Launcher-v1.30.1.exe SHA256`。哈希不一致说明包不完整，不要运行。

> 附件名是 ASCII 的 `DayZ-Launcher-v1.30.1.exe`（GitHub 对中文附件名会回落成 `default.exe`）。下载后**重命名为 `启动器.exe`** 再放进整合包根目录。

## 功能

- **模组管理**：`+ 链接模组文件夹` 用目录联接（junction）把 `@Mod` 同时挂到 `DayZ\` 与 `DayZServer\`，两端共用一份实体；删除只拆链接，实体不丢
- **客户端模式**：本机只当客户端时勾选，不启动服务端、不读写 RPT、链接模组只建本机 `DayZ` 这一端，选择会被记住
- **局域网发现**：`服务器状态` 标题栏 ⟳，用 Steam `A2S_INFO` 扫本网段，选中即回填 IP/端口
- **VPP 管理**：读写 `VPPAdminTools/Permissions/credentials.txt` 与 `SuperAdmins.txt`
- **CFG 设置**：`serverDZ.cfg` 文档模式 + 可视化模式双视图，按字段渲控件，改动前自动备份
- **玩家信息 / 存档**：解析 `mpmissions` 与 storage，检测存档与模组不匹配并可备份重建
- **日志管理**：客户端缓存 / 服务端 RPT / 客户端日志三合一
- **丧尸难度**：Inedia AI 三档（硬核 / 中等 / 休闲），带参数指纹防止预设过期

## 目录约定

启动器按以下结构定位（`ROOT` = exe 所在目录）：

```
<整包根>/
├─ 启动器.exe
├─ data/                 ← 运行期数据（配置、日志），不进仓库
├─ DayZ/                 ← 客户端
└─ DayZServer/           ← 服务端
```

开发态直接 `python data\dayz_launcher.py`，用环境变量 `DAYZ_PACKAGE_ROOT` 指定整包根。

## 构建

```powershell
pip install PySide6 pyinstaller
python -m PyInstaller 启动器.spec --noconfirm
# 产物：dist\启动器.exe（单文件，约 38 MB）
```

## 发版

```powershell
$env:GITHUB_TOKEN = "ghp_xxx"      # 需要 repo 权限
.\发布.ps1 -Version 1.30.2 -Notes "客户端模式只链本机"
```

脚本会：打包 → 算 SHA256 → 写 `version.json` → commit + tag + push → 调 API 建 Release 并把 exe 作为附件上传。

## 更新日志

### 1.30.1
- 三个主按钮补齐 hover / pressed 态（QSS 层叠顺序修正，primary/danger 不再吞掉 hover）
- 新增「客户端模式」：局域网玩家机专用，服务端相关功能全部短路
- 「服务器状态」标题栏加 ⟳ 局域网扫描（A2S_INFO，自动换算查询端口→游戏端口）
- 客户端模式下链接模组只建客户端一端，服务端模组栏置灰并拦截
- 切回服务端模式后再次链接会自动补齐缺失的服务端链接
- 「客户端模式」「刷新环境」两个按钮移入标题栏
