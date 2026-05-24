# Download Whisper.cpp binary from GitHub releases
$BackendRoot = "C:\Users\srisu\OneDrive\Desktop\Jarvis\jarvis\backend"
$BinDir = "$BackendRoot\whisper.cpp\bin"
$BinaryPath = "$BinDir\whisper-cli.exe"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Downloading Whisper.cpp Binary" -ForegroundColor Cyan
Write-Host "========================================`n" -ForegroundColor Cyan

# Create directory if it doesn't exist
if (-not (Test-Path $BinDir)) {
    Write-Host "[*] Creating directory: $BinDir"
    New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
}

# Download from GitHub releases
$ReleaseUrl = "https://github.com/ggerganov/whisper.cpp/releases/download/v1.6.2/whisper-bin-x64.zip"
$ZipFile = "$BinDir\whisper-bin.zip"

Write-Host "[*] Downloading from GitHub..."
Write-Host "    URL: $ReleaseUrl`n"

try {
    # Download with progress
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -Uri $ReleaseUrl -OutFile $ZipFile -UseBasicParsing
    Write-Host "[OK] Downloaded successfully`n" -ForegroundColor Green
    
    # Extract
    Write-Host "[*] Extracting archive..."
    Expand-Archive -Path $ZipFile -DestinationPath $BinDir -Force
    Write-Host "[OK] Extracted successfully`n" -ForegroundColor Green
    
    # Clean up zip
    Remove-Item $ZipFile -Force
    
    # Check if executable exists
    if (Test-Path "$BinDir\whisper-cli.exe") {
        Write-Host "[OK] Binary found: whisper-cli.exe`n" -ForegroundColor Green
        Write-Host "[OK] Path: $BinDir\whisper-cli.exe`n" -ForegroundColor Green
        Write-Host "========================================" -ForegroundColor Green
        Write-Host "  DOWNLOAD COMPLETE!" -ForegroundColor Green
        Write-Host "========================================`n" -ForegroundColor Green
        exit 0
    } else {
        Write-Host "[ERROR] Binary not found after extraction`n" -ForegroundColor Red
        Get-ChildItem $BinDir
        exit 1
    }
    
} catch {
    Write-Host "[ERROR] Download failed: $_`n" -ForegroundColor Red
    Write-Host "Try manual download from:" -ForegroundColor Yellow
    Write-Host "https://github.com/ggerganov/whisper.cpp/releases`n" -ForegroundColor Yellow
    exit 1
}
