param(
    [string]$GameDir = "F:\KK\KKGAME",
    [string]$OutDll = "$PSScriptRoot\bin\KK_MayaExporter.dll"
)

$ErrorActionPreference = "Stop"
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$managed = Join-Path $GameDir "Koikatu_Data\Managed"
$bepCore = Join-Path $GameDir "BepInEx\core"
$src = Join-Path $PSScriptRoot "KK_MayaExporterPlugin.cs"

$outDir = Split-Path -Parent $OutDll
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }

& $csc /noconfig /nostdlib /target:library /optimize+ `
    "/out:$OutDll" `
    "/reference:$managed\mscorlib.dll" `
    "/reference:$managed\System.dll" `
    "/reference:$managed\System.Core.dll" `
    "/reference:$managed\UnityEngine.dll" `
    "/reference:$managed\UnityEngine.UI.dll" `
    "/reference:$managed\Assembly-CSharp.dll" `
    "/reference:$managed\Assembly-CSharp-firstpass.dll" `
    "/reference:$bepCore\BepInEx.dll" `
    "$src"

if ($LASTEXITCODE -ne 0) {
    throw "Compilation failed with exit code $LASTEXITCODE"
}

Write-Host "Build succeeded: $OutDll" -ForegroundColor Green
Get-Item $OutDll | Select-Object FullName, Length, LastWriteTime
