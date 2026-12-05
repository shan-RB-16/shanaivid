# Usage (PowerShell):   .\diagnose_c_drive.ps1 before     ... run ONE stage ...     .\diagnose_c_drive.ps1 after
# Compares C: free space and the size of the usual suspects, so you see exactly what grew.
param([string]$Label = "snapshot")
$out = "$env:USERPROFILE\ss_diag_$Label.json"
$paths = @("$env:LOCALAPPDATA\Temp","$env:LOCALAPPDATA","$env:APPDATA","$env:USERPROFILE\.cache","$env:USERPROFILE\.ollama","$env:LOCALAPPDATA\Programs\Ollama","$env:USERPROFILE\miniconda3","C:\Windows\Temp","C:\ProgramData")
$sizes = @{}
foreach ($p in $paths) { if (Test-Path $p) { $sizes[$p] = [math]::Round(((Get-ChildItem $p -Recurse -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum)/1GB,2) } }
$c = Get-PSDrive C
$pf = Get-CimInstance Win32_PageFileUsage | Select-Object Name,AllocatedBaseSize,CurrentUsage,PeakUsage
$mem = Get-CimInstance Win32_OperatingSystem
$data = [ordered]@{ label=$Label; c_free_gb=[math]::Round($c.Free/1GB,2); pagefile=$pf; hiberfil_gb=$(if(Test-Path C:\hiberfil.sys){[math]::Round((Get-Item C:\hiberfil.sys -Force).Length/1GB,2)}else{0}); pagefile_sys_gb=$(if(Test-Path C:\pagefile.sys){[math]::Round((Get-Item C:\pagefile.sys -Force).Length/1GB,2)}else{0}); free_ram_gb=[math]::Round($mem.FreePhysicalMemory/1MB,2); free_virtual_gb=[math]::Round($mem.FreeVirtualMemory/1MB,2); folders=$sizes }
$data | ConvertTo-Json -Depth 4 | Tee-Object $out
if ($Label -eq "after" -and (Test-Path "$env:USERPROFILE\ss_diag_before.json")) {
  $b = Get-Content "$env:USERPROFILE\ss_diag_before.json" | ConvertFrom-Json
  Write-Host "`nC: free changed by" ([math]::Round($data.c_free_gb - $b.c_free_gb,2)) "GB"
  foreach ($p in $sizes.Keys) { $d = [math]::Round($sizes[$p] - $b.folders.$p,2); if ([math]::Abs($d) -ge 0.05) { Write-Host ("{0,8} GB  {1}" -f $d,$p) } }
}
