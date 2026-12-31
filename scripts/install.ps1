# X_Cue Windows One-Line Installer & Launcher (100% Pure ASCII, BOM-free, PS 5.1 & PS 7 compatible)
$ProgressPreference = "SilentlyContinue"
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

function _X_CueMsg([string]$b) {
    return [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($b))
}

function Get-X_CueHealthBody([string]$u) {
    $resp = $null
    $sr = $null
    try {
        $req = [System.Net.WebRequest]::Create("$u/healthz")
        $req.Proxy = $null
        $req.Timeout = 2000
        $resp = $req.GetResponse()
        $code = [int]$resp.StatusCode
        if ($code -ne 200) { return "" }
        $sr = New-Object System.IO.StreamReader($resp.GetResponseStream(), [System.Text.Encoding]::UTF8)
        return $sr.ReadToEnd()
    } catch {
        return ""
    } finally {
        if ($sr) { try { $sr.Close() } catch {} }
        if ($resp) { try { $resp.Close() } catch {} }
    }
}

function Test-X_CueHealth([string]$u) {
    $body = Get-X_CueHealthBody $u
    return (($body -match '"app"') -and ($body -match '"X_Cue"'))
}

function Test-X_CueVersionCurrent([string]$u, [string]$ver) {
    $body = Get-X_CueHealthBody $u
    $pat = '"version"\s*:\s*"' + [regex]::Escape($ver) + '"'
    return ($body -match $pat)
}

function Test-PortInUse([int]$p) {
    $tcp = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $tcp.BeginConnect("127.0.0.1", $p, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne(800, $false)) {
            return $false
        }
        $tcp.EndConnect($iar)
        return $true
    } catch {
        return $false
    } finally {
        try { $tcp.Close() } catch {}
    }
}

function Get-X_CueLanIp {
    $sock = $null
    try {
        $sock = New-Object System.Net.Sockets.Socket([System.Net.Sockets.AddressFamily]::InterNetwork, [System.Net.Sockets.SocketType]::Dgram, [System.Net.Sockets.ProtocolType]::Udp)
        $sock.Connect("223.5.5.5", 80)
        $ip = $sock.LocalEndPoint.Address.IPAddressToString
        if ($ip -and ($ip -ne "127.0.0.1") -and ($ip -notmatch "^169\.254\.")) {
            return $ip
        }
    } catch {} finally {
        if ($sock) { try { $sock.Close() } catch {} }
    }
    try {
        foreach ($addr in [System.Net.Dns]::GetHostAddresses([System.Net.Dns]::GetHostName())) {
            if ($addr.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork) {
                $s = $addr.IPAddressToString
                if (($s -match "^(192\.168\.|10\.|172\.(1[6-9]|2[0-9]|3[0-1])\.)") -and ($s -ne "127.0.0.1")) {
                    return $s
                }
            }
        }
    } catch {}
    return ""
}

function Stop-ExistingX_Cue([int]$p) {
    $stopped = $false
    $pidFiles = @()
    if ($env:CINEBRIDGE_DATA) {
        $pidFiles += (Join-Path $env:CINEBRIDGE_DATA "serve.pid")
    }
    if ($env:USERPROFILE) {
        $pidFiles += (Join-Path $env:USERPROFILE ".cinebridge\serve.pid")
        $pidFiles += (Join-Path $env:USERPROFILE ".local\share\cinebridge\serve.pid")
    }
    foreach ($pf in $pidFiles) {
        if ($pf -and (Test-Path -LiteralPath $pf)) {
            try {
                $rawPid = (Get-Content -LiteralPath $pf -Raw -ErrorAction SilentlyContinue).Trim()
                $numPid = 0
                if ([int]::TryParse($rawPid, [ref]$numPid) -and ($numPid -gt 4) -and ($numPid -ne $PID)) {
                    $proc = Get-Process -Id $numPid -ErrorAction SilentlyContinue
                    if ($proc -and ($proc.ProcessName -match "^(cinebridge|python|uvicorn)")) {
                        Stop-Process -Id $numPid -Force -ErrorAction SilentlyContinue
                        $stopped = $true
                    }
                }
            } catch {}
            Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue
        }
    }
    try {
        $procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
            ($_.ProcessId -ne $PID) -and
            ($_.Name -match "^(cinebridge|python|uvicorn)") -and
            ($_.CommandLine -and (($_.CommandLine -match "\.venv-cue") -or ($_.CommandLine -match "cinebridge.*serve")))
        }
        foreach ($pr in $procs) {
            Stop-Process -Id $pr.ProcessId -Force -ErrorAction SilentlyContinue
            $stopped = $true
        }
    } catch {}
    if ($stopped) {
        Write-Host (_X_CueMsg "5q2j5Zyo5YGc5q2i5pen54mIIFhfQ3VlIOacjeWKoeS7peWujOaIkOW5s+a7keWNh+e6py4uLg==") -ForegroundColor Cyan
        for ($i = 0; $i -lt 12; $i++) {
            if (-not (Test-PortInUse $p)) { break }
            Start-Sleep -Milliseconds 400
        }
        Start-Sleep -Milliseconds 400
    }
}

