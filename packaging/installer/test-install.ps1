# Install LITMUS with the Setup that was just built, update it, and remove it,
# checking each step. Run by the release workflow on its Windows runner, as an
# administrator, on a machine that has no LITMUS installed:
#
#   ./packaging/installer/test-install.ps1 -Setup dist/installer/LITMUS-Setup.exe -Bundle dist/LITMUS
#
# It stops at the first thing that is not as it should be.

param(
    [Parameter(Mandatory = $true)][string]$Setup,
    [Parameter(Mandatory = $true)][string]$Bundle
)

$ErrorActionPreference = "Stop"

$Setup = (Resolve-Path $Setup).Path
$Bundle = (Resolve-Path $Bundle).Path
$App = Join-Path $env:ProgramFiles "LITMUS"
$Exe = Join-Path $App "LITMUS.exe"
$Shortcut = Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\LITMUS.lnk"
# The AppId in litmus.iss, as Windows files it.
$Key = "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{8B2F6C1E-5D47-4A39-9E0B-7C3D1F4A6B25}_is1"
$Silent = "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"
$Work = Join-Path $env:TEMP "litmus-installer-test"
New-Item -ItemType Directory -Force -Path $Work | Out-Null

function Step([string]$Name) { Write-Host ""; Write-Host "== $Name" }

function Check([bool]$Ok, [string]$What) {
    if (-not $Ok) { throw "NOT AS IT SHOULD BE: $What" }
    Write-Host "   ok: $What"
}

function Run([string]$File, [string[]]$Arguments) {
    $process = Start-Process -FilePath $File -ArgumentList $Arguments -Wait -PassThru
    return $process.ExitCode
}

