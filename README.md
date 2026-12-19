# DAYZ // CONTROL TERMINAL

DayZ 私服整合包启动器（PySide6 单文件 GUI）。管理客户端/服务端模组挂载、VPP 管理员、serverDZ.cfg、玩家存档、日志、丧尸 AI 难度，并支持局域网客户端模式。

> 本仓库**只放启动器源码**。游戏本体、模组、地图、经济配置都不在这里（体积大且含整合包商业内容），只随整合包分发。

## 下载

| 项 | 地址 |
|---|---|
| 最新版 Release | https://github.com/1049857372-droid/dayz-launcher/releases/latest |
| 本版 exe 直链 | [DayZ-Launcher-v1.30.12.exe](https://github.com/1049857372-droid/dayz-launcher/releases/download/v1.30.12/DayZ-Launcher-v1.30.12.exe)（27.5 MB） |
| 版本清单 | [`version.json`](version.json) |
| 镜像（国内加速） | 在直链前加 `https://ghproxy.net/` 或 `https://gh-proxy.com/` |

```
SHA256: d91df761e34d9e35caf18ff07b487d1d8a04c4bd985d5a122574a28a2a15008c
大小  : 28855831 字节
```

下载后核对：`certutil -hashfile DayZ-Launcher-v1.30.12.exe SHA256`。哈希不一致说明包不完整，不要运行。

> **从 1.30.2 起可以在启动器里直接更新**：标题栏「↓ 检查更新」→ 发现新版变青色 → 点一下下载 → 自动校验 SHA256 → 自动替换重启。旧版会备份成 `<当前exe>.old`。
>
> 附件名是 ASCII 的 `DayZ-Launcher-vX.Y.Z.exe`（GitHub 对中文附件名会回落成 `default.exe`）。手动下载的**重命名为 `启动器.exe`** 再放进整合包根目录。

## 功能

- **自动更新**：标题栏按钮 + 启动 4 秒静默检查，多源轮询（jsDelivr → raw → 两个加速镜像），下载后校验 SHA256 再自替换重启
- **模组管理**：`+ 链接模组文件夹` 用目录联接（junction）把 `@Mod` 同时挂到 `DayZ\` 与 `DayZServer\`，两端共用一份实体；删除只拆链接，实体不丢
- **客户端模式**：本机只当客户端时勾选，不启动服务端、不读写 RPT、链接模组只建本机 `DayZ` 这一端，选择会被记住；纯客户端机（无 DayZServer）首次打开自动进客户端模式，不创建任何服务端目录
- **局域网互联**：服务端启动器监听 UDP 2305 应答就绪查询；客户端在「LAN 服务器」表点 ⟳ 自动发现（广播 + 网段扫），**双击服务器名直接直连进服**（`-connect=IP:PORT`），无需手动填 IP、无需游戏内选 LAN
- **VPP 管理**：读写 `VPPAdminTools/Permissions/credentials.txt` 与 `SuperAdmins.txt`
- **CFG 设置**：`serverDZ.cfg` 文档模式 + 可视化模式双视图，按字段渲控件，改动前自动备份
- **玩家信息 / 存档**：解析 `mpmissions` 与 storage，检测存档与模组不匹配并可备份重建
- **日志管理**：客户端缓存 / 服务端 RPT / 客户端日志三合一
- **丧尸难度**：Inedia AI 三档（硬核 / 中等 / 休闲），带参数指纹防止预设过期
- **钓鱼难度**：三档（硬核 / 中等 / 休闲）一键设置 FC 渔获权重、FunFishing 钓鱼小游戏（命中次数 / 扫描时间 / 绿区宽度）与 Terje 钓鱼技能参数，附参数对照表
- **Terje 设置**：三档（硬核 / 标准 / 休闲）批量套用 TerjeSkills 技能与生存参数（58 项），显示当前档位与改动对比
- **单实例**：同时只运行一个启动器，重复双击不再多开，自动把已有窗口（含托盘 / 最小化）唤回前台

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
# 产物：dist\BM整合包启动器.exe（单文件，约 24.4 MB）
```

## 发版

```powershell
$env:GITHUB_TOKEN = "ghp_xxx"      # 需要 repo 权限
.\发布.ps1 -Version 1.30.2 -Notes "客户端模式只链本机"
```

脚本会：打包 → 算 SHA256 → 写 `version.json` → commit + tag + push → 调 API 建 Release 并把 exe 作为附件上传。

## 更新日志

### 1.30.12
- **新增「钓鱼难度」页**：硬核 / 中等 / 休闲三档（休闲在最右），一键设置 `FC_Fish_Equip_config.json` 渔获权重、`NY_FunFishing.json` 小游戏（PerfectStrikes / SweepDurationMs / GreenZoneWidthPercent）与 Terje 钓鱼技能参数，附参数对照表
- **新增「Terje 设置」页**：硬核 / 标准 / 休闲三档，批量套用 TerjeSkills 技能与生存参数（58 项），带当前档位识别、改动预览与确认框
- **修复打开钓鱼难度页闪退**：对照表里的说明文本传给 `_num()` 时 `%g` 抛 TypeError，PySide6 槽内未捕获异常会直接结束进程
- **单实例 + 托盘唤回**：重复双击 exe 不再多开；已有实例在托盘 / 最小化时由它自己恢复窗口到前台，同时修复外部 `ShowWindow` 导致的白屏
- 各页三档卡片统一为「硬核 在左、休闲 在右」

### 1.30.10
- **服务器状态面板按模式重构**：客户端模式只显示 环境 / 挂载模组数量 / IP / 端口 / LAN 服务器表；服务端模式显示 挂载模组(客·服) / 当前地图 / 环境 / 模组配置 / 运行状态 / 服务端就绪
- **LAN 表双击直连进服**：客户端「LAN 服务器」表点 ⟳ 自动发现（UDP 广播 + /24 网段兜底，无需手填 IP，过滤本机与其它客户端机）；双击服务器名直接 `-connect=IP:PORT` 进服，选中后点「启动客户端」同样直连，不再需要进游戏选 LAN
- **直连参数修正**：统一 `-connect=IP:PORT` 组合格式，修正此前端口漂移（2301/2302 错配）导致的「无法连接」
- **自动客户端模式**：启动时未检测到服务端程序（DayZServer）→ 自动切客户端模式，且不创建任何服务端目录（profiles 等）；客户端模式 `ensure_profile_dir` 一律不建目录
- **「客户端就绪」改名「服务端就绪」**：值仍为「可以启动客户端」，语义更准确
- **挂载模组显示修复**：服务端挂载数改为「通用模组在服务端 + 仅服务端模组」，修复通用模组两端都挂时服务端仍显示 0 的问题（现显示「客 13 · 服 13」）
- **新增「经济参数」页**（1.30.4 起）：`<地图>/db/globals.xml` 中央经济 30 参数可视化，跟随地图 / 可手动指定，逐行只改 value 属性、往返逐字节一致，保存自动备份

### 1.30.3
- **丧尸难度三档独立**：中等档不再与休闲档共用参数（此前两档逐字节相同导致切换「没反应」），硬核/中等/休闲各自独立参数，切换即时生效
- **疼痛系统开关**：丧尸难度页新增 Inedia 疼痛通道开关，可关闭以避免与 Terje 医疗模组重复治疗
- **界面换肤**：绿色终端风 → 琥珀色「博铭整合包启动器」暗色主题，三个功能树分类标题琥珀黄显示修正
- **data 运行时化**：data 目录首次启动自动生成，不再需要外挂文件夹；profiles 优先扫描 `A_Profiles`
- **体积优化**：exe 由 38 MB 精简到 24.4 MB（去 opengl32sw、精简 Qt 翻译与未用插件）

### 1.30.2
- 新增**检查更新**：标题栏 `↓ 检查更新` 按钮，启动 4 秒后另有一次静默检查
- 多源轮询版本清单：jsDelivr CDN → raw.githubusercontent → ghproxy → gh-proxy，全挂则静默跳过
- 发现新版按钮变青色 `↓ vX.Y.Z 可用`；点击 → 确认框（版本/体积/说明）→ 下载（按钮显示百分比）
- 下载完按 `version.json` 的 SHA256 校验，不一致自动换镜像重试，全失败清理 `.part` 并保留旧版
- 校验通过后写 `_self_update.bat`：等本进程退出 → 备份 `.old` → 覆盖 → 重启；替换失败自动回滚
- 版本号统一由 `APP_VERSION` 常量驱动，标题栏标签不再写死
- 自动识别 Windows 系统代理（Clash 等），无代理时直连

### 1.30.1
- 三个主按钮补齐 hover / pressed 态（QSS 层叠顺序修正，primary/danger 不再吞掉 hover）
- 新增「客户端模式」：局域网玩家机专用，服务端相关功能全部短路
- 「服务器状态」标题栏加 ⟳ 局域网扫描（A2S_INFO，自动换算查询端口→游戏端口）
- 客户端模式下链接模组只建客户端一端，服务端模组栏置灰并拦截
- 切回服务端模式后再次链接会自动补齐缺失的服务端链接
- 「客户端模式」「刷新环境」两个按钮移入标题栏
