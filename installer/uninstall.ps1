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
    [Parameter(DontShow)][int]$UiPort = 8765,
    # For tests: a fake D-BOX LiveMotion folder, passed on to the restore.
    [Parameter(DontShow)][string]$LiveMotionDir
)

# Started from a PowerShell 7 window, Windows PowerShell inherits PowerShell
# 7's module folders and then cannot load its own built-in commands
# (Get-FileHash, Invoke-WebRequest and the rest). Use its own module path.
if ($PSVersionTable.PSEdition -ne 'Core') {
    $env:PSModulePath = @(
        [Environment]::GetEnvironmentVariable('PSModulePath', 'Machine'),
        (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'WindowsPowerShell\Modules')
    ) -join ';'
}

$LiveMotion = 'C:\ProgramData\D-BOX\Gaming\LiveMotion'
if ($LiveMotionDir) { $LiveMotion = $LiveMotionDir }
$BackupSuffix = '.sc-api-backup'        # what tools\patch_connector.py keeps D-BOX's files as
$UninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\SCShaker'
$RestoreTimeout = 120                   # seconds, as the app's own connector setup waits
# Everything SC Shaker keeps in its install folder (as in install.ps1).
$OwnNames = 'data', 'downloads', 'python', 'python.partial', 'app', 'launch.pyw', 'uninstall.ps1', 'shaker.ico'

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
    $full = [System.IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path))
    if ($full.Length -gt [System.IO.Path]::GetPathRoot($full).Length) { $full = $full.TrimEnd('\') }
    return $full                            # a drive root keeps its backslash (C:\, not C:)
}

# The same rule as the installer's: never a drive, the user folder or one above
# it, or a folder holding anything but SC Shaker's own names.
function Assert-DedicatedHome([string]$HomeDir) {
    if ($HomeDir.TrimEnd('\') -eq [System.IO.Path]::GetPathRoot($HomeDir).TrimEnd('\')) {
        Fail "$HomeDir is a whole drive, not an SC Shaker install, so nothing was removed."
    }
    $userFolder = [System.Environment]::GetFolderPath('UserProfile')
    if ($userFolder) {
        $userFolder = [System.IO.Path]::GetFullPath($userFolder).TrimEnd('\')
        if ($userFolder -eq $HomeDir -or $userFolder.StartsWith($HomeDir + '\', [System.StringComparison]::OrdinalIgnoreCase)) {
            Fail "$HomeDir is your user folder or holds it, not an SC Shaker install, so nothing was removed."
        }
    }
    if (-not (Test-Path -LiteralPath $HomeDir -PathType Container)) {
        Fail "There is no folder $HomeDir, so nothing was removed."
    }
    $foreign = @(Get-ChildItem -LiteralPath $HomeDir -Force | Where-Object { $OwnNames -notcontains $_.Name } | ForEach-Object { $_.Name })
    if ($foreign.Count) {
        Fail "$HomeDir also holds things that are not SC Shaker's ($(($foreign | Select-Object -First 3) -join ', ')), so nothing was removed. Move them elsewhere first."
    }
}

# Only ever remove things from a folder the installer made: it has the
# launcher or the uninstaller. (Assert-DedicatedHome already made sure it holds
# nothing but SC Shaker's names, so an uninstall that stopped halfway can be
# run again from the shortcuts it left.)
function Assert-Install([string]$HomeDir) {
    $hasLauncher = Test-Path -LiteralPath (Join-Path $HomeDir 'launch.pyw') -PathType Leaf
    $hasUninstaller = Test-Path -LiteralPath (Join-Path $HomeDir 'uninstall.ps1') -PathType Leaf
    if (-not ($hasLauncher -or $hasUninstaller)) {
        Fail "$HomeDir does not look like an SC Shaker install, so nothing was removed."
    }
}

# Whether there is someone at the window to answer a question.
function Test-CanAsk {
    return -not [Console]::IsInputRedirected
}

function Get-KeepData([string]$HomeDir) {
    if ($KeepData -and $RemoveData) { Fail 'Use -KeepData or -RemoveData, not both.' }
    if ($KeepData) { return $true }
    if ($RemoveData) { return $false }
    if (-not (Test-Path -LiteralPath (Join-Path $HomeDir 'data'))) { return $true }
    if (-not (Test-CanAsk)) { return $true }                # nobody to ask: keep
    $answer = Read-Host 'Keep your settings and recordings? (Y/n)'
    return ($answer -notmatch '^\s*n')
}

# After Windows refused the restore (the prompt declined, or no administrator
# to approve it): go on only if the user says so. Nobody to ask: stop.
function Confirm-SkipRestore([string]$Reason) {
    if (-not (Test-CanAsk)) { return $false }
    Say "Windows did not allow it ($Reason)."
    $answer = Read-Host 'Continue without putting D-BOX''s connector back? (y/N)'
    return ($answer -match '^\s*y')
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
    Fail 'SC Shaker did not close, so nothing was removed. Quit it from its icon in the notification area.'
}

# True if SC Shaker changed D-BOX's connector: it kept D-BOX's own files beside
# it, or a folder still holds SC Shaker's certificate (a folder the setup
# created, or one D-BOX re-created, has nothing kept beside it).
function Test-ConnectorChanged([string]$HomeDir) {
    if (-not (Test-Path -LiteralPath $LiveMotion -PathType Container)) { return $false }
    $ours = Join-Path $HomeDir 'data\certs\livemotion.crt'
    $ourHash = ''
    if (Test-Path -LiteralPath $ours -PathType Leaf) {
        $ourHash = (Get-FileHash -LiteralPath $ours -Algorithm SHA256).Hash
    }
    foreach ($folder in Get-ChildItem -LiteralPath $LiveMotion -Directory -Force) {
        foreach ($name in 'LiveMotionConnector.config', 'livemotion.crt') {
            if (Test-Path -LiteralPath (Join-Path $folder.FullName ($name + $BackupSuffix))) { return $true }
        }
        $cert = Join-Path $folder.FullName 'livemotion.crt'
        if ($ourHash -and (Test-Path -LiteralPath $cert -PathType Leaf) -and
            (Get-FileHash -LiteralPath $cert -Algorithm SHA256).Hash -eq $ourHash) { return $true }
    }
    return $false
}

# The restore's command line: the app's own helper, given SC Shaker's
# certificate so it can also remove SC Shaker's files where D-BOX kept none.
# ProcessStartInfo rather than Start-Process -Verb RunAs, whose
# -WorkingDirectory treats [ and ] in a path as wildcards.
function New-RestoreInfo([string]$HomeDir, [string]$AppDir, [string]$Result) {
    $certs = Join-Path $HomeDir 'data\certs'
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = Join-Path $HomeDir 'python\python.exe'
    $info.Arguments = "-E -s -m shaker.connector restore --cert-dir `"$certs`" --result `"$Result`""
    if ($LiveMotionDir) { $info.Arguments += " --livemotion `"$LiveMotion`"" }
    $info.WorkingDirectory = $AppDir
    $info.Verb = 'runas'
    $info.UseShellExecute = $true
    $info.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
    return $info
}

# The one start behind a Windows prompt (the tests put a plain start in its place).
function Start-Elevated($Info) {
    return [System.Diagnostics.Process]::Start($Info)
}

# Put D-BOX's connector back with the app's own restore, as administrator.
function Restore-Connector([string]$HomeDir) {
    if ($SkipConnector) { return }
    if (-not (Test-ConnectorChanged $HomeDir)) {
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
        Fail 'SC Shaker''s files are incomplete, so D-BOX''s connector cannot be put back and nothing was removed. Run the installer once to repair them.'
    }
    Say 'Putting D-BOX''s connector back as it was. Windows asks for permission: choose Yes.'
    $result = Join-Path ([System.IO.Path]::GetTempPath()) ('sc-shaker-restore-' + [guid]::NewGuid().ToString('N') + '.json')
    try {
        $process = Start-Elevated (New-RestoreInfo $HomeDir $appDir $result)
    } catch {
        $reason = Get-Reason $_.Exception
        if (Confirm-SkipRestore $reason) {
            Say 'Going on. D-BOX''s connector still points at SC Shaker.'
            return
        }
        Fail "Windows did not allow it ($reason), so nothing was removed. Run the uninstaller again and choose Yes."
    }
    Complete-Restore $process $result
}

# Wait for the elevated restore and read its result file. Anything but a
# reported success stops the uninstall before anything is removed.
function Complete-Restore($Process, [string]$Result) {
    if (-not $Process.WaitForExit($RestoreTimeout * 1000)) {
        Fail "Putting D-BOX's connector back took more than $RestoreTimeout seconds, so nothing was removed."
    }
    try {
        $answer = [System.IO.File]::ReadAllText($result) | ConvertFrom-Json
        Remove-Item -LiteralPath $result -Force -ErrorAction SilentlyContinue
    } catch {
        $answer = $null
    }
    if (-not $answer) {
        Fail 'Putting D-BOX''s connector back stopped without a result, so nothing was removed.'
    }
    if (-not $answer.ok) {
        Fail "D-BOX's connector could not be put back ($($answer.message)), so nothing was removed."
    }
    Say "  $($answer.message)"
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
# the folder recognisable as an install (and the shortcuts and the Apps &
# features entry, removed after this, still offer the retry).
function Remove-Files([string]$HomeDir, [bool]$Keep) {
    Say "Removing SC Shaker's files from $HomeDir..."
    foreach ($name in 'python', 'python.partial', 'downloads', 'shaker.ico', 'app', 'launch.pyw') {
        Remove-Tree (Join-Path $HomeDir $name)
    }
    if (-not $Keep) {
        Say 'Removing your settings and recordings...'
        Remove-Tree (Join-Path $HomeDir 'data')
    }
}

# The uninstaller itself goes last, then the folder if nothing is left in it.
function Remove-Self([string]$HomeDir) {
    Remove-Tree (Join-Path $HomeDir 'uninstall.ps1')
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
    Assert-DedicatedHome $homeDir
    Assert-Install $homeDir
    $keep = Get-KeepData $homeDir
    # Out of the install folder, so Windows lets it be removed.
    $away = [System.IO.Path]::GetTempPath()
    Set-Location -LiteralPath $away
    [System.Environment]::CurrentDirectory = $away
    # Anything that fails up to here leaves everything in place.
    Stop-RunningShaker
    Restore-Connector $homeDir
    Remove-Files $homeDir $keep
    Remove-Shortcuts $homeDir
    Remove-Self $homeDir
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
