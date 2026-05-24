#!/usr/bin/env python3
"""Setup Whisper.cpp dependencies for Windows with reliable downloads."""

import os
import sys
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError
import shutil

def print_header(title: str) -> None:
    """Print a formatted section header."""
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60 + "\n")


def create_directories(backend_root: Path) -> tuple[Path, Path]:
    """Create necessary directories."""
    print_header("Step 1: Creating Directories")
    
    binary_dir = backend_root / "whisper.cpp" / "bin"
    model_dir = backend_root / "models" / "whisper"
    
    binary_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Binary directory: {binary_dir}")
    print(f"Model directory:  {model_dir}\n")
    
    return binary_dir, model_dir


def download_file(url: str, output_path: Path, max_retries: int = 3) -> bool:
    """Download a file with retry logic."""
    for attempt in range(max_retries):
        try:
            print(f"  Attempt {attempt + 1}/{max_retries}: Downloading...")
            print(f"  URL: {url}")
            
            # Create request with User-Agent
            req = Request(url)
            req.add_header('User-Agent', 'Mozilla/5.0')
            
            with urlopen(req, timeout=60) as response:
                total_size = int(response.headers.get('content-length', 0))
                
                # Download with progress indicator
                chunk_size = 1024 * 1024  # 1MB chunks
                downloaded = 0
                
                with open(output_path, 'wb') as f:
                    while True:
                        chunk = response.read(chunk_size)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        
                        if total_size > 0:
                            percent = (downloaded / total_size) * 100
                            mb_downloaded = downloaded / (1024 * 1024)
                            mb_total = total_size / (1024 * 1024)
                            print(f"  Progress: {percent:5.1f}% ({mb_downloaded:6.1f} MB / {mb_total:.1f} MB)\r", end="")
                    
                print(f"  Downloaded: {output_path} ({downloaded / (1024 * 1024):.1f} MB)")
                return True
                
        except (URLError, HTTPError, OSError) as e:
            print(f"  Failed: {e}")
            if output_path.exists():
                output_path.unlink()
            if attempt < max_retries - 1:
                print(f"  Retrying...\n")
            else:
                print()
    
    return False


def download_binary(binary_dir: Path) -> bool:
    """Download Whisper.cpp binary."""
    print_header("Step 2: Downloading Whisper.cpp Binary")
    
    binary_path = binary_dir / "whisper-cli.exe"
    
    if binary_path.exists():
        size_mb = binary_path.stat().st_size / (1024 * 1024)
        print(f"Binary already exists: {binary_path}")
        print(f"Size: {size_mb:.1f} MB\n")
        return True
    
    urls = [
        "https://github.com/ggerganov/whisper.cpp/releases/download/v1.5.4/whisper-cli.exe",
        "https://github.com/ggerganov/whisper.cpp/releases/download/v1.0.0/whisper-cli.exe",
    ]
    
    for url in urls:
        if download_file(url, binary_path):
            return True
    
    print("Could not download binary from any source.\n")
    print("Manual download instructions:")
    print("1. Visit: https://github.com/ggerganov/whisper.cpp/releases")
    print("2. Download 'whisper-cli.exe' for Windows")
    print(f"3. Save to: {binary_path}\n")
    return False


def download_model(model_dir: Path) -> bool:
    """Download Whisper model."""
    print_header("Step 3: Downloading Whisper Model")
    
    model_path = model_dir / "ggml-base.en.bin"
    
    if model_path.exists():
        size_mb = model_path.stat().st_size / (1024 * 1024)
        print(f"Model already exists: {model_path}")
        print(f"Size: {size_mb:.1f} MB\n")
        return True
    
    print("This is a large file (~140 MB)\n")
    
    urls = [
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin",
    ]
    
    for url in urls:
        if download_file(url, model_path):
            return True
    
    print("Could not download model from any source.\n")
    print("Manual download instructions:")
    print("1. Visit: https://huggingface.co/ggerganov/whisper.cpp")
    print("2. Download 'ggml-base.en.bin'")
    print(f"3. Save to: {model_path}\n")
    return False


def verify_setup(binary_path: Path, model_path: Path) -> bool:
    """Verify the setup."""
    print_header("Step 4: Verifying Setup")
    
    all_good = True
    
    if binary_path.exists():
        size_mb = binary_path.stat().st_size / (1024 * 1024)
        print(f"[OK] Binary: {binary_path} ({size_mb:.1f} MB)")
        
        # Try to run --help
        try:
            import subprocess
            result = subprocess.run(
                [str(binary_path), "--help"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode in (0, 1, 2):
                print("     Executable and responsive")
            else:
                print(f"     Warning: Exit code {result.returncode}")
        except Exception as e:
            print(f"     Warning: Could not test - {e}")
    else:
        print(f"[MISSING] Binary: {binary_path}")
        all_good = False
    
    if model_path.exists():
        size_mb = model_path.stat().st_size / (1024 * 1024)
        print(f"[OK] Model: {model_path} ({size_mb:.1f} MB)")
    else:
        print(f"[MISSING] Model: {model_path}")
        all_good = False
    
    print()
    return all_good


def main() -> None:
    """Run the setup."""
    print("\n" + "=" * 60)
    print("  Whisper.cpp Setup (Python)")
    print("=" * 60)
    
    # Get backend root
    backend_root = Path(__file__).parent.absolute()
    print(f"\nBackend root: {backend_root}\n")
    
    # Create directories
    binary_dir, model_dir = create_directories(backend_root)
    binary_path = binary_dir / "whisper-cli.exe"
    model_path = model_dir / "ggml-base.en.bin"
    
    # Download files
    binary_ok = download_binary(binary_dir)
    model_ok = download_model(model_dir)
    
    # Verify
    setup_ok = verify_setup(binary_path, model_path)
    
    # Summary
    print_header("Setup Complete")
    
    if setup_ok:
        print("All dependencies are ready!")
        print("\nStart the backend with:")
        print("\n  cd jarvis/backend")
        print("  venv\\Scripts\\python -m uvicorn app.main:app --reload")
    elif binary_ok and model_ok:
        print("Downloads completed successfully!")
    else:
        print("Some files are missing. Please follow the manual instructions above.")
    
    print("\n" + "=" * 60 + "\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nSetup cancelled by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n\nError: {e}", file=sys.stderr)
        sys.exit(1)
