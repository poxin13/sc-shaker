<#
.SYNOPSIS
Uninstall SC Shaker for the current Windows user.

.DESCRIPTION
Asks a running SC Shaker to quit, puts D-BOX's connector back as it was (one
Windows prompt, only if SC Shaker changed it), removes the shortcuts, the
Apps & features entry and SC Shaker's files. Settings and recordings in
<home>\data are kept unless you say otherwise.

.PARAMETER Home
The install folder. Default: the folder this script is in.

.PARAMETER KeepData
Keep the settings and recordings without asking.

.PARAMETER RemoveData
Remove the settings and recordings too, without asking.
#>
[CmdletBinding()]
param(
    [Alias('Home')][string]$InstallHome,
    [switch]$KeepData,
    [switch]$RemoveData,
    # For tests: leave the shortcuts and the Apps & features entry alone.
    [Parameter(DontShow)][switch]$NoShortcuts,
    # For tests: do not put D-BOX's connector back (no Windows prompt).
    [Parameter(DontShow)][switch]$SkipConnector,
    # For tests: the control page port of a copy that may be running.
    [Parameter(DontShow)][int]$UiPort = 8765
)

$LiveMotion = 'C:\ProgramData\D-BOX\Gaming\LiveMotion'
$BackupSuffix = '.sc-api-backup'        # what tools\patch_connector.py keeps D-BOX's files as
$UninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\SCShaker'

function Say([string]$Text) { Write-Host $Text }

function Fail([string]$What) {
    $e = New-Object System.Exception $What
    $e.Data['ScShaker'] = $true
    throw $e
}

function Get-Reason($Exception) {
    $text = $Exception.GetBaseException().Message
    return (($text -replace '\s+', ' ').Trim()).TrimEnd('.')
}

# Remove a file or folder, retrying for a few seconds while a closing copy of
# SC Shaker still holds it.
function Remove-Tree([string]$Path) {
    for ($try = 1; ; $try++) {
        if (-not (Test-Path -LiteralPath $Path)) { return }
        try {
            Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop
        } catch {
            if ($try -ge 10) {
                Fail "Could not remove $Path ($(Get-Reason $_.Exception)). Quit SC Shaker (its icon in the notification area, then Quit)."
            }
            Start-Sleep -Milliseconds 500
        }
    }
}

# Ask the copy of SC Shaker that may be running something through its control
# page. Returns the parsed JSON answer, or $null if nothing answers.
function Invoke-Shaker([string]$Method, [string]$Path) {
    try {
        $request = [System.Net.HttpWebRequest]::Create("http://127.0.0.1:$UiPort$Path")
        $request.Method = $Method
        $request.Proxy = $null
        $request.Timeout = 2000
        $request.ReadWriteTimeout = 2000
        if ($Method -eq 'POST') {
            $body = [System.Text.Encoding]::ASCII.GetBytes('{}')
            $request.ContentType = 'application/json'
            $request.ContentLength = $body.Length
            $stream = $request.GetRequestStream()
            $stream.Write($body, 0, $body.Length)
            $stream.Close()
        }
        $response = $request.GetResponse()
        try {
            $text = (New-Object System.IO.StreamReader $response.GetResponseStream()).ReadToEnd()
        } finally {
            $response.Close()
        }
        return ($text | ConvertFrom-Json)
    } catch {
        return $null
    }
}

function Test-ShakerRunning {
    $meta = @(Invoke-Shaker 'GET' '/api/meta' | ForEach-Object { $_ })
    return [bool]($meta | Where-Object { $_ -and $_.id -eq 'weapon' })
}

