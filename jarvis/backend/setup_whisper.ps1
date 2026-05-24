# Setup Whisper.cpp dependencies for Windows
# With retry logic and alternative sources

Write-Host "========================================"
Write-Host "  Whisper.cpp Setup Script (Windows)"
Write-Host "========================================"
Write-Host ""

$BackendRoot = Split-Path -Parent $PSScriptRoot
if ($BackendRoot -eq $PSScriptRoot) {
    $BackendRoot = Get-Location
}

Write-Host "Backend root: $BackendRoot"
Write-Host ""

# ============================================
# 1. Create directories
# ============================================
Write-Host "[1/4] Creating directories..."

$BinaryDir = Join-Path $BackendRoot "whisper.cpp\bin"
$ModelDir = Join-Path $BackendRoot "models\whisper"

if (-not (Test-Path $BinaryDir)) {
    New-Item -ItemType Directory -Path $BinaryDir -Force | Out-Null
    Write-Host "  Created: $BinaryDir"
} else {
    Write-Host "  Already exists: $BinaryDir"
}

if (-not (Test-Path $ModelDir)) {
    New-Item -ItemType Directory -Path $ModelDir -Force | Out-Null
    Write-Host "  Created: $ModelDir"
} else {
    Write-Host "  Already exists: $ModelDir"
}

Write-Host ""

# ============================================
# 2. Download Whisper.cpp executable
# ============================================
Write-Host "[2/4] Downloading Whisper.cpp binary..."

$BinaryPath = Join-Path $BinaryDir "whisper-cli.exe"

# Try multiple download sources
$BinaryUrls = @(
    "https://github.com/ggerganov/whisper.cpp/releases/download/v1.5.4/whisper-cli.exe",
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/bin/whisper-cli.exe"
)

if (Test-Path $BinaryPath) {
    Write-Host "  Binary already exists"
    Write-Host "  Path: $BinaryPath"
} else {
    $Downloaded = $false
    
    foreach ($Url in $BinaryUrls) {
        if ($Downloaded) { break }
        
        Write-Host "  Trying: $Url"
        
        try {
            $ProgressPreference = 'SilentlyContinue'
            Invoke-WebRequest -Uri $Url -OutFile $BinaryPath -ErrorAction Stop -TimeoutSec 300
            $ProgressPreference = 'Continue'
            Write-Host "  Downloaded: $BinaryPath"
            $Downloaded = $true
        } catch {
            Write-Host "  Failed: $_"
            # Try next URL
        }
    }
    
    if (-not $Downloaded) {
        Write-Host ""
        Write-Host "  Could not download from any source."
        Write-Host ""
        Write-Host "  Manual download:"
        Write-Host "  1. Visit: https://github.com/ggerganov/whisper.cpp/releases"
        Write-Host "  2. Download whisper-cli.exe for Windows"
        Write-Host "  3. Save to: $BinaryPath"
        Write-Host ""
        # Don't exit, allow model to be downloaded
    }
}

Write-Host ""

# ============================================
# 3. Download Whisper model
# ============================================
Write-Host "[3/4] Downloading Whisper model..."

$ModelPath = Join-Path $ModelDir "ggml-base.en.bin"

# Try multiple sources for the model
$ModelUrls = @(
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin",
    "https://github.com/ggerganov/whisper.cpp/releases/download/v1.0.0/ggml-base.en.bin"
)

if (Test-Path $ModelPath) {
    $SizeMB = [math]::Round((Get-Item $ModelPath).Length / 1MB, 1)
    Write-Host "  Model already exists"
    Write-Host "  Path: $ModelPath"
    Write-Host "  Size: $SizeMB MB"
} else {
    Write-Host "  Note: This is a large file (140 MB)"
    Write-Host "  Downloading from: huggingface.co..."
    
    $Downloaded = $false
    
    foreach ($Url in $ModelUrls) {
        if ($Downloaded) { break }
        
        Write-Host "  Trying: $Url"
        
        try {
            $ProgressPreference = 'SilentlyContinue'
            Invoke-WebRequest -Uri $Url -OutFile $ModelPath -ErrorAction Stop -TimeoutSec 600
            $ProgressPreference = 'Continue'
            
            $SizeMB = [math]::Round((Get-Item $ModelPath).Length / 1MB, 1)
            Write-Host "  Downloaded: $ModelPath"
            Write-Host "  Size: $SizeMB MB"
            $Downloaded = $true
        } catch {
            Write-Host "  Failed: $_"
            if (Test-Path $ModelPath) { Remove-Item $ModelPath -Force }
            # Try next URL
        }
    }
    
    if (-not $Downloaded) {
        Write-Host ""
        Write-Host "  Could not download from any source."
        Write-Host ""
        Write-Host "  Manual download:"
        Write-Host "  1. Visit: https://huggingface.co/ggerganov/whisper.cpp"
        Write-Host "  2. Download ggml-base.en.bin"
        Write-Host "  3. Save to: $ModelPath"
        Write-Host ""
    }
}

Write-Host ""

# ============================================
# 4. Verify setup
# ============================================
Write-Host "[4/4] Verifying setup..."

$AllGood = $true

if (Test-Path $BinaryPath) {
    Write-Host "  [OK] Binary: $BinaryPath"
    try {
        $Output = & $BinaryPath --help 2>&1
        if ($LASTEXITCODE -in @(0, 1, 2)) {
            Write-Host "  [OK] Binary is executable"
        } else {
            Write-Host "  [WARN] Binary exit code: $LASTEXITCODE"
        }
    } catch {
        Write-Host "  [WARN] Could not test binary"
    }
} else {
    Write-Host "  [MISSING] Binary: $BinaryPath"
    Write-Host "  Please download manually from GitHub releases"
    $AllGood = $false
}

if (Test-Path $ModelPath) {
    $SizeMB = [math]::Round((Get-Item $ModelPath).Length / 1MB, 1)
    Write-Host "  [OK] Model: $ModelPath ($SizeMB MB)"
} else {
    Write-Host "  [MISSING] Model: $ModelPath"
    Write-Host "  Please download manually from HuggingFace"
    $AllGood = $false
}

Write-Host ""
Write-Host "========================================"

if ($AllGood) {
    Write-Host "  Setup Complete!"
    Write-Host ""
    Write-Host "  Whisper.cpp is ready. Start backend with:"
    Write-Host ""
    Write-Host "  cd jarvis/backend"
    Write-Host "  venv\Scripts\python -m uvicorn app.main:app --reload"
} elseif ((Test-Path $BinaryPath) -and (Test-Path $ModelPath)) {
    Write-Host "  Setup Complete (some downloads failed but files exist)"
} else {
    Write-Host "  Setup Incomplete - Manual Download Required"
    Write-Host ""
    Write-Host "  Missing files:"
    if (-not (Test-Path $BinaryPath)) {
        Write-Host "    - whisper-cli.exe"
    }
    if (-not (Test-Path $ModelPath)) {
        Write-Host "    - ggml-base.en.bin"
    }
}

Write-Host ""
Write-Host "========================================"
