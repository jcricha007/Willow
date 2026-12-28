#requires -Version 7.4
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$ValinorRoot,
    [Parameter(Mandatory)][string]$Python,
    [Parameter(Mandatory)][string]$Output,
    [string]$Dotnet = 'dotnet',
    [string]$Source
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$hostRoot = (Resolve-Path -LiteralPath $ValinorRoot).Path
$repo = (Resolve-Path -LiteralPath "$PSScriptRoot/../..").Path
$pythonPath = (Resolve-Path -LiteralPath $Python).Path
if ([IO.Path]::GetFileName($pythonPath) -ne 'python.exe' -or $pythonPath.StartsWith('\\')) {
    throw 'Choose a local python.exe with WILLOW dependencies.'
}
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
if (Test-Path -LiteralPath $target) { throw 'Use an unused staging directory.' }
foreach ($checkout in $repo, $hostRoot) {
    if ($target.StartsWith($checkout + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Stage outside the application and host checkouts.'
    }
}
$tracked = git -C $repo ls-files -- LICENSE propulsion/willow/willow_cad integration/valinor/view integration/valinor/linked.py
if ($LASTEXITCODE -or !$tracked) { throw 'Cannot read the WILLOW checkout.' }
$publish = @('publish', "$PSScriptRoot/WillowBridge.csproj", '-c', 'Release', '--no-self-contained',
             "-p:ValinorRoot=$hostRoot", '-p:UseSharedCompilation=false', '-p:DebugType=None', '-o', $target)
if ($Source) { $publish += @('--source', (Resolve-Path -LiteralPath $Source).Path) }
& $Dotnet @publish
if ($LASTEXITCODE) { throw 'Cannot publish the WILLOW bridge.' }
foreach ($file in $tracked) {
    if ($file -notmatch '^(LICENSE|propulsion/willow/willow_cad/([a-z_]+\.py|assets/willow\.png)|integration/valinor/(linked\.py|view/[a-z]+\.(css|html|js)))$') {
        throw "Unexpected package input $file"
    }
    $sourceFile = Get-Item -LiteralPath (Join-Path $repo $file) -Force
    if ($sourceFile.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Linked input $file" }
    $rel = $file -replace '^(propulsion/willow/|integration/valinor/)', ''
    $dest = Join-Path $target $rel
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest))
    [IO.File]::Copy($sourceFile.FullName, $dest)
}
foreach ($item in 'view/index.html','view/review.js','view/review.css','willow_cad/assets/willow.png','linked.py') {
    if (!(Test-Path -LiteralPath "$target/$item" -PathType Leaf)) { throw "Missing $item" }
}
$binding = @{Path=$pythonPath; Sha256=(Get-FileHash -LiteralPath $pythonPath).Hash.ToLowerInvariant()}
[IO.File]::WriteAllText("$target/python.json", ($binding | ConvertTo-Json -Compress))
& "$target/WillowBridge.exe" --probe
if ($LASTEXITCODE) { throw 'WILLOW probe failed. Check the .NET runtime, Python, Tk, CadQuery and Numba.' }
