# Finds the build tools. Dot-source it. Sets:
#   JAVA_HOME (+PATH): JAVA_HOME if valid, else <repo>\.tools\jdk-*, else Android Studio's JBR
#   $sdk: ANDROID_HOME, else <repo>\.tools\android-sdk, else %LOCALAPPDATA%\Android\Sdk
$repoTools = Join-Path (Split-Path $PSScriptRoot -Parent) '.tools'
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME }
       elseif (Test-Path -LiteralPath (Join-Path $repoTools 'android-sdk')) { Join-Path $repoTools 'android-sdk' }
       else { "$env:LOCALAPPDATA\Android\Sdk" }

$found = $null
$candidates = New-Object System.Collections.Generic.List[string]
if ($env:JAVA_HOME) { $candidates.Add($env:JAVA_HOME) }
if (Test-Path -LiteralPath $repoTools) {
    foreach ($d in (Get-ChildItem -LiteralPath $repoTools -Directory | Where-Object { $_.Name -like 'jdk-*' } | Sort-Object Name -Descending)) {
        $candidates.Add($d.FullName)
    }
}
$candidates.Add('C:\Program Files\Android\Android Studio\jbr')
foreach ($c in $candidates) {
    if (Test-Path -LiteralPath (Join-Path $c 'bin\javac.exe')) { $found = $c; break }
}
if (-not $found) { throw "Не найден JDK 17+. Проверено: $($candidates -join '; ')" }
$env:JAVA_HOME = $found
$env:PATH = "$found\bin;$env:PATH"