# The program has no console: what it prints is only seen in a file.
function Run-App([string[]]$Arguments, [string]$Name) {
    $out = Join-Path $Work "$Name.txt"
    $process = Start-Process -FilePath $Exe -ArgumentList $Arguments -Wait -PassThru `
        -RedirectStandardOutput $out -RedirectStandardError "$out.err"
    Get-Content $out -ErrorAction SilentlyContinue | Select-Object -First 12 | ForEach-Object { Write-Host "      $_" }
    return $process.ExitCode
}

# Each file under a folder, with its size. A link is given the size of the file
# it points to, which is what is installed in its place; its own size is 0.
function Files-Under([string]$Root) {
    $prefix = $Root.TrimEnd("\") + "\"
    $found = @{}
    Get-ChildItem -LiteralPath $Root -Recurse -File -Force | ForEach-Object {
        $length = $_.Length
        if ($_.LinkType -eq "SymbolicLink") {
            $target = $_.ResolveLinkTarget($true)
            if ($target) { $length = $target.Length }
        }
        $found[$_.FullName.Substring($prefix.Length)] = $length
    }
    return $found
}

# What is not installed as it was built: each with both sizes, to tell a file
# that is missing from one that is short.
function Show-Differences($Built, $Installed) {
    $wrong = @($Built.Keys | Where-Object { $Installed[$_] -ne $Built[$_] })
    $wrong | Select-Object -First 10 | ForEach-Object {
        $there = if ($Installed.ContainsKey($_)) { "$($Installed[$_]) bytes installed" } else { "not installed" }
        Write-Host "      $_ : built $($Built[$_]) bytes, $there"
    }
    return $wrong.Count
}

Step "Before: nothing installed, and a user's data in place"
Check (-not (Test-Path $App)) "no $App yet"
$Data = Join-Path $env:APPDATA "LITMUS"
$Marker = Join-Path $Data "installer-test-marker.txt"
New-Item -ItemType Directory -Force -Path $Data | Out-Null
Set-Content -Path $Marker -Value "a user's own data: Setup must never touch this"

Step "The Setup that was built"
$bundleBytes = (Get-ChildItem -LiteralPath $Bundle -Recurse -File -Force | Measure-Object Length -Sum).Sum
$setupBytes = (Get-ChildItem -LiteralPath (Split-Path $Setup) -File | Measure-Object Length -Sum).Sum
Write-Host ("   bundle {0:N0} MB, Setup {1:N0} MB" -f ($bundleBytes / 1MB), ($setupBytes / 1MB))
# Larger than what it installs would mean something is in it twice.
Check ($setupBytes -le $bundleBytes * 1.02 + 20MB) "Setup is no larger than what it installs"

Step "Install"
Check ((Run $Setup ($Silent + "/LOG=$Work\install.log")) -eq 0) "Setup finished without an error"
Check (Test-Path $Exe) "LITMUS.exe is in Program Files"
Check (Test-Path $Shortcut) "there is a Start menu entry, which is what Windows search finds"
$entry = Get-ItemProperty -Path $Key
Check ($entry.DisplayName -eq "LITMUS") "Windows lists it as LITMUS"
Check ($entry.DisplayVersion -match "^\d+\.\d+\.\d+ \(build .+\)$") "with its version and build: $($entry.DisplayVersion)"
Check ($entry.InstallLocation.TrimEnd("\") -eq $App) "installed in $App"

Step "Everything the build made was installed"
$built = Files-Under $Bundle
$installed = Files-Under $App
$links = @(Get-ChildItem -LiteralPath $Bundle -Recurse -Force | Where-Object { $_.LinkType -eq "SymbolicLink" })
Check ($links.Count -eq 0) "the bundle holds no links, which Setup could not carry"
Check ((Show-Differences $built $installed) -eq 0) "all $($built.Count) files are there, each the size it was built"
Check ((Run-App @("--verify") "verify-installed") -eq 0) "the installed copy passes its own check"

Step "It runs from a folder it cannot write to"
# An administrator can write to Program Files; the people who use it cannot.
# Deny everyone, to see the program as they will.
& icacls $App /deny "*S-1-1-0:(OI)(CI)(WD,AD,WEA,WA,DC)" /Q | Out-Null
try {
    $refused = $false
    try { Set-Content -Path (Join-Path $App "probe.txt") -Value "x" -ErrorAction Stop } catch { $refused = $true }
    Check $refused "the folder refuses a new file"
    Check ((Run-App @("--self-test") "self-test-read-only") -eq 0) "the program starts and reports what it can do"
    Check ((Run-App @("--verify") "verify-read-only") -eq 0) "and still passes its own check"
}
finally {
    & icacls $App /remove:d "*S-1-1-0" /T /Q | Out-Null
}

Step "Setup will not replace the program while it is open"
# The program holds this name for as long as it is open (litmus/winapp.py).
$held = New-Object System.Threading.Mutex($false, "LITMUS.Running")
try {
    $stamp = (Get-Item $Exe).LastWriteTimeUtc
    Check ((Run $Setup $Silent) -ne 0) "Setup stops when the program is open"
    Check ((Get-Item $Exe).LastWriteTimeUtc -eq $stamp) "and leaves the installed copy as it was"
}
finally {
    $held.Dispose()
}
# A copy from before the program was renamed holds its earlier name. Setup
# replaces that copy too, and must not while it is open.
$held = New-Object System.Threading.Mutex($false, "WHISPERS.Running")
try {
    Check ((Run $Setup $Silent) -ne 0) "Setup stops when a copy under the earlier name is open"
}
finally {
    $held.Dispose()
}

Step "Update: run Setup over the installed copy"
# What an older build could have left behind, and a newer one no longer ships.
# The last two are what a copy installed as WHISPERS left: its program file,
# and the Start menu entry that would go on starting it.
$stale = @(
    (Join-Path $App "_internal\left-by-an-older-build.dll"),
    (Join-Path $App "_internal\litmus_assets\left-by-an-older-build.bin"),
    (Join-Path $App "WHISPERS.exe"),
    (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\WHISPERS.lnk")
)
$stale | ForEach-Object { Set-Content -Path $_ -Value "stale" }
Check ((Run $Setup ($Silent + "/LOG=$Work\update.log")) -eq 0) "Setup finished without an error"
$stale | ForEach-Object { Check (-not (Test-Path $_)) "gone: $(Split-Path $_ -Leaf)" }
$installed = Files-Under $App
Check ((Show-Differences $built $installed) -eq 0) "all $($built.Count) files are there again"
Check ((Run-App @("--verify") "verify-updated") -eq 0) "the updated copy passes its own check"
$entries = @(Get-ChildItem "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall" |
    Where-Object { $_.GetValue("DisplayName") -eq "LITMUS" })
Check ($entries.Count -eq 1) "Windows still lists one LITMUS, not two"
Check (Test-Path $Marker) "the user's data is untouched"

Step "Uninstall"
$uninstaller = Join-Path $App "unins000.exe"
Check (Test-Path $uninstaller) "there is an uninstaller"
Run $uninstaller $Silent | Out-Null
# The uninstaller finishes from a copy of itself: give it a moment.
$deadline = (Get-Date).AddSeconds(180)
while ((Test-Path $Exe) -and (Get-Date) -lt $deadline) { Start-Sleep -Seconds 2 }
Start-Sleep -Seconds 3
Check (-not (Test-Path $Exe)) "the program is gone"
Check (-not (Test-Path (Join-Path $App "_internal"))) "and its libraries and models"
Check (-not (Test-Path $Shortcut)) "the Start menu entry is gone"
Check (-not (Test-Path $Key)) "Windows no longer lists it"
Check (Test-Path $Marker) "the user's data is still there"

Remove-Item -LiteralPath $Marker -Force
Write-Host ""
Write-Host "Setup installs, updates and uninstalls as it should."