$ForceUpdate = ($env:CUE_UPDATE -eq "1") -or ($args -contains "--update") -or ($args -contains "-u")
$RawPort = if ($env:CUE_PORT) { $env:CUE_PORT } elseif ($env:CINEBRIDGE_PORT) { $env:CINEBRIDGE_PORT } else { "8767" }
$PortNum = 8767
if ((-not [int]::TryParse($RawPort, [ref]$PortNum)) -or ($PortNum -lt 1) -or ($PortNum -gt 65535)) {
    throw "Invalid port: $RawPort"
}
$Port = "$PortNum"
$MirrorBase = if ($env:CUE_MIRROR_BASE) { $env:CUE_MIRROR_BASE.TrimEnd("/") } else { "https://raw.githubusercontent.com/zhangjunmiao123/X_Cue/main" }
$TargetVersion = "0.9.10"
$Url = "http://127.0.0.1:$Port"

if ((-not $ForceUpdate) -and (Test-X_CueHealth $Url) -and (-not (Test-X_CueVersionCurrent $Url $TargetVersion))) {
    $ForceUpdate = $true
}

if (-not $ForceUpdate) {
    if (Test-X_CueHealth $Url) {
        Write-Host (_X_CueMsg "WF9DdWUg5bey5Zyo6L+Q6KGM77yM5q2j5Zyo5omT5byA5rWP6KeI5Zmo77ya") $Url -ForegroundColor Green
        $LanIpExisting = Get-X_CueLanIp
        if ($LanIpExisting) {
            Write-Host (_X_CueMsg "5ZCM5LiAIFdpLUZpIOS4i+aJi+acuiAvIOWFtuS7luiuvuWkh+iuv+mXru+8iGlQaG9uZSDkvqfplK7or4blsY/loavlhpnmraTlnLDlnYDvvInvvJo=") "http://${LanIpExisting}:$Port" -ForegroundColor Cyan
        }
        Start-Process $Url
        return
    }
    if (Test-PortInUse $PortNum) {
        throw ((_X_CueMsg "56uv5Y+jIA==") + $Port + (_X_CueMsg "IOW3suiiq+acrOacuuWFtuS7lueoi+W6j+WNoOeUqO+8jOivt+WFiOWFs+mXreWNoOeUqOeoi+W6j++8jOaIluiuvue9riBDVUVfUE9SVD04NzY3IOWQjumHjeivleOAgg=="))
    }
} else {
    if ((Test-PortInUse $PortNum) -and (-not (Test-X_CueHealth $Url))) {
        throw ((_X_CueMsg "56uv5Y+jIA==") + $Port + (_X_CueMsg "IOW3suiiq+acrOacuuWFtuS7lueoi+W6j+WNoOeUqO+8jOivt+WFiOWFs+mXreWNoOeUqOeoi+W6j++8jOaIluiuvue9riBDVUVfUE9SVD04NzY3IOWQjumHjeivleOAgg=="))
    }
}

