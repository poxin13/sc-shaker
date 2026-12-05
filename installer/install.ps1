<#
.SYNOPSIS
Install, repair or upgrade SC Shaker for the current Windows user.

.DESCRIPTION
Needs no administrator rights and changes nothing outside the install folder,
the user's own shortcuts and the user's Apps & features entry. Running it
again repairs or upgrades: Python is only downloaded when it is missing or
not the pinned version, and the settings and recordings in <home>\data are
never touched.

Steps: check Windows; find the latest release on GitHub (or use -Source); make
sure the private Python is there; unpack the app into app\<version>, install
its Python packages, make it current; shortcuts and the Apps & features
entry; check for D-BOX; start SC Shaker.

.PARAMETER Home
Where to install. Default: %SC_SHAKER_HOME% if set, else
%LOCALAPPDATA%\SC Shaker. It must be a folder of SC Shaker's own: new, empty,
or holding only SC Shaker's files (never a drive or the user folder).

.PARAMETER Source
A local zip or folder holding SC Shaker's code, used instead of the latest
GitHub release. The version is read from its shaker\__init__.py.

.PARAMETER NoShortcuts
Make no shortcuts and no Apps & features entry.

.PARAMETER NoStart
Start nothing at the end: neither SC Shaker nor D-BOX's download.
#>
[CmdletBinding()]
param(
    [Alias('Home')][string]$InstallHome,
    [string]$Source,
    [switch]$NoShortcuts,
    [switch]$NoStart,
    # For tests: a local copy of the Python package (its SHA-256 is still checked).
    [Parameter(DontShow)][string]$PythonPackage,
    # For tests: the control page port of a copy that may be running.
    [Parameter(DontShow)][int]$UiPort = 8765,
    # For tests: the D-BOX file whose presence means D-BOX is installed.
    [Parameter(DontShow)][string]$DboxDll = 'C:\ProgramData\D-BOX\Gaming\LiveMotion\LiveMotionConnector\dbxLive64.dll'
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

$Repo = 'poxin13/sc-shaker'
$UserAgent = 'sc-shaker/installer'
$PythonVersion = '3.13.17'
$PythonUrl = 'https://api.nuget.org/v3-flatcontainer/python/3.13.17/python.3.13.17.nupkg'
$PythonSha256 = 'dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5'
$DboxDownload = 'https://www.d-box.com/hubfs/Software-Downloads/HSC_Releases/HSC_1.4.0_setup.exe'
$Utf8NoBom = New-Object System.Text.UTF8Encoding $false
# Everything SC Shaker keeps in its install folder. A folder holding anything
# else is not SC Shaker's alone, and nothing in it may be replaced or removed.
$OwnNames = 'data', 'downloads', 'python', 'python.partial', 'app', 'launch.pyw', 'uninstall.ps1', 'shaker.ico'

# -- messages and failures ----------------------------------------------------

function Say([string]$Text) { Write-Host $Text }

# Stop the install with one line saying what went wrong (the caller adds
# "Run the installer again to retry.").
function Fail([string]$What) {
    $e = New-Object System.Exception $What
    $e.Data['ScShaker'] = $true
    throw $e
}

# The most useful part of an exception's message, on one line.
function Get-Reason($Exception) {
    $text = $Exception.GetBaseException().Message
    return (($text -replace '\s+', ' ').Trim()).TrimEnd('.')
}

# -- files and folders ----------------------------------------------------------

function New-Folder([string]$Path) {
    [void][System.IO.Directory]::CreateDirectory($Path)
}

# Remove a file or folder, retrying for a few seconds while something (a copy
# of SC Shaker that is just closing) still holds it.
function Remove-Tree([string]$Path) {
    for ($try = 1; ; $try++) {
        if (-not (Test-Path -LiteralPath $Path)) { return }
        try {
            Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop
        } catch {
            if ($try -ge 10) {
                Fail "Could not remove $Path ($(Get-Reason $_.Exception)). Quit SC Shaker (its icon in the notification area, then Quit) and close anything using its files."
            }
            Start-Sleep -Milliseconds 500
        }
    }
}

# Rename a folder, retrying for a few seconds like Remove-Tree.
function Rename-Folder([string]$From, [string]$To) {
    for ($try = 1; ; $try++) {
        try {
            [System.IO.Directory]::Move($From, $To)
            return
        } catch {
            if ($try -ge 10) {
                Fail "Could not rename $From to $To ($(Get-Reason $_.Exception)). Quit SC Shaker (its icon in the notification area, then Quit) and close anything using its files."
            }
            Start-Sleep -Milliseconds 500
        }
    }
}

# Write a small text file (UTF-8, no BOM) so it is never seen half written.
function Write-TextFile([string]$Path, [string]$Text) {
    $tmp = "$Path.tmp"
    [System.IO.File]::WriteAllText($tmp, $Text, $Utf8NoBom)
    if (-not (Test-Path -LiteralPath $Path)) {
        [System.IO.File]::Move($tmp, $Path)
        return
    }
    try {
        # [NullString]: PowerShell would pass $null as "" (not a legal path).
        [System.IO.File]::Replace($tmp, $Path, [NullString]::Value)
    } catch {
        [System.IO.File]::Copy($tmp, $Path, $true)      # a drive without ReplaceFile
        [System.IO.File]::Delete($tmp)
    }
}

function Test-Sha256([string]$Path, [string]$Expected) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -eq $Expected
}

