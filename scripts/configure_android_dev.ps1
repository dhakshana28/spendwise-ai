# SpendWise AI - Physical Android USB/LAN Dev Helper
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
if (-not (Test-Path $adb)) {
    Write-Error "adb.exe not found at $adb"
    exit 1
}

Write-Host "Checking attached Android devices..." -ForegroundColor Cyan
& $adb devices -l

$lan = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
    Select-Object -First 1 -ExpandProperty IPAddress

Write-Host "`nOption A (USB debugging with ADB reverse):" -ForegroundColor Green
& $adb reverse tcp:8000 tcp:8000
Write-Host "  flutter run --dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1"

Write-Host "`nOption B (Same Wi-Fi LAN - never use 10.0.2.2 on physical phones):" -ForegroundColor Green
Write-Host "  flutter run --dart-define=API_BASE_URL=http://${lan}:8000/api/v1"
