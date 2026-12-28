$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Runtime = Join-Path $Root ".deploy\runtime"
New-Item -ItemType Directory -Force -Path $Runtime | Out-Null

function Write-Info([string]$Message) {
    Write-Host $Message
}

function Refresh-Path {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $extra = @(
        (Join-Path $Runtime "node"),
        (Join-Path $env:ProgramFiles "nodejs"),
        (Join-Path ${env:ProgramFiles(x86)} "nodejs"),
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312"),
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\Scripts"),
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python313"),
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\Scripts"),
        (Join-Path $env:ProgramFiles "Python312"),
        (Join-Path $env:ProgramFiles "Python313")
    ) -join ";"
    $env:Path = "$extra;$machine;$user"
}

function Test-PythonOk([string]$Exe) {
    try {
        & $Exe -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" | Out-Null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    }
}

function Find-Python {
    Refresh-Path
    foreach ($name in @("py", "python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        if ($name -eq "py") {
            if (Test-PythonOk "py") { return "py -3" }
            continue
        }
        if (Test-PythonOk $cmd.Source) { return $cmd.Source }
    }
    $candidates = @()
    $roots = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python"),
        $env:ProgramFiles,
        ${env:ProgramFiles(x86)}
    )
    foreach ($root in $roots) {
        if ($root -and (Test-Path $root)) {
            $candidates += Get-ChildItem -Path $root -Filter python.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
        }
    }
    foreach ($cand in $candidates) {
        if (Test-PythonOk $cand) { return $cand }
    }
    return $null
}

function Test-NodeOk {
    Refresh-Path
    $node = Get-Command node -ErrorAction SilentlyContinue
    $npm = Get-Command npm -ErrorAction SilentlyContinue
    if (-not $node -or -not $npm) { return $false }
    $ver = (& node -v).Trim().TrimStart("v")
    $major = [int]($ver.Split(".")[0])
    return $major -ge 18
}

function Get-Arch {
    if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64" -or $env:PROCESSOR_ARCHITECTUREW6432 -eq "ARM64") { return "arm64" }
    if ([Environment]::Is64BitOperatingSystem) { return "x64" }
    return "x86"
}

function Install-WithWinget([string]$Id) {
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) { return $false }
    Write-Info "正在通过 winget 安装 $Id ..."
    & winget install -e --id $Id --accept-package-agreements --accept-source-agreements --disable-interactivity
    return $LASTEXITCODE -eq 0
}

function Install-Python {
    $arch = Get-Arch
    $wingetId = if ($arch -eq "arm64") { "Python.Python.3.12" } else { "Python.Python.3.12" }
    if (Install-WithWinget $wingetId) {
        Refresh-Path
        if (Find-Python) { return }
    }
    $file = if ($arch -eq "arm64") { "python-3.12.8-arm64.exe" } elseif ($arch -eq "x86") { "python-3.12.8.exe" } else { "python-3.12.8-amd64.exe" }
    $url = "https://www.python.org/ftp/python/3.12.8/$file"
    $installer = Join-Path $Runtime $file
    Write-Info "正在下载 Python 安装包..."
    Invoke-WebRequest -Uri $url -OutFile $installer
    Write-Info "正在静默安装 Python 3.12..."
    $args = "/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_pip=1 Include_test=0"
    $proc = Start-Process -FilePath $installer -ArgumentList $args -Wait -PassThru
    if ($proc.ExitCode -ne 0) {
        throw "Python 安装失败，退出码 $($proc.ExitCode)"
    }
    Refresh-Path
}

function Install-Node {
    $arch = Get-Arch
    if (Install-WithWinget "OpenJS.NodeJS.LTS") {
        Refresh-Path
        if (Test-NodeOk) { return }
    }
    $version = "20.19.0"
    $triple = if ($arch -eq "arm64") { "win-arm64" } elseif ($arch -eq "x86") { "win-x86" } else { "win-x64" }
    $zipName = "node-v$version-$triple.zip"
    $url = "https://nodejs.org/dist/v$version/$zipName"
    $zip = Join-Path $Runtime $zipName
    Write-Info "正在下载便携版 Node.js $version ..."
    Invoke-WebRequest -Uri $url -OutFile $zip
    $extract = Join-Path $Runtime "node-extract"
    if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
    Expand-Archive -Path $zip -DestinationPath $extract -Force
    $folder = Get-ChildItem $extract | Select-Object -First 1
    $target = Join-Path $Runtime "node"
    if (Test-Path $target) { Remove-Item -Recurse -Force $target }
    Move-Item $folder.FullName $target
    Remove-Item -Recurse -Force $extract
    Remove-Item -Force $zip
    Refresh-Path
}

Refresh-Path
if (-not (Find-Python)) {
    Write-Info "未检测到 Python 3.10+，开始自动安装..."
    Install-Python
}
if (-not (Find-Python)) {
    throw "自动安装 Python 失败。请安装 Python 3.10+，并勾选 Add python.exe to PATH。"
}

if (-not (Test-NodeOk)) {
    Write-Info "未检测到 Node.js 18+，开始自动安装..."
    Install-Node
}
if (-not (Test-NodeOk)) {
    throw "自动安装 Node.js 失败。请安装 Node.js 18+ 后重试。"
}

Write-Info "运行环境已就绪。"