# Where a zip entry would land under $Target; refuses anything outside it.
function Get-SafeDestination([string]$Target, [string]$Relative) {
    $dest = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($Target, $Relative.Replace('/', '\')))
    if (-not $dest.StartsWith($Target + '\', [System.StringComparison]::OrdinalIgnoreCase)) {
        Fail "The archive holds a file that would land outside its folder: $Relative."
    }
    return $dest
}

# Unpack the entries of $Zip under $Prefix (a folder inside the zip, '' for
# all of it) into $Target, without the prefix.
function Expand-ZipFolder([string]$Zip, [string]$Prefix, [string]$Target) {
    New-Folder $Target
    $archive = [System.IO.Compression.ZipFile]::OpenRead($Zip)
    try {
        foreach ($entry in $archive.Entries) {
            $name = $entry.FullName.Replace('\', '/')
            if (-not $name.StartsWith($Prefix, [System.StringComparison]::Ordinal)) { continue }
            $relative = $name.Substring($Prefix.Length)
            if (-not $relative -or $relative.EndsWith('/')) { continue }
            $dest = Get-SafeDestination $Target $relative
            New-Folder ([System.IO.Path]::GetDirectoryName($dest))
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $dest, $true)
        }
    } finally {
        $archive.Dispose()
    }
}

# Copy a folder's files into $Target, leaving out git's and Python's own clutter.
function Copy-Tree([string]$From, [string]$Target) {
    $base = (Get-Item -LiteralPath $From).FullName.TrimEnd('\')
    foreach ($file in Get-ChildItem -LiteralPath $base -Recurse -Force -File) {
        $relative = $file.FullName.Substring($base.Length + 1)
        if ($relative -match '(^|\\)(\.git|__pycache__)(\\|$)') { continue }
        $dest = [System.IO.Path]::Combine($Target, $relative)
        New-Folder ([System.IO.Path]::GetDirectoryName($dest))
        [System.IO.File]::Copy($file.FullName, $dest, $true)
    }
}

# -- network ----------------------------------------------------------------------

function New-WebClient {
    $client = New-Object System.Net.WebClient
    $client.Headers['User-Agent'] = $UserAgent
    $client.Encoding = [System.Text.Encoding]::UTF8
    return $client
}

function Get-HttpStatus($Exception) {
    for ($e = $Exception; $e; $e = $e.InnerException) {
        if ($e -is [System.Net.WebException] -and $e.Response) { return [int]$e.Response.StatusCode }
    }
    return 0
}

# Download $Url to $Dest (through a .part file), trying three times.
function Invoke-Download([string]$Url, [string]$Dest, [string]$What) {
    $part = "$Dest.part"
    for ($try = 1; ; $try++) {
        try {
            if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force }
            (New-WebClient).DownloadFile($Url, $part)
            if (Test-Path -LiteralPath $Dest) { Remove-Item -LiteralPath $Dest -Force }
            [System.IO.File]::Move($part, $Dest)
            return
        } catch {
            $status = Get-HttpStatus $_.Exception
            if ($try -ge 3 -or $status -eq 404) {
                Fail "Could not download $What ($(Get-Reason $_.Exception)). Check your internet connection."
            }
            Say '  The download failed; trying again...'
            Start-Sleep -Seconds 3
        }
    }
}

# Ask the copy of SC Shaker that may be running on this computer (its control
# page) something. Returns the parsed JSON answer, or $null if nothing answers.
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

# -- steps ---------------------------------------------------------------------------

function Test-Windows {
    $os = [System.Environment]::OSVersion.Version
    if (-not [System.Environment]::Is64BitOperatingSystem -or $os.Major -lt 10) {
        Fail "SC Shaker needs 64-bit Windows 10 or 11 (this is Windows $os)."
    }
    [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor [System.Net.SecurityProtocolType]::Tls12
    Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
}

function Resolve-Home([string]$Path) {
    if (-not $Path) { $Path = $env:SC_SHAKER_HOME }
    if (-not $Path) {
        $local = $env:LOCALAPPDATA
        if (-not $local) { $local = [System.Environment]::GetFolderPath('LocalApplicationData') }
        $Path = Join-Path $local 'SC Shaker'
    }
    $full = [System.IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path))
    if ($full.Length -gt [System.IO.Path]::GetPathRoot($full).Length) { $full = $full.TrimEnd('\') }
    return $full                            # a drive root keeps its backslash (C:\, not C:)
}

# Refuse a home that is not a folder of SC Shaker's own: a drive, the user
# folder or one above it, or a folder already holding other things. (A folder
# holding only data\, as a git clone leaves it, is fine.)
function Assert-DedicatedHome([string]$HomeDir) {
    if ($HomeDir.TrimEnd('\') -eq [System.IO.Path]::GetPathRoot($HomeDir).TrimEnd('\')) {
        Fail "$HomeDir is a whole drive; SC Shaker needs a folder of its own."
    }
    $userFolder = [System.Environment]::GetFolderPath('UserProfile')
    if ($userFolder) {
        $userFolder = [System.IO.Path]::GetFullPath($userFolder).TrimEnd('\')
        if ($userFolder -eq $HomeDir -or $userFolder.StartsWith($HomeDir + '\', [System.StringComparison]::OrdinalIgnoreCase)) {
            Fail "$HomeDir is your user folder or holds it; SC Shaker needs a folder of its own."
        }
    }
    if (Test-Path -LiteralPath $HomeDir -PathType Leaf) { Fail "$HomeDir is a file; SC Shaker needs a folder of its own." }
    if (-not (Test-Path -LiteralPath $HomeDir)) { return }
    $foreign = @(Get-ChildItem -LiteralPath $HomeDir -Force | Where-Object { $OwnNames -notcontains $_.Name } | ForEach-Object { $_.Name })
    if ($foreign.Count) {
        Fail "$HomeDir already holds things that are not SC Shaker's ($(($foreign | Select-Object -First 3) -join ', ')); install into an empty or new folder."
    }
}

function Get-VersionFromInit([string]$Text, [string]$Where) {
    if ($Text -match '(?m)^__version__\s*=\s*[''"]([^''"]+)[''"]') {
        $version = $Matches[1]
        if ($version -match '^\d+(\.\d+)*$') { return $version }
    }
    Fail "Could not read SC Shaker's version from $Where."
}

# The latest release's version and zip, from GitHub.
function Get-LatestRelease {
    Say 'Looking up the latest SC Shaker release on GitHub...'
    $url = "https://api.github.com/repos/$Repo/releases/latest"
    for ($try = 1; ; $try++) {
        try {
            $client = New-WebClient
            $client.Headers['Accept'] = 'application/vnd.github+json'
            $release = $client.DownloadString($url) | ConvertFrom-Json
            break
        } catch {
            if ((Get-HttpStatus $_.Exception) -eq 404) {
                Fail 'GitHub has no published SC Shaker release yet.'
            }
            if ($try -ge 3) {
                Fail "Could not ask GitHub for the latest release ($(Get-Reason $_.Exception)). Check your internet connection."
            }
            Start-Sleep -Seconds 3
        }
    }
    $tag = [string]$release.tag_name
    if ($tag -notmatch '^v?(\d+(\.\d+)*)$') { Fail "GitHub's latest release has an unexpected name: $tag." }
    return @{ Tag = $tag; Version = $Matches[1]; Zip = "https://github.com/$Repo/archive/refs/tags/$tag.zip" }
}

# Where the code comes from: @{ Kind = zip|folder; Path; Root; Version; Downloaded }.
# A zip may hold the code at its top or in one top folder (GitHub's
# sc-shaker-<version>/); a folder likewise.
function Get-AppSource([string]$HomeDir) {
    if ($Source) {
        $path = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Source)
        if (Test-Path -LiteralPath $path -PathType Container) { return Get-FolderSource $path }
        if (Test-Path -LiteralPath $path -PathType Leaf) { return Get-ZipSource $path $false $null }
        Fail "There is no file or folder at $path."
    }
    $release = Get-LatestRelease
    $downloads = Join-Path $HomeDir 'downloads'
    New-Folder $downloads
    $zip = Join-Path $downloads "sc-shaker-$($release.Tag).zip"
    Say "Downloading SC Shaker $($release.Version)..."
    Invoke-Download $release.Zip $zip "SC Shaker $($release.Version)"
    return Get-ZipSource $zip $true $release.Version
}

function Get-FolderSource([string]$Path) {
    $root = $Path
    if (-not (Test-Path -LiteralPath (Join-Path $root 'shaker\__init__.py') -PathType Leaf)) {
        $inner = @(Get-ChildItem -LiteralPath $Path -Directory -Force |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'shaker\__init__.py') -PathType Leaf })
        if ($inner.Count -ne 1) { Fail "There is no SC Shaker code (shaker\__init__.py) in $Path." }
        $root = $inner[0].FullName
    }
    $init = Join-Path $root 'shaker\__init__.py'
    $version = Get-VersionFromInit ([System.IO.File]::ReadAllText($init)) $init
    Say "Using SC Shaker $version from $root"
    return @{ Kind = 'folder'; Path = $Path; Root = $root; Version = $version; Downloaded = $false }
}

function Get-ZipSource([string]$Path, [bool]$Downloaded, [string]$Version) {
    try {
        $archive = [System.IO.Compression.ZipFile]::OpenRead($Path)
    } catch {
        if ($Downloaded) { Remove-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue }
        Fail "$Path is damaged or incomplete ($(Get-Reason $_.Exception))."
    }
    try {
        $inits = @($archive.Entries | Where-Object {
            $_.FullName.Replace('\', '/') -match '^([^/]+/)?shaker/__init__\.py$' })
        if ($inits.Count -ne 1) { Fail "There is no SC Shaker code (shaker/__init__.py) in $Path." }
        $name = $inits[0].FullName.Replace('\', '/')
        $root = $name.Substring(0, $name.Length - 'shaker/__init__.py'.Length)
        $reader = New-Object System.IO.StreamReader $inits[0].Open()
        try { $text = $reader.ReadToEnd() } finally { $reader.Dispose() }
    } finally {
        $archive.Dispose()
    }
    $found = Get-VersionFromInit $text "$Path ($name)"
    if (-not $Version) {
        Say "Using SC Shaker $found from $Path"
        $Version = $found
    } elseif ($found -ne $Version) {
        # The release is mislabelled: installing it as $Version would make the
        # app offer the same update again and again.
        if ($Downloaded) { Remove-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue }
        Fail "GitHub's latest release is version $Version, but its code says $found (shaker/__init__.py), so it was not installed. Please report this at https://github.com/$Repo/issues."
    }
    return @{ Kind = 'zip'; Path = $Path; Root = $root; Version = $Version; Downloaded = $Downloaded }
}

# A copy that is running holds its files open; ask it to quit before replacing
# them. Never while the game is connected: the game would lose its effects
# until it next sets up D-BOX.
function Stop-RunningShaker {
    if (-not (Test-ShakerRunning)) { return }
    $state = Invoke-Shaker 'GET' '/api/state'
    if (-not ($state -and $state.game -and $state.game.PSObject.Properties['connected'])) {
        Fail 'SC Shaker is running but did not say whether Star Citizen is connected to it. Quit SC Shaker from its icon in the notification area.'
    }
    if ($state.game.connected) {
        Fail 'Star Citizen is connected to SC Shaker right now. Close the game first.'
    }
    Say 'Closing the running SC Shaker so its files can be replaced...'
    [void](Invoke-Shaker 'POST' '/api/quit')
    $deadline = (Get-Date).AddSeconds(10)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
        if (-not (Test-ShakerRunning)) {
            Start-Sleep -Seconds 1          # let the process finish exiting
            return
        }
    }
    Fail 'SC Shaker did not close. Quit it from its icon in the notification area.'
}

# Run a console program in this window and return its exit code. It writes to
# the window itself (PowerShell would re-decode its output in the console's
# code page and garble names with accents).
function Invoke-Program([string]$Exe, [string[]]$Arguments) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $Exe
    $info.Arguments = ($Arguments | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
    $info.UseShellExecute = $false
    $process = [System.Diagnostics.Process]::Start($info)
    $process.WaitForExit()
    return $process.ExitCode
}

function Get-PythonVersion([string]$Exe) {
    if (-not (Test-Path -LiteralPath $Exe -PathType Leaf)) { return '' }
    $ErrorActionPreference = 'Continue'
    try {
        $out = (& $Exe -E -s -V 2>&1 | Out-String)
    } catch {
        return ''
    }
    if ($out -match 'Python (\d+\.\d+\.\d+)') { return $Matches[1] }
    return ''
}

# The private Python: NuGet's official CPython package, whose tools\ folder is
# a complete Python with pip. Returns the path of python.exe.
function Install-Python([string]$HomeDir) {
    $dir = Join-Path $HomeDir 'python'
    $exe = Join-Path $dir 'python.exe'
    if ((Get-PythonVersion $exe) -eq $PythonVersion) {
        Say "Python $PythonVersion is already installed."
        return $exe
    }
    if ($PythonPackage) {
        $package = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($PythonPackage)
        if (-not (Test-Path -LiteralPath $package -PathType Leaf)) { Fail "There is no Python package at $package." }
    } else {
        $downloads = Join-Path $HomeDir 'downloads'
        New-Folder $downloads
        $package = Join-Path $downloads "python.$PythonVersion.nupkg"
        if (-not (Test-Sha256 $package $PythonSha256)) {
            Say "Downloading Python $PythonVersion (15 MB)..."
            Invoke-Download $PythonUrl $package "Python $PythonVersion"
        }
    }
    Say 'Checking the Python download...'
    if (-not (Test-Sha256 $package $PythonSha256)) {
        if (-not $PythonPackage) { Remove-Item -LiteralPath $package -Force }
        Fail "The Python download is damaged: its SHA-256 is not the expected $PythonSha256."
    }
    Say "Unpacking Python $PythonVersion..."
    $partial = "$dir.partial"
    Remove-Tree $partial
    try {
        Expand-ZipFolder $package 'tools/' $partial
    } catch {
        if ($_.Exception.Data['ScShaker']) { throw }
        Fail "Could not unpack Python ($(Get-Reason $_.Exception))."
    }
    Remove-Tree $dir
    Rename-Folder $partial $dir
    if ((Get-PythonVersion $exe) -ne $PythonVersion) { Fail "The private Python at $exe does not start." }
    if (-not $PythonPackage) { Remove-Item -LiteralPath $package -Force }
    return $exe
}

# Unpack the code into app\<version>.partial, install its packages, then make
# it app\<version> and, last, the current version.
function Install-App([string]$HomeDir, $Src, [string]$Python) {
    $app = Join-Path $HomeDir 'app'
    $version = $Src.Version
    $final = Join-Path $app $version
    $partial = "$final.partial"
    Say "Unpacking SC Shaker $version..."
    Remove-Tree $partial
    try {
        if ($Src.Kind -eq 'zip') { Expand-ZipFolder $Src.Path $Src.Root $partial }
        else { Copy-Tree $Src.Root $partial }
    } catch {
        if ($_.Exception.Data['ScShaker']) { throw }
        Fail "Could not unpack SC Shaker from $($Src.Path) ($(Get-Reason $_.Exception))."
    }
    foreach ($needed in 'shaker\requirements.txt', 'installer\launch.pyw', 'installer\uninstall.ps1', 'shaker\static\shaker.ico') {
        if (-not (Test-Path -LiteralPath (Join-Path $partial $needed) -PathType Leaf)) {
            Fail "$($Src.Path) is not a complete SC Shaker: $needed is missing."
        }
    }

    Say 'Installing the Python packages SC Shaker needs (this takes a minute or two)...'
    # -E -s and --isolated: ignore PYTHON* and PIP_* variables, pip settings
    # and user site-packages that another Python on this computer may have set.
    # -X utf8: output that is redirected can carry any user name.
    $pipArgs = @('-E', '-s', '-X', 'utf8', '-m', 'pip', 'install', '--isolated', '--no-input',
        '--disable-pip-version-check', '--no-warn-script-location', '--retries', '10',
        '--timeout', '30', '-r', (Join-Path $partial 'shaker\requirements.txt'))
    $code = Invoke-Program $Python $pipArgs
    if ($code -ne 0) {
        Remove-Tree $partial
        Fail "Could not install the Python packages SC Shaker needs (pip exit code $code). Check your internet connection."
    }

    $currentFile = Join-Path $app 'current.txt'
    $previous = ''
    if (Test-Path -LiteralPath $currentFile -PathType Leaf) {
        $previous = ([System.IO.File]::ReadAllText($currentFile)).Trim()
    }
    # A folder of the same version (a repair) is set aside, not deleted, and
    # put back if anything below fails, so the current version always works.
    $aside = "$final.old"
    $setAside = $false
    $placed = $false
    try {
        Remove-Tree $aside
        if (Test-Path -LiteralPath $final) {
            Rename-Folder $final $aside
            $setAside = $true
        }
        Rename-Folder $partial $final
        $placed = $true
        [System.IO.File]::Copy((Join-Path $final 'installer\launch.pyw'), (Join-Path $HomeDir 'launch.pyw'), $true)
        [System.IO.File]::Copy((Join-Path $final 'installer\uninstall.ps1'), (Join-Path $HomeDir 'uninstall.ps1'), $true)
        [System.IO.File]::Copy((Join-Path $final 'shaker\static\shaker.ico'), (Join-Path $HomeDir 'shaker.ico'), $true)
        Write-TextFile $currentFile $version
    } catch {
        $failure = $_
        Restore-AppFolder $final $aside $partial $setAside $placed
        throw $failure
    }
    Remove-Tree $aside

    # On an upgrade keep the version that was current (for going back) and,
    # like the in-app updater, remove older ones. A repair keeps every version.
    # Leftovers of broken installs go either way.
    foreach ($old in Get-ChildItem -LiteralPath $app -Directory -Force) {
        if ($old.Name -eq $version) { continue }
        $leftover = $old.Name -like '*.partial' -or $old.Name -like '*.old'
        $older = $previous -and $previous -ne $version -and $old.Name -ne $previous
        if ($leftover -or $older) { Remove-Tree $old.FullName }
    }
}

# Undo a half-done switch: the new folder gone, the one this run set aside back
# in place. Best effort; the failure that led here is what gets reported.
function Restore-AppFolder([string]$Final, [string]$Aside, [string]$Partial, [bool]$SetAside, [bool]$Placed) {
    try {
        if ($Placed) { Remove-Item -LiteralPath $Final -Recurse -Force -ErrorAction Stop }
        if ($SetAside) { [System.IO.Directory]::Move($Aside, $Final) }
        if (Test-Path -LiteralPath $Partial) { Remove-Item -LiteralPath $Partial -Recurse -Force -ErrorAction Stop }
    } catch {
    }
}

function New-Shortcut([string]$Path, [string]$Target, [string]$Arguments, [string]$WorkDir, [string]$Icon, [string]$Description) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($Path)
    $link.TargetPath = $Target
    $link.Arguments = $Arguments
    $link.WorkingDirectory = $WorkDir
    $link.IconLocation = $Icon
    $link.Description = $Description
    $link.Save()
}

# The private pythonw.exe's arguments for starting the launcher. -E -s: no
# PYTHON* variables or user site-packages that another Python on this computer
# may have set. (launch.pyw puts the current version's folder on sys.path.)
function Get-LaunchArguments([string]$HomeDir) {
    return '-E -s "' + (Join-Path $HomeDir 'launch.pyw') + '"'
}

# "SC Shaker" on the Desktop and in the Start Menu, and "Uninstall SC Shaker"
# beside it in the Start Menu.
function New-ShortcutFiles([string]$HomeDir, [string]$Desktop, [string]$Programs) {
    $pythonw = Join-Path $HomeDir 'python\pythonw.exe'
    $launch = Get-LaunchArguments $HomeDir
    $icon = Join-Path $HomeDir 'shaker.ico'
    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $uninstall = '-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $HomeDir 'uninstall.ps1') + '"'
    $start = 'Start SC Shaker, or open its control page if it is already running'
    $menu = Join-Path $Programs 'SC Shaker'
    New-Folder $Desktop
    New-Folder $menu
    New-Shortcut (Join-Path $Desktop 'SC Shaker.lnk') $pythonw $launch $HomeDir $icon $start
    New-Shortcut (Join-Path $menu 'SC Shaker.lnk') $pythonw $launch $HomeDir $icon $start
    New-Shortcut (Join-Path $menu 'Uninstall SC Shaker.lnk') $powershell $uninstall $HomeDir $icon 'Uninstall SC Shaker'
}

# The per-user Apps & features entry's text values.
function Get-UninstallEntry([string]$HomeDir, [string]$Version) {
    return [ordered]@{
        DisplayName = 'SC Shaker'
        DisplayVersion = $Version
        DisplayIcon = Join-Path $HomeDir 'shaker.ico'
        InstallLocation = $HomeDir
        UninstallString = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $HomeDir 'uninstall.ps1') + '"'
        URLInfoAbout = 'https://github.com/poxin13/sc-shaker'
    }
}

function Register-Uninstall([string]$HomeDir, [string]$Version) {
    $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\SCShaker'
    [void](New-Item -Path $key -Force)
    $values = Get-UninstallEntry $HomeDir $Version
    foreach ($name in $values.Keys) {
        [void](New-ItemProperty -LiteralPath $key -Name $name -Value $values[$name] -PropertyType String -Force)
    }
    foreach ($name in 'NoModify', 'NoRepair') {
        [void](New-ItemProperty -LiteralPath $key -Name $name -Value 1 -PropertyType DWord -Force)
    }
}

function Install-Shortcuts([string]$HomeDir, [string]$Version) {
    if ($NoShortcuts) {
        Say 'Making no shortcuts and no Apps & features entry (-NoShortcuts).'
        return
    }
    Say 'Making the shortcuts (Desktop and Start Menu) and the Apps & features entry...'
    New-ShortcutFiles $HomeDir ([System.Environment]::GetFolderPath('Desktop')) ([System.Environment]::GetFolderPath('Programs'))
    Register-Uninstall $HomeDir $Version
}

function Test-Dbox {
    if (Test-Path -LiteralPath $DboxDll -PathType Leaf) { return }
    Say ''
    Say 'D-BOX HaptiSync Center is not installed. SC Shaker needs it: the game sends its effects through D-BOX''s connector.'
    if ($NoStart) {
        Say "Download and install it from $DboxDownload"
        return
    }
    Say 'Opening the download of D-BOX HaptiSync Center 1.4.0. Install it; SC Shaker''s page shows when it is found.'
    try {
        Start-Process -FilePath $DboxDownload
    } catch {
        Say "Could not open the browser. Download it from $DboxDownload"
    }
}

# ProcessStartInfo rather than Start-Process, whose -WorkingDirectory treats
# [ and ] in a path as wildcards. Shell-executed, so it inherits no handles.
function Start-Shaker([string]$HomeDir) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = Join-Path $HomeDir 'python\pythonw.exe'
    $info.Arguments = (Get-LaunchArguments $HomeDir) + ' --open'
    $info.WorkingDirectory = $HomeDir
    $info.UseShellExecute = $true
    [void][System.Diagnostics.Process]::Start($info)
}

function Install-SCShaker {
    $ErrorActionPreference = 'Stop'
    Say 'SC Shaker installer'
    Test-Windows
    $homeDir = Resolve-Home $InstallHome
    Say "Installing into $homeDir"
    Assert-DedicatedHome $homeDir
    New-Folder $homeDir
    $src = Get-AppSource $homeDir
    Stop-RunningShaker
    $python = Install-Python $homeDir
    Install-App $homeDir $src $python
    if ($src.Downloaded) { Remove-Item -LiteralPath $src.Path -Force -ErrorAction SilentlyContinue }
    $downloads = Join-Path $homeDir 'downloads'
    if ((Test-Path -LiteralPath $downloads) -and -not (Get-ChildItem -LiteralPath $downloads -Force)) {
        Remove-Item -LiteralPath $downloads -Force
    }
    Install-Shortcuts $homeDir $src.Version
    Test-Dbox
    Say ''
    Say "SC Shaker $($src.Version) is installed in $homeDir"
    if ($NoStart) { return }
    Say 'Starting SC Shaker. Its page opens in your browser; the checklist at the top shows anything left to set up.'
    Start-Shaker $homeDir
}

# Dot-sourced (the tests), only define the functions.
if ($MyInvocation.InvocationName -eq '.') { return }
$exitCode = 0
try {
    Install-SCShaker
} catch {
    $e = $_.Exception
    if ($e.Data['ScShaker']) { $what = $e.Message } else { $what = "Something went wrong: $(Get-Reason $e)." }
    Write-Host ''
    Write-Host "$what Run the installer again to retry." -ForegroundColor Red
    $exitCode = 1
}
# Run as a file (the .bat, or powershell -File): report through the exit code.
# Pasted into a PowerShell window (irm ... | iex): leave the window open.
if ($PSCommandPath) { exit $exitCode }
