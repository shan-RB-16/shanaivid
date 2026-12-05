
$ports = @(8000, 5173, 8188, 11434)

foreach ($port in $ports) {
    $connections = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue

    foreach ($connection in $connections) {
        Write-Host "Stopping service on port $port..."
        Stop-Process -Id $connection.OwningProcess -Force -ErrorAction SilentlyContinue
    }
}

Write-Host "ShanSpace services stopped." -ForegroundColor Green
