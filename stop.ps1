<#
.SYNOPSIS
    Stops the SnapShare LocalStack container without deleting project files or Terraform state.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

Write-Host "Stopping SnapShare LocalStack container..." -ForegroundColor Cyan
Push-Location $PSScriptRoot
try {
    docker compose stop
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to stop LocalStack."
    }
} finally {
    Pop-Location
}

Write-Host "[OK] LocalStack stopped. Project files and Terraform state were preserved." -ForegroundColor Green
Write-Host "Note: LocalStack Hobby edition does not persist emulated AWS resources across restarts." -ForegroundColor Yellow
Write-Host "Run .\start.ps1 to bring everything back up." -ForegroundColor Yellow
