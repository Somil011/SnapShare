<#
.SYNOPSIS
    One-command startup for SnapShare on LocalStack (Windows PowerShell 5.1).
.DESCRIPTION
    Starts LocalStack via Docker Compose, builds the Lambda ZIP package,
    runs Terraform against LocalStack, verifies health, and prints endpoints.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$Stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
$RepoRoot = $PSScriptRoot
$InfraDir = Join-Path $RepoRoot "infrastructure"
$EnvFile  = Join-Path $RepoRoot ".env"
$SecretFile = Join-Path $RepoRoot ".local_session_secret"

function Assert-Command {
    param([string]$Name, [string]$Hint)
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required tool '$Name' was not found. $Hint"
    }
}

Write-Host "=== SnapShare Local Startup ===" -ForegroundColor Cyan

# 1. Check required dependencies
Assert-Command -Name "docker" -Hint "Install Docker Desktop and enable WSL2."
Assert-Command -Name "terraform" -Hint "Install Terraform >= 1.5.0."
Assert-Command -Name "python" -Hint "Install Python 3.11+."

# 2. Verify Docker daemon is running
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker is not running. Start Docker Desktop and try again."
}

# 3. Verify .env exists and has LOCALSTACK_AUTH_TOKEN (without printing secret)
if (-not (Test-Path $EnvFile)) {
    throw "Missing .env file. Copy .env.example to .env and add your LOCALSTACK_AUTH_TOKEN."
}
$HasToken = $false
foreach ($line in Get-Content $EnvFile) {
    if ($line -match '^\s*LOCALSTACK_AUTH_TOKEN\s*=\s*(.+)\s*$') {
        $val = $Matches[1].Trim()
        if ($val -and $val -ne "your_localstack_auth_token_here") {
            $HasToken = $true
        }
    }
}
if (-not $HasToken) {
    throw "LOCALSTACK_AUTH_TOKEN is missing or still a placeholder in .env."
}
Write-Host "[OK] Prerequisites and .env configuration verified." -ForegroundColor Green

# 4. Start LocalStack via Docker Compose
Write-Host "Starting LocalStack..." -ForegroundColor Cyan
Push-Location $RepoRoot
try {
    docker compose up -d
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to start LocalStack with docker compose."
    }
} finally {
    Pop-Location
}

# 5. Wait for LocalStack readiness (bounded timeout: 90s)
$HealthUrl = "http://localhost:4566/_localstack/health"
$Ready = $false
$Deadline = (Get-Date).AddSeconds(90)
while ((Get-Date) -lt $Deadline) {
    try {
        $resp = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 3
        if ($resp.services.s3 -and $resp.services.lambda -and $resp.services.apigateway) {
            $Ready = $true
            break
        }
    } catch {
        # Still starting up
    }
    Start-Sleep -Seconds 2
}
if (-not $Ready) {
    throw "LocalStack did not become ready within 90 seconds."
}
Write-Host "[OK] LocalStack is ready." -ForegroundColor Green

# 6. Configure local-only dummy AWS credentials for this process
$env:AWS_ACCESS_KEY_ID     = "test"
$env:AWS_SECRET_ACCESS_KEY = "test"
$env:AWS_DEFAULT_REGION    = "us-east-1"
$env:AWS_EC2_METADATA_DISABLED = "true"

# Load or generate a persistent local session secret (never committed)
if (-not $env:TF_VAR_session_secret) {
    if (Test-Path $SecretFile) {
        $env:TF_VAR_session_secret = (Get-Content $SecretFile -Raw).Trim()
    } else {
        $bytes = New-Object byte[] 32
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        $rng.GetBytes($bytes)
        $rng.Dispose()
        $generated = ([System.BitConverter]::ToString($bytes) -replace '-', '').ToLower()
        Set-Content -Path $SecretFile -Value $generated -NoNewline
        $env:TF_VAR_session_secret = $generated
    }
}

# Explicitly enforce LocalStack mode (safety guard against accidental real AWS apply)
$env:TF_VAR_local_endpoint = "http://localhost:4566"
$env:TF_VAR_session_cookie_secure = "false"

# 7. Build Lambda deployment package
& (Join-Path $RepoRoot "scripts\build_lambda.ps1")

# 8-11. Terraform init, validate, plan, apply
Push-Location $InfraDir
try {
    Write-Host "Running Terraform init..." -ForegroundColor Cyan
    terraform init -input=false
    if ($LASTEXITCODE -ne 0) { throw "terraform init failed." }

    Write-Host "Running Terraform validate..." -ForegroundColor Cyan
    terraform validate
    if ($LASTEXITCODE -ne 0) { throw "terraform validate failed." }

    Write-Host "Running Terraform plan..." -ForegroundColor Cyan
    terraform plan -input=false -out=tfplan
    if ($LASTEXITCODE -ne 0) { throw "terraform plan failed." }

    Write-Host "Applying Terraform changes to LocalStack..." -ForegroundColor Cyan
    terraform apply -input=false -auto-approve tfplan
    if ($LASTEXITCODE -ne 0) { throw "terraform apply failed." }

    $ApiBaseUrl     = (terraform output -raw api_gateway_url).Trim()
    $UploadEndpoint = (terraform output -raw upload_endpoint).Trim()
    $ApiHealthUrl   = (terraform output -raw health_endpoint).Trim()
    $BucketName     = (terraform output -raw bucket_name).Trim()
    $DemoUrl        = (terraform output -raw demo_url).Trim()
} finally {
    Pop-Location
}

# 12-13. Wait for API /health check
Write-Host "Waiting for API Gateway health endpoint..." -ForegroundColor Cyan
$ApiReady = $false
$ApiDeadline = (Get-Date).AddSeconds(30)
while ((Get-Date) -lt $ApiDeadline) {
    try {
        $healthResp = Invoke-RestMethod -Uri $ApiHealthUrl -TimeoutSec 5
        if ($healthResp.status -eq "ok") {
            $ApiReady = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 2
    }
}
if (-not $ApiReady) {
    Write-Warning "Health check did not return 200 within 30s. Check: docker logs snapshare-localstack"
} else {
    Write-Host "[OK] API health check passed." -ForegroundColor Green
}

$Stopwatch.Stop()
$ElapsedSec = [Math]::Round($Stopwatch.Elapsed.TotalSeconds, 1)

Write-Host ""
Write-Host "=== SnapShare is ready ($ElapsedSec s) ===" -ForegroundColor Green
Write-Host "API Base URL   : $ApiBaseUrl"
Write-Host "Browser Demo   : $DemoUrl"
Write-Host "Upload URL     : $UploadEndpoint"
Write-Host "Health URL     : $ApiHealthUrl"
Write-Host "S3 Bucket Name : $BucketName"
Write-Host ""
Write-Host "Run unit tests : python -m pytest tests/ -k 'not integration'"
Write-Host "Run smoke test : .\scripts\smoke_test.ps1"
Write-Host "Stop LocalStack: .\stop.ps1"
