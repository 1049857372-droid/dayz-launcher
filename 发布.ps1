<#
    一键发版：打包 -> 算 SHA256 -> 写 version.json -> 提交推送 -> 建 Release 上传 exe
    用法：
        $env:GITHUB_TOKEN = "ghp_xxx"          # 只需一次（当前会话）
        .\发布.ps1 -Version 1.30.2 -Notes "客户端模式只链本机"
    可选：
        -User <用户名> -Repo <仓库名>           # 默认读 version.json 里的 owner/repo
        -NoBuild                                 # 跳过打包，直接用现有 dist\启动器.exe
        -Proxy http://127.0.0.1:7897             # 走代理（国内直连 GitHub 常常超时）
#>
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [string]$Notes = "",
    [string]$User = "",
    [string]$Repo = "",
    [switch]$NoBuild,
    [string]$Proxy = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

# ---------- 0. 账号 ----------
$vj = Get-Content "$root\version.json" -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $User) { $User = $vj.owner }
if (-not $Repo) { $Repo = $vj.repo }
if (-not $User -or -not $Repo) { throw "version.json 里没有 owner / repo，请用 -User 和 -Repo 指定" }
$slug = "$User/$Repo"
Write-Host "仓库: $slug   版本: $Version" -ForegroundColor Cyan

$repoUrl = "https://github.com/$slug.git"
if (-not (git remote 2>$null)) {
    git init -b main | Out-Null
}
$hasOrigin = (git remote) -contains "origin"
if (-not $hasOrigin) { git remote add origin $repoUrl }

# ---------- 1. 打包 ----------
$exe = Join-Path $root "dist\启动器.exe"
if (-not $NoBuild) {
    Write-Host "`n[1/5] PyInstaller 打包..." -ForegroundColor Yellow
    python -m PyInstaller 启动器.spec --noconfirm | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败，看 build 目录日志" }
} else {
    Write-Host "`n[1/5] 跳过打包（-NoBuild）" -ForegroundColor DarkGray
}
if (-not (Test-Path $exe)) { throw "找不到 $exe" }

# ---------- 2. 算哈希 ----------
Write-Host "[2/5] 计算 SHA256..." -ForegroundColor Yellow
$sha = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
$size = (Get-Item $exe).Length
Write-Host ("      {0}  {1:N0} 字节" -f $sha, $size)

# ---------- 3. 写 version.json ----------
Write-Host "[3/5] 写 version.json..." -ForegroundColor Yellow
$assetUrl = "https://github.com/$slug/releases/download/v$Version/启动器.exe"
$obj = [ordered]@{
    owner   = $User
    repo    = $Repo
    version = $Version
    url     = $assetUrl
    sha256  = $sha
    size    = $size
    notes   = $Notes
}
$json = $obj | ConvertTo-Json -Depth 4
[IO.File]::WriteAllText("$root\version.json", $json + "`n", (New-Object Text.UTF8Encoding $false))

# ---------- 4. 提交 + 打标签 + 推送 ----------
Write-Host "[4/5] 提交并推送..." -ForegroundColor Yellow
git add -A
git -c user.name="BM" -c user.email="bm@localhost" commit -m "v$Version: $Notes" | Out-Null
git tag -f "v$Version" | Out-Null
git push -u origin main
if ($LASTEXITCODE -ne 0) { throw "push 失败：检查凭据（git 会用 GITHUB_TOKEN 或已保存的 GCM 凭据）" }
git push -f origin "v$Version"

# ---------- 5. 建 Release 并上传 exe ----------
$token = $env:GITHUB_TOKEN
if (-not $token) {
    Write-Host "[5/5] 没有 GITHUB_TOKEN，跳过 Release 上传（源码已推送）" -ForegroundColor Yellow
    Write-Host "      手动上传：https://github.com/$slug/releases/new?tag=v$Version" -ForegroundColor DarkGray
    return
}

Write-Host "[5/5] 建 Release 并上传 exe..." -ForegroundColor Yellow
$headers = @{
    Authorization          = "Bearer $token"
    Accept                 = "application/vnd.github+json"
    "X-GitHub-Api-Version" = "2022-11-28"
    "User-Agent"           = "bm-launcher-release"
}
$body = @{
    tag_name = "v$Version"
    name     = "v$Version"
    body     = ("$Notes`n`nSHA256: $sha`n`n下载后建议校验：`n```````ncertutil -hashfile 启动器.exe SHA256`n```````n")
    draft    = $false
} | ConvertTo-Json -Depth 3

$relArgs = @{ Uri = "https://api.github.com/repos/$slug/releases"; Method = "POST"; Headers = $headers; Body = $body; ContentType = "application/json; charset=utf-8" }
if ($Proxy) { $relArgs["Proxy"] = $Proxy }
try {
    $rel = Invoke-RestMethod @relArgs
} catch {
    # 同版本 Release 已存在 -> 取回来复用
    $getArgs = @{ Uri = "https://api.github.com/repos/$slug/releases/tags/v$Version"; Headers = $headers }
    if ($Proxy) { $getArgs["Proxy"] = $Proxy }
    $rel = Invoke-RestMethod @getArgs
    Write-Host "      Release v$Version 已存在，复用 (id=$($rel.id))" -ForegroundColor DarkGray
}

$upArgs = @{
    Uri         = ($rel.upload_url -replace "\{\?name,label\}", "?name=启动器.exe")
    Method      = "POST"
    Headers     = @{ Authorization = "Bearer $token"; "User-Agent" = "bm-launcher-release" }
    ContentType = "application/vnd.microsoft.portable-executable"
    InFile      = $exe
}
if ($Proxy) { $upArgs["Proxy"] = $Proxy }
$null = Invoke-RestMethod @upArgs

Write-Host "`n完成：" -ForegroundColor Green
Write-Host "  源码  https://github.com/$slug"
Write-Host "  发布  https://github.com/$slug/releases/tag/v$Version"
Write-Host "  下载  $assetUrl"
Write-Host "  SHA256 $sha"