function Fetch-X_CueSource([string]$DestDir) {
    $TmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("cue-src-" + [System.Guid]::NewGuid().ToString("N"))
    $TmpExtract = Join-Path $TmpRoot "extracted"
    $PkgPath = Join-Path $TmpRoot "cue_pkg.tar.gz"
    New-Item -ItemType Directory -Force -Path $TmpExtract | Out-Null
    try {
        $Downloaded = $false
        foreach ($Src in @("$MirrorBase/cue-latest.tar.gz", "https://codeload.github.com/zhangjunmiao123/X_Cue/tar.gz/refs/heads/main")) {
            try {
                Invoke-WebRequest -Uri $Src -OutFile $PkgPath -UseBasicParsing -TimeoutSec 45
                if ((Test-Path -LiteralPath $PkgPath) -and ((Get-Item -LiteralPath $PkgPath).Length -gt 10000)) {
                    $Downloaded = $true
                    break
                }
            } catch {}
        }
        if (-not $Downloaded) {
            throw (_X_CueMsg "5LiL6L29IFhfQ3VlIOWuieijheWMheWksei0pe+8jOivt+ajgOafpee9kee7nOi/nuaOpeWQjumHjeivleOAgg==")
        }
        & tar.exe -xzf $PkgPath -C $TmpExtract --strip-components=1
        $tarCode = $LASTEXITCODE
        $ExtractedToml = Join-Path $TmpExtract "pyproject.toml"
        if (($tarCode -ne 0) -or (-not (Test-Path -LiteralPath $ExtractedToml))) {
            throw (_X_CueMsg "6Kej5Y6LIFhfQ3VlIOWuieijheWMheWksei0pe+8jOivt+ajgOafpeejgeebmOepuumXtOS4juebruW9leadg+mZkOOAgg==")
        }
        New-Item -ItemType Directory -Force -Path $DestDir | Out-Null
        $SyncItems = @("cinebridge", "scripts", "pyproject.toml", "requirements.lock", "compose.yaml", "docker-compose.fnos.yml", "Dockerfile", ".dockerignore", "README.md", "LICENSE", "SECURITY.md", "CONTRIBUTING.md")
        foreach ($Item in $SyncItems) {
            $SrcItem = Join-Path $TmpExtract $Item
            $DstItem = Join-Path $DestDir $Item
            if (Test-Path -LiteralPath $SrcItem) {
                if ((Get-Item -LiteralPath $SrcItem).PSIsContainer) {
                    $StageDir = Join-Path $DestDir ($Item + ".cue-new")
                    if (Test-Path -LiteralPath $StageDir) {
                        Remove-Item -LiteralPath $StageDir -Recurse -Force
                    }
                    Copy-Item -LiteralPath $SrcItem -Destination $StageDir -Recurse -Force
                    if (Test-Path -LiteralPath $DstItem) {
                        Remove-Item -LiteralPath $DstItem -Recurse -Force
                    }
                    Move-Item -LiteralPath $StageDir -Destination $DstItem -Force
                } else {
                    Copy-Item -LiteralPath $SrcItem -Destination $DstItem -Force
                }
            }
        }
    } finally {
        if (Test-Path -LiteralPath $TmpRoot) {
            Remove-Item -LiteralPath $TmpRoot -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

$VerPat = 'version = "' + [regex]::Escape($TargetVersion) + '"'
$LocalToml = Join-Path (Get-Location).Path "pyproject.toml"
if ((Test-Path -LiteralPath $LocalToml) -and (Select-String -LiteralPath $LocalToml -Pattern 'name = "x-cue"' -Quiet)) {
    $InstallDir = (Get-Location).Path
    if ((-not $ForceUpdate) -and (-not (Select-String -LiteralPath $LocalToml -Pattern $VerPat -Quiet))) {
        $ForceUpdate = $true
    }
    if ($ForceUpdate) {
        Write-Host (_X_CueMsg "5q2j5Zyo5pu05pawIFhfQ3VlIOWIsOacgOaWsOeJiOacrC4uLg==") -ForegroundColor Cyan
        Fetch-X_CueSource $InstallDir
    }
} else {
    $InstallDir = if ($env:CUE_INSTALL_DIR) { $env:CUE_INSTALL_DIR } else { Join-Path $HOME "X_Cue" }
    $DestToml = Join-Path $InstallDir "pyproject.toml"
    if ((-not $ForceUpdate) -and (Test-Path -LiteralPath $DestToml) -and (-not (Select-String -LiteralPath $DestToml -Pattern $VerPat -Quiet))) {
        $ForceUpdate = $true
    }
    if ($ForceUpdate -or (-not (Test-Path -LiteralPath $DestToml))) {
        Write-Host (_X_CueMsg "5q2j5Zyo5LiL6L29IFhfQ3VlIOacgOaWsOato+W8j+eJiC4uLg==") -ForegroundColor Cyan
        Fetch-X_CueSource $InstallDir
    }
}

if ($ForceUpdate) {
    Stop-ExistingX_Cue $PortNum
    if (Test-PortInUse $PortNum) {
        throw ((_X_CueMsg "56uv5Y+jIA==") + $Port + (_X_CueMsg "IOW3suiiq+acrOacuuWFtuS7lueoi+W6j+WNoOeUqO+8jOivt+WFiOWFs+mXreWNoOeUqOeoi+W6j++8jOaIluiuvue9riBDVUVfUE9SVD04NzY3IOWQjumHjeivleOAgg=="))
    }
}

Set-Location -LiteralPath $InstallDir
$VenvDir = Join-Path $InstallDir ".venv-cue"
$X_CueExe = Join-Path $VenvDir "Scripts\cinebridge.exe"
$LockFile = Join-Path $InstallDir "requirements.lock"
$PypiMirrors = @(
    "https://pypi.tuna.tsinghua.edu.cn/simple",
    "https://mirrors.aliyun.com/pypi/simple/",
    "https://pypi.org/simple"
)

function Find-Python311 {
    foreach ($cmd in @("python", "python3", "py")) {
        $bin = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($bin -and $bin.Source -and ($bin.Source -notmatch "WindowsApps")) {
            try {
                $ok = & $bin.Source -c "import sys; print(1 if sys.version_info >= (3, 11) else 0)" 2>$null
                if (($LASTEXITCODE -eq 0) -and ($ok -match "1")) { return $bin.Source }
            } catch {}
        }
    }
    return $null
}

if ($ForceUpdate -or (-not (Test-Path -LiteralPath $X_CueExe))) {
    $PyBin = Find-Python311
    if ($PyBin) {
        Write-Host (_X_CueMsg "WzEvMl0g5qOA5rWL5Yiw5pys5py6IFB5dGhvbu+8jOato+WcqOWHhuWkh+eLrOeri+i/kOihjOeOr+Wigy4uLg==") -ForegroundColor Cyan
        $VenvPy = Join-Path $VenvDir "Scripts\python.exe"
        if (-not (Test-Path -LiteralPath $VenvPy)) {
            & $PyBin -m venv $VenvDir
            if ($LASTEXITCODE -ne 0) { throw "Python venv creation failed" }
        }
        $PipBin = Join-Path $VenvDir "Scripts\pip.exe"
        Write-Host (_X_CueMsg "WzIvMl0g5q2j5Zyo6YCa6L+H5Zu95YaF6auY6YCf6ZWc5YOP5a6J6KOFIFhfQ3VlIOe7hOS7tu+8iOe6piAyMCDnp5LvvIkuLi4=") -ForegroundColor Cyan
        $Installed = $false
        if (Test-Path -LiteralPath $LockFile) {
            foreach ($Mirror in $PypiMirrors) {
                & $PipBin install --disable-pip-version-check --only-binary=:all: -i $Mirror "setuptools>=75" -r $LockFile
                if ($LASTEXITCODE -eq 0) {
                    & $PipBin install --disable-pip-version-check --no-build-isolation --no-deps -e $InstallDir
                    if ($LASTEXITCODE -eq 0) { $Installed = $true; break }
                }
            }
        }
        if (-not $Installed) {
            foreach ($Mirror in $PypiMirrors) {
                & $PipBin install --disable-pip-version-check -i $Mirror -e $InstallDir
                if ($LASTEXITCODE -eq 0) { $Installed = $true; break }
            }
        }
        if (-not $Installed) { throw (_X_CueMsg "5L6d6LWW5a6J6KOF5aSx6LSl77yM6K+35qOA5p+l572R57uc6L+e5o6l44CC") }
    } else {
        Write-Host (_X_CueMsg "5pys5py65pyq5qOA5rWL5YiwIFB5dGhvbiAzLjExK++8jOato+WcqOiHquWKqOS4i+i9vei9u+mHj+e7v+iJsui/kOihjOeOr+Wig++8iOaXoOmcgOaJi+WKqOWuieijhSBQeXRob27vvIkuLi4=") -ForegroundColor Cyan
        $UvDir = Join-Path $env:LOCALAPPDATA "X_Cue\bin"
        New-Item -ItemType Directory -Force -Path $UvDir | Out-Null
        $UvExe = Join-Path $UvDir "uv.exe"
        if (-not (Test-Path -LiteralPath $UvExe)) {
            $env:UV_UNMANAGED_INSTALL = $UvDir
            try {
                Invoke-RestMethod -Uri "$MirrorBase/uv-install.ps1" -TimeoutSec 25 | Invoke-Expression
            } catch {
                Invoke-RestMethod -Uri "https://astral.sh/uv/install.ps1" -TimeoutSec 25 | Invoke-Expression
            }
        }
        if (-not (Test-Path -LiteralPath $UvExe)) { throw (_X_CueMsg "5peg5rOV6Ieq5Yqo5LiL6L296L+Q6KGM5byV5pOO77yM6K+35qOA5p+l572R57uc44CC") }
        $VenvPy = Join-Path $VenvDir "Scripts\python.exe"
        if (-not (Test-Path -LiteralPath $VenvPy)) {
            $env:UV_PYTHON_INSTALL_MIRROR = "https://mirror.nju.edu.cn/github-release/indygreg/python-build-standalone"
            & $UvExe venv --python 3.12 $VenvDir
            if ($LASTEXITCODE -ne 0) {
                Remove-Item Env:UV_PYTHON_INSTALL_MIRROR -ErrorAction SilentlyContinue
                & $UvExe venv --python 3.12 $VenvDir
                if ($LASTEXITCODE -ne 0) { throw "uv venv failed" }
            }
        }
        $Installed = $false
        if (Test-Path -LiteralPath $LockFile) {
            foreach ($Mirror in $PypiMirrors) {
                & $UvExe pip install --python $VenvPy --only-binary=:all: --index-url $Mirror "setuptools>=75" -r $LockFile
                if ($LASTEXITCODE -eq 0) {
                    & $UvExe pip install --python $VenvPy --no-build-isolation --no-deps -e $InstallDir
                    if ($LASTEXITCODE -eq 0) { $Installed = $true; break }
                }
            }
        }
        if (-not $Installed) {
            foreach ($Mirror in $PypiMirrors) {
                & $UvExe pip install --python $VenvPy --index-url $Mirror -e $InstallDir
                if ($LASTEXITCODE -eq 0) { $Installed = $true; break }
            }
        }
        if (-not $Installed) { throw (_X_CueMsg "5L6d6LWW5a6J6KOF5aSx6LSl77yM6K+35qOA5p+l572R57uc6L+e5o6l44CC") }
    }
}

$LanIp = Get-X_CueLanIp
Write-Host ""
Write-Host (_X_CueMsg "5q2j5Zyo5ZCv5YqoIFhfQ3VlIOacjeWKoe+8iOWwsee7quWQjuiHquWKqOaJk+W8gOa1j+iniOWZqO+8ie+8mg==") $Url -ForegroundColor Green
if ($LanIp) {
    Write-Host (_X_CueMsg "5ZCM5LiAIFdpLUZpIOS4i+aJi+acuiAvIOWFtuS7luiuvuWkh+iuv+mXru+8iGlQaG9uZSDkvqfplK7or4blsY/loavlhpnmraTlnLDlnYDvvInvvJo=") "http://${LanIp}:$Port" -ForegroundColor Cyan
}
Write-Host (_X_CueMsg "5o+Q56S677ya6Iul5by55Ye6IFdpbmRvd3Mg6Ziy54Gr5aKZ56qX5Y+j77yM6K+35ZCM5pe25Yu+6YCJ44CM5LiT55So572R57uc44CN5ZKM44CM5YWs55So572R57uc44CN5bm25YWB6K646K6/6Zeu77yM5ZCm5YiZIGlQaG9uZSDkvqfplK7ml6Dms5Xot6jlsYDln5/nvZHov57mjqXjgII=") -ForegroundColor Yellow
Write-Host (_X_CueMsg "5pel5bi45L2/55So6K+35bCG5q2k56qX5Y+j5pyA5bCP5YyW77yI55u05o6l5YWz6Zet56qX5Y+j5bCG5YGc5q2i5ZCO5Y+w6L+95pu05LiOIGlQaG9uZSDkvqfplK7mnI3liqHvvInjgII=") -ForegroundColor DarkGray
Write-Host ""

$PollScript = "for(`$i=0;`$i -lt 80;`$i++){try{`$r=[Net.WebRequest]::Create('$Url/healthz');`$r.Proxy=`$null;`$r.Timeout=1500;`$w=`$r.GetResponse();`$sr=New-Object System.IO.StreamReader(`$w.GetResponseStream(),[System.Text.Encoding]::UTF8);`$b=`$sr.ReadToEnd();`$sr.Close();`$w.Close();if((`$b -match '`"app`"') -and (`$b -match '`"X_Cue`"')){Start-Process '$Url';break}}catch{};Start-Sleep -Milliseconds 500}"
$EncPoll = [System.Convert]::ToBase64String([System.Text.Encoding]::Unicode.GetBytes($PollScript))
$PsExe = if (Get-Command pwsh.exe -ErrorAction SilentlyContinue) { "pwsh.exe" } else { "powershell.exe" }
Start-Process $PsExe -WindowStyle Hidden -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", $EncPoll | Out-Null

& $X_CueExe serve --host 0.0.0.0 --port $Port