function Resolve-Home([string]$Path) {
    if (-not $Path) { $Path = $PSScriptRoot }
    if (-not $Path) { $Path = $env:SC_SHAKER_HOME }
    if (-not $Path) { $Path = Join-Path $env:LOCALAPPDATA 'SC Shaker' }
    $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
    return [System.IO.Path]::GetFullPath($full).TrimEnd('\')
}

# Only ever remove things from a folder the installer made: it has the
# launcher and the Python or app folder.
function Assert-Install([string]$HomeDir) {
    $hasLauncher = Test-Path -LiteralPath (Join-Path $HomeDir 'launch.pyw') -PathType Leaf
    $hasFiles = (Test-Path -LiteralPath (Join-Path $HomeDir 'app') -PathType Container) -or
                (Test-Path -LiteralPath (Join-Path $HomeDir 'python') -PathType Container)
    if (-not ($hasLauncher -and $hasFiles)) {
        Fail "$HomeDir does not look like an SC Shaker install, so nothing was removed."
    }
}

function Get-KeepData([string]$HomeDir) {
    if ($KeepData -and $RemoveData) { Fail 'Use -KeepData or -RemoveData, not both.' }
    if ($KeepData) { return $true }
    if ($RemoveData) { return $false }
    if (-not (Test-Path -LiteralPath (Join-Path $HomeDir 'data'))) { return $true }
    if ([Console]::IsInputRedirected) { return $true }      # nobody to ask: keep
    $answer = Read-Host 'Keep your settings and recordings? (Y/n)'
    return ($answer -notmatch '^\s*n')
}

function Stop-RunningShaker {
    if (-not (Test-ShakerRunning)) { return }
    Say 'Closing SC Shaker...'
    [void](Invoke-Shaker 'POST' '/api/quit')
    $deadline = (Get-Date).AddSeconds(10)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
        if (-not (Test-ShakerRunning)) {
            Start-Sleep -Seconds 1          # let the process finish exiting
            return
        }
    }
}

# True if SC Shaker changed D-BOX's connector (it kept D-BOX's own files beside it).
function Test-ConnectorChanged {
    if (-not (Test-Path -LiteralPath $LiveMotion -PathType Container)) { return $false }
    foreach ($folder in Get-ChildItem -LiteralPath $LiveMotion -Directory -Force) {
        foreach ($name in 'LiveMotionConnector.config', 'livemotion.crt') {
            if (Test-Path -LiteralPath (Join-Path $folder.FullName ($name + $BackupSuffix))) { return $true }
        }
    }
    return $false
}

