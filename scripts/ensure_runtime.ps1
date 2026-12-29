$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Runtime = Join-Path $Root ".deploy\runtime"
New-Item -ItemType Directory -Force -Path $Runtime | Out-Null

function Write-Info([string]$Message) {
    Write-Host $Message
}

function Enable-Tls {
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    } catch {
        # Older hosts may not expose this setting. Download will report the real error.
    }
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
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312-32"),
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python313"),
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\Scripts"),
        (Join-Path $env:ProgramFiles "Python312"),
        (Join-Path $env:ProgramFiles "Python313")
    ) -join ";"
    $env:Path = "$extra;$machine;$user;$env:Path"
}

function Test-RealPython([string]$Exe) {
    if (-not $Exe) { return $false }
    if ($Exe -match "WindowsApps") { return $false }
    return $true
}

function Test-PythonOk([string]$Exe) {
    if (-not (Test-RealPython $Exe)) { return $false }
    try {
        & $Exe -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" | Out-Null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    }
}

function Find-Python {
    Refresh-Path
    if (Get-Command py -ErrorAction SilentlyContinue) {
        try {
            & py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" | Out-Null
            if ($LASTEXITCODE -eq 0) { return "py -3" }
        } catch {}
    }
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd -and (Test-PythonOk $cmd.Source)) { return $cmd.Source }
    }
    $candidates = @()
    $roots = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python"),
        $env:ProgramFiles,
        ${env:ProgramFiles(x86)}
    )
    foreach ($root in $roots) {
        if ($root -and (Test-Path $root)) {
            $candidates += Get-ChildItem -Path $root -Filter python.exe -Recurse -ErrorAction SilentlyContinue |
                Where-Object { $_.FullName -notmatch "WindowsApps" } |
                Select-Object -ExpandProperty FullName
        }
    }
    $ordered = @($candidates | Where-Object { $_ -notmatch "-32\\python\.exe$" }) + @($candidates | Where-Object { $_ -match "-32\\python\.exe$" })
    foreach ($cand in $ordered) {
        if (Test-PythonOk $cand) { return $cand }
    }
    return $null
}

function Test-NodeOk {
    Refresh-Path
    $node = Get-Command node -ErrorAction SilentlyContinue
    $npm = Get-Command npm -ErrorAction SilentlyContinue
    if (-not $node -or -not $npm) { return $false }
    try {
        $ver = (& node -v).Trim().TrimStart("v")
        $major = [int]($ver.Split(".")[0])
        & npm -v | Out-Null
        return ($LASTEXITCODE -eq 0 -and $major -ge 18)
    } catch {
        return $false
    }
}

function Get-Arch {
    if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64" -or $env:PROCESSOR_ARCHITECTUREW6432 -eq "ARM64") { return "arm64" }
    if ([Environment]::Is64BitOperatingSystem) { return "x64" }
    return "x86"
}

function Save-Download([string[]]$Urls, [string]$Destination) {
    Enable-Tls
    foreach ($url in $Urls) {
        try {
            Write-Info "Downloading $url"
            if (Test-Path $Destination) { Remove-Item -Force $Destination }
            Invoke-WebRequest -Uri $url -OutFile $Destination -UseBasicParsing
            if ((Test-Path $Destination) -and ((Get-Item $Destination).Length -gt 1024)) {
                return
            }
        } catch {
            Write-Info "Download failed: $url"
            Write-Info $_.Exception.Message
        }
    }
    throw "All download sources failed."
}

function Install-WithWinget([string]$Id) {
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) { return $false }
    Write-Info "Trying winget install $Id"
    try {
        & winget install -e --id $Id --accept-package-agreements --accept-source-agreements --disable-interactivity
        Refresh-Path
        return $true
    } catch {
        Write-Info "winget install failed: $Id"
        return $false
    }
}

function Install-Python {
    $arch = Get-Arch
    if (Install-WithWinget "Python.Python.3.12") {
        Refresh-Path
        if (Find-Python) { return }
    }
    $file = if ($arch -eq "arm64") { "python-3.12.8-arm64.exe" } elseif ($arch -eq "x86") { "python-3.12.8.exe" } else { "python-3.12.8-amd64.exe" }
    $installer = Join-Path $Runtime $file
    Save-Download @(
        "https://registry.npmmirror.com/-/binary/python/3.12.8/$file",
        "https://mirrors.huaweicloud.com/python/3.12.8/$file",
        "https://www.python.org/ftp/python/3.12.8/$file"
    ) $installer
    Write-Info "Installing Python 3.12 silently"
    $installArgs = "/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_pip=1 Include_test=0"
    $proc = Start-Process -FilePath $installer -ArgumentList $installArgs -Wait -PassThru
    if ($proc.ExitCode -ne 0) {
        throw "Python installer exited with code $($proc.ExitCode)"
    }
    Refresh-Path
}

function Install-Node {
    $arch = Get-Arch
    $version = "20.19.0"
    $triple = if ($arch -eq "arm64") { "win-arm64" } elseif ($arch -eq "x86") { "win-x86" } else { "win-x64" }
    $zipName = "node-v$version-$triple.zip"
    $zip = Join-Path $Runtime $zipName
    try {
        Save-Download @(
            "https://npmmirror.com/mirrors/node/v$version/$zipName",
            "https://nodejs.org/dist/v$version/$zipName"
        ) $zip
        $extract = Join-Path $Runtime "node-extract"
        if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
        Expand-Archive -Path $zip -DestinationPath $extract -Force
        $folder = Get-ChildItem $extract | Select-Object -First 1
        if (-not $folder) { throw "Node.js archive is empty." }
        $target = Join-Path $Runtime "node"
        if (Test-Path $target) { Remove-Item -Recurse -Force $target }
        Move-Item $folder.FullName $target
        Remove-Item -Recurse -Force $extract
        Remove-Item -Force $zip
        Refresh-Path
        if (Test-NodeOk) { return }
    } catch {
        Write-Info "Portable Node.js install failed."
        Write-Info $_.Exception.Message
    }
    if (Install-WithWinget "OpenJS.NodeJS.LTS") {
        Refresh-Path
    }
}

Enable-Tls
Refresh-Path
if (-not (Find-Python)) {
    Write-Info "Python 3.10+ was not found. Installing it now."
    Install-Python
}
if (-not (Find-Python)) {
    throw "Python 3.10+ is still missing after automatic setup."
}

if (-not (Test-NodeOk)) {
    Write-Info "Node.js 18+ was not found. Installing it now."
    Install-Node
}
if (-not (Test-NodeOk)) {
    throw "Node.js 18+ is still missing after automatic setup."
}

Write-Info "Runtime is ready."
