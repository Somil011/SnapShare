<#
.SYNOPSIS
    End-to-end local smoke test against the deployed LocalStack API Gateway, Lambda, and S3.
.DESCRIPTION
    1. Generates a synthetic JPEG image with Pillow (or uses car.jpg if present).
    2. Uploads it via POST /upload and captures the session cookie.
    3. Downloads original and thumbnail WITH the same session cookie.
    4. Verifies original bytes match and thumbnail fits within 300x300.
    5. Verifies access WITHOUT cookie is denied (401).
    6. Verifies access WITH a different session cookie is denied (404).
    7. Verifies S3 Public Access Block settings and anonymous direct S3 access.
#>
[CmdletBinding()]
param(
    [string]$ImagePath = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$InfraDir = Join-Path $RepoRoot "infrastructure"

Push-Location $InfraDir
try {
    $ApiBaseUrl = (terraform output -raw api_gateway_url).Trim()
    $BucketName = (terraform output -raw bucket_name).Trim()
} finally {
    Pop-Location
}

Write-Host "=== SnapShare End-to-End Smoke Test ===" -ForegroundColor Cyan
Write-Host "API Base URL: $ApiBaseUrl"
Write-Host "S3 Bucket   : $BucketName"

$env:SNAPSHARE_API_URL = $ApiBaseUrl
$env:SNAPSHARE_BUCKET_NAME = $BucketName
if ($ImagePath) {
    $env:SNAPSHARE_TEST_IMAGE = $ImagePath
}

python -m pytest (Join-Path $RepoRoot "tests\test_integration.py") -v -s
if ($LASTEXITCODE -ne 0) {
    throw "Smoke test failed."
}

Write-Host "[OK] End-to-end smoke test passed!" -ForegroundColor Green
