[CmdletBinding()]param()
$ErrorActionPreference='Stop'
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
foreach($fixtureName in @('FakeUninstaller','InstalledFixture')) {
    $sourcePath=Join-Path $PSScriptRoot ("fixtures\{0}.cs" -f $fixtureName)
    $outputPath=Join-Path $PSScriptRoot ("fixtures\{0}.exe" -f $fixtureName)
    & $compiler /nologo /target:exe /platform:x64 /optimize+ /codepage:65001 "/out:$outputPath" $sourcePath
    if($LASTEXITCODE -ne 0){throw "Fixture compilation failed: $fixtureName"}
}