# Put D-BOX's connector back with the app's own restore, as administrator.
# ProcessStartInfo rather than Start-Process -Verb RunAs, whose
# -WorkingDirectory treats [ and ] in a path as wildcards.
function Restore-Connector([string]$HomeDir) {
    if ($SkipConnector) { return }
    if (-not (Test-ConnectorChanged)) {
        Say 'D-BOX''s connector has nothing of SC Shaker''s to put back.'
        return
    }
    $python = Join-Path $HomeDir 'python\python.exe'
    $current = Join-Path $HomeDir 'app\current.txt'
    $appDir = ''
    if (Test-Path -LiteralPath $current -PathType Leaf) {
        $appDir = Join-Path $HomeDir ('app\' + ([System.IO.File]::ReadAllText($current)).Trim())
    }
    if (-not ((Test-Path -LiteralPath $python -PathType Leaf) -and $appDir -and
              (Test-Path -LiteralPath (Join-Path $appDir 'shaker\connector.py') -PathType Leaf))) {
        Say 'Warning: SC Shaker''s files are incomplete, so D-BOX''s connector could not be put back.'
        return
    }
    Say 'Putting D-BOX''s connector back as it was. Windows asks for permission: choose Yes.'
    $result = Join-Path ([System.IO.Path]::GetTempPath()) ('sc-shaker-restore-' + [guid]::NewGuid().ToString('N') + '.json')
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $python
    $info.Arguments = "-E -s -m shaker.connector restore --result `"$result`""
    $info.WorkingDirectory = $appDir
    $info.Verb = 'runas'
    $info.UseShellExecute = $true
    $info.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
    try {
        $process = [System.Diagnostics.Process]::Start($info)
    } catch {
        Fail "Windows did not allow it ($(Get-Reason $_.Exception)), so nothing was removed. Run the uninstaller again and choose Yes."
    }
    $process.WaitForExit()
    try {
        $answer = [System.IO.File]::ReadAllText($result) | ConvertFrom-Json
        Remove-Item -LiteralPath $result -Force -ErrorAction SilentlyContinue
    } catch {
        $answer = $null
    }
    if ($answer -and $answer.ok) {
        Say "  $($answer.message)"
    } elseif ($answer) {
        Say "Warning: D-BOX's connector could not be put back: $($answer.message)"
    } else {
        Say 'Warning: putting D-BOX''s connector back stopped without saying how it went.'
    }
}

# A shortcut is ours if it starts something in this install folder.
function Remove-OurShortcut([string]$Link, [string]$HomeDir) {
    if (-not (Test-Path -LiteralPath $Link -PathType Leaf)) { return }
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($Link)
    $inside = $HomeDir + '\'
    if ($shortcut.TargetPath.StartsWith($inside, [System.StringComparison]::OrdinalIgnoreCase) -or
        $shortcut.Arguments.IndexOf($inside, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
        Remove-Item -LiteralPath $Link -Force
    }
}

# The Desktop, Start Menu and Startup shortcuts, if they are this install's
# (a git clone's "SC Shaker" shortcut stays).
function Remove-ShortcutFiles([string]$HomeDir, [string]$Desktop, [string]$Programs, [string]$Startup) {
    $menu = Join-Path $Programs 'SC Shaker'
    Remove-OurShortcut (Join-Path $Desktop 'SC Shaker.lnk') $HomeDir
    Remove-OurShortcut (Join-Path $Startup 'SC Shaker.lnk') $HomeDir
    Remove-OurShortcut (Join-Path $menu 'SC Shaker.lnk') $HomeDir
    Remove-OurShortcut (Join-Path $menu 'Uninstall SC Shaker.lnk') $HomeDir
    if ((Test-Path -LiteralPath $menu) -and -not (Get-ChildItem -LiteralPath $menu -Force)) {
        Remove-Item -LiteralPath $menu -Force
    }
}

function Remove-Shortcuts([string]$HomeDir) {
    if ($NoShortcuts) { return }
    Say 'Removing the shortcuts and the Apps & features entry...'
    Remove-ShortcutFiles $HomeDir ([System.Environment]::GetFolderPath('Desktop')) `
        ([System.Environment]::GetFolderPath('Programs')) ([System.Environment]::GetFolderPath('Startup'))
    if (Test-Path -LiteralPath $UninstallKey) {
        $location = (Get-ItemProperty -LiteralPath $UninstallKey).InstallLocation
        if (-not $location -or $location.TrimEnd('\') -eq $HomeDir) {
            Remove-Item -LiteralPath $UninstallKey -Recurse -Force
        }
    }
}

# The launcher goes near the end, so a retry after a failure here still finds
# the folder recognisable as an install.
function Remove-Files([string]$HomeDir, [bool]$Keep) {
    Say "Removing SC Shaker's files from $HomeDir..."
    foreach ($name in 'python', 'python.partial', 'downloads', 'shaker.ico', 'app', 'launch.pyw') {
        Remove-Tree (Join-Path $HomeDir $name)
    }
    $data = Join-Path $HomeDir 'data'
    if (-not $Keep) {
        Say 'Removing your settings and recordings...'
        Remove-Tree $data
    }
    Remove-Tree (Join-Path $HomeDir 'uninstall.ps1')        # this script, last
    if (-not (Get-ChildItem -LiteralPath $HomeDir -Force)) {
        try {
            Remove-Item -LiteralPath $HomeDir -Force -ErrorAction Stop
        } catch {
            Say "The empty folder $HomeDir is still in use; delete it yourself later."
        }
    }
}

function Uninstall-SCShaker {
    $ErrorActionPreference = 'Stop'
    Say 'SC Shaker uninstaller'
    $homeDir = Resolve-Home $InstallHome
    Assert-Install $homeDir
    $keep = Get-KeepData $homeDir
    # Out of the install folder, so Windows lets it be removed.
    $away = [System.IO.Path]::GetTempPath()
    Set-Location -LiteralPath $away
    [System.Environment]::CurrentDirectory = $away
    Stop-RunningShaker
    Restore-Connector $homeDir
    Remove-Shortcuts $homeDir
    Remove-Files $homeDir $keep
    Say ''
    Say 'SC Shaker is uninstalled.'
    $data = Join-Path $homeDir 'data'
    if ($keep -and (Test-Path -LiteralPath $data)) {
        Say "Your settings and recordings are kept in $data"
    }
}

# Dot-sourced (the tests), only define the functions.
if ($MyInvocation.InvocationName -eq '.') { return }
$exitCode = 0
try {
    Uninstall-SCShaker
} catch {
    $e = $_.Exception
    if ($e.Data['ScShaker']) { $what = $e.Message } else { $what = "Something went wrong: $(Get-Reason $e)." }
    Write-Host ''
    Write-Host "$what Run the uninstaller again to retry." -ForegroundColor Red
    $exitCode = 1
}
# Started from the Start Menu or Apps & features, the window would close at once.
if (-not [Console]::IsInputRedirected) {
    try { [void](Read-Host 'Press Enter to close') } catch { }
}
if ($PSCommandPath) { exit $exitCode }
