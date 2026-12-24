<#
Install Grabbit for the current user and register it with the browsers. No administrator needed.

    powershell -ExecutionPolicy Bypass -File install_windows.ps1 [-ExtensionId ID[,ID...]]

Run it from the unzipped release, or from a checkout after building there. Running it again
upgrades. Downloads, the job list and settings are not touched.

The Chrome extension in the chrome-extension folder always has the same ID and is allowed
already. -ExtensionId allows more, for an extension that was loaded from somewhere else.
#>
param([string[]]$ExtensionId = @())

$ErrorActionPreference = "Stop"
$ChromeId = "pfjkjiofebbihjobolidpbeombgkfgpn" # the key in build_extension.py
$FirefoxId = "grabbit-6e104b886eaf@grabbit.local"
$HostName = "com.grabbit.host"

# -File hands "a,b" over as one string, so split here.
$ids = @(@($ChromeId) + @($ExtensionId -split "[,\s]+" | Where-Object { $_ }) | Select-Object -Unique)
foreach ($id in $ids) {
    if ($id -cnotmatch "^[a-p]{32}$") { throw "Not a Chrome extension ID (32 letters a-p): $id" }
}

if (Test-Path -LiteralPath "$PSScriptRoot\app\Grabbit.exe") { # the unzipped release
    $build = "$PSScriptRoot\app"
    $chrome = "$PSScriptRoot\chrome-extension"
    $firefox = "$PSScriptRoot\extension"
} else { # a checkout
    $build = "$PSScriptRoot\..\dist\Grabbit"
    $chrome = "$PSScriptRoot\..\dist\chrome-extension"
    $firefox = "$PSScriptRoot\..\extension"
}
foreach ($needed in "$build\Grabbit.exe", "$build\grabbit-host.exe", "$chrome\manifest.json", "$firefox\manifest.json") {
    if (-not (Test-Path -LiteralPath $needed)) { throw "Missing $needed. See README.md, 'Windows'." }
}

$root = Join-Path $env:LOCALAPPDATA "Grabbit"
$app = Join-Path $root "app"
$running = Get-Process Grabbit, grabbit-host -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith("$app\", [StringComparison]::OrdinalIgnoreCase) }
if ($running) { throw "Grabbit is running. Quit it (tray icon, Quit) and run this again." }

# Copy beside the old version first, so that a failed copy leaves it working.
function Update-Folder($Source, $Target) {
    foreach ($leftover in "$Target.new", "$Target.old") {
        if (Test-Path -LiteralPath $leftover) { Remove-Item -LiteralPath $leftover -Recurse -Force }
    }
    Copy-Item -LiteralPath $Source -Destination "$Target.new" -Recurse
    if (Test-Path -LiteralPath $Target) { Rename-Item -LiteralPath $Target -NewName "$(Split-Path -Leaf $Target).old" }
    Rename-Item -LiteralPath "$Target.new" -NewName (Split-Path -Leaf $Target)
    if (Test-Path -LiteralPath "$Target.old") { Remove-Item -LiteralPath "$Target.old" -Recurse -Force }
}

New-Item -ItemType Directory -Force -Path $root, "$root\native", "$root\tools" | Out-Null
Update-Folder $build $app
Update-Folder $chrome "$root\chrome-extension"
Update-Folder $firefox "$root\extension"
foreach ($extra in "$root\extension\tests", "$root\extension\package.json") {
    if (Test-Path -LiteralPath $extra) { Remove-Item -LiteralPath $extra -Recurse -Force }
}

$origins = @($ids | ForEach-Object { "chrome-extension://$_/" })

# WriteAllText writes UTF-8 without a byte order mark, which the browsers insist on.
function Write-Manifest($File, $Key, $Allowed) {
    $manifest = [ordered]@{
        name        = $HostName
        description = "Grabbit download manager"
        path        = "$app\grabbit-host.exe"
        type        = "stdio"
        $Key        = @($Allowed)
    }
    [IO.File]::WriteAllText($File, (ConvertTo-Json $manifest))
}
Write-Manifest "$root\native\chrome.json" "allowed_origins" $origins
Write-Manifest "$root\native\firefox.json" "allowed_extensions" @($FirefoxId)
# the host checks its caller against this too
[IO.File]::WriteAllText("$app\allowed-origins.txt", (($origins + $FirefoxId) -join " "))

$browsers = [ordered]@{
    "Mozilla"                     = "firefox.json"
    "Google\Chrome"               = "chrome.json"
    "Chromium"                    = "chrome.json"
    "Microsoft\Edge"              = "chrome.json"
    "BraveSoftware\Brave-Browser" = "chrome.json"
}
foreach ($browser in $browsers.Keys) {
    $key = "HKCU:\Software\$browser\NativeMessagingHosts\$HostName"
    New-Item -Path $key -Value "$root\native\$($browsers[$browser])" -Force | Out-Null
}

$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut(
    (Join-Path ([Environment]::GetFolderPath("Programs")) "Grabbit.lnk"))
$shortcut.TargetPath = "$app\Grabbit.exe"
$shortcut.WorkingDirectory = $app
$shortcut.Description = "Download manager with video detection"
$shortcut.Save()

# "Installed apps" in Windows lists what the setup program installed; keep its version current.
$listed = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Grabbit"
if (Test-Path $listed) {
    $version = (Get-Content -Raw -LiteralPath "$root\extension\manifest.json" | ConvertFrom-Json).version
    Set-ItemProperty $listed DisplayVersion $version
}

Write-Host "Installed Grabbit. Start it from the Start menu."
Write-Host "Chrome, Edge, Brave: load unpacked $root\chrome-extension"
Write-Host "Firefox: load $root\extension\manifest.json as a temporary add-on"
Write-Host "Chrome extension IDs allowed: $($ids -join ' ')"
