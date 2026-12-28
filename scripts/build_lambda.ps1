<#
.SYNOPSIS
    Builds a Linux x86_64 compatible AWS Lambda deployment ZIP for SnapShare.
.DESCRIPTION
    Packages the Python handler modules from src/ together with Linux
    manylinux wheels for Pillow (boto3 is already provided by the AWS
    Lambda Python 3.12 runtime).
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

$RepoRoot   = Split-Path -Parent $PSScriptRoot
$SrcDir     = Join-Path $RepoRoot "src"
$BuildDir   = Join-Path $RepoRoot "build"
$PackageDir = Join-Path $BuildDir "package"
$ZipPath    = Join-Path $BuildDir "lambda.zip"

Write-Host "Building Lambda deployment package..." -ForegroundColor Cyan

if (Test-Path $PackageDir) {
    Remove-Item -Recurse -Force $PackageDir
}
New-Item -ItemType Directory -Force -Path $PackageDir | Out-Null

# Copy application source files
$SourceFiles = @("handler.py", "image_processor.py", "s3_service.py", "session_service.py")
foreach ($file in $SourceFiles) {
    $srcPath = Join-Path $SrcDir $file
    if (-not (Test-Path $srcPath)) {
        throw "Missing required source file: $srcPath"
    }
    Copy-Item -Path $srcPath -Destination $PackageDir -Force
}

# Install Linux x86_64 Pillow wheel compatible with AWS Lambda Python 3.12
Write-Host "Installing Linux x86_64 Pillow wheel for Python 3.12..." -ForegroundColor Cyan
python -m pip install `
    --quiet `
    --no-compile `
    --platform manylinux2014_x86_64 `
    --only-binary=:all: `
    --python-version 3.12 `
    --implementation cp `
    --target $PackageDir `
    "Pillow>=10.4.0,<12.0.0"

if ($LASTEXITCODE -ne 0) {
    throw "Failed to install Linux Pillow wheel for Lambda."
}

# Create zip archive
if (Test-Path $ZipPath) {
    Remove-Item -Force $ZipPath
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($PackageDir, $ZipPath)

$ZipSizeMB = [Math]::Round((Get-Item $ZipPath).Length / 1MB, 2)
Write-Host "Lambda package created: $ZipPath ($ZipSizeMB MB)" -ForegroundColor Green
