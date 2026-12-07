# Installs the Android SDK parts build.ps1 needs (no Android Studio required).
# Needs: a JDK 17+ (JAVA_HOME or <repo>\.tools\jdk-*) and Android command-line tools unpacked to
# <repo>\.tools\android-sdk\cmdline-tools\latest (or ANDROID_HOME\cmdline-tools\latest).
# If Google's tool shows the Android SDK license, read it and answer yourself.
. "$PSScriptRoot\find-jdk.ps1"   # sets JAVA_HOME and $sdk
$bin = "$sdk\cmdline-tools\latest\bin"
$packages = 'build-tools/36.1.0', 'platforms/android-36', 'platform-tools'
if (Test-Path "$bin\android.exe") {
    # New Android CLI (cmdline-tools 24+)
    & "$bin\android.exe" --sdk=$sdk sdk install @packages
} elseif (Test-Path "$bin\sdkmanager.bat") {
    # Older sdkmanager: package names use ';' — passed through cmd, so quote each one
    & "$bin\sdkmanager.bat" "--sdk_root=$sdk" --licenses
    & "$bin\sdkmanager.bat" "--sdk_root=$sdk" '"build-tools;36.1.0"' '"platforms;android-36"' 'platform-tools'
} else {
    throw "Нет Android command-line tools в $sdk\cmdline-tools\latest"
}
if (Test-Path "$sdk\platforms\android-36\android.jar") {
    Write-Host "Готово. Теперь можно собирать: .\android\build.ps1" -ForegroundColor Green
} else {
    Write-Host "Платформа android-36 не установилась — посмотрите сообщения выше." -ForegroundColor Red
}
