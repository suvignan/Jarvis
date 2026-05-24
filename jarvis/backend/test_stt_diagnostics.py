"""STT Service Diagnostics: Test the validation logic without running full backend.

This script helps you understand:
1. What the STT service checks at startup
2. Which validations pass/fail in your environment
3. How to troubleshoot missing dependencies
4. Why infrastructure validation matters

Run this before starting the full backend.
"""

import os
from pathlib import Path
import subprocess
import sys

# Add backend to path
backend_root = Path(__file__).parent
sys.path.insert(0, str(backend_root))

from app.core.config import AppSettings


def print_section(title: str) -> None:
    """Print a formatted section header."""
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}\n")


def print_check(name: str, passed: bool, details: str = "") -> None:
    """Print a validation check result."""
    status = "✓ PASS" if passed else "✗ FAIL"
    print(f"  {status:8} | {name:30} | {details}")


def check_binary_path(settings: AppSettings) -> bool:
    """Check if Whisper.cpp binary path exists and is configured correctly."""
    print_section("1. BINARY PATH VALIDATION")
    binary_path = settings.whisper_binary_path
    
    print(f"  Configured path: {binary_path}")
    print(f"  Path type: {type(binary_path).__name__}")
    print()
    
    # Check if path exists
    exists = binary_path.exists()
    print_check("Path exists", exists, f"(checked {binary_path})")
    
    # Check if it's a file
    if exists:
        is_file = binary_path.is_file()
        print_check("Path is file (not directory)", is_file)
    else:
        print_check("Path is file (not directory)", False, "cannot check - path doesn't exist")
    
    # Windows-specific: check .exe extension
    if os.name == "nt":
        has_exe = binary_path.suffix.lower() == ".exe"
        print_check("Has .exe extension (Windows)", has_exe, f"(suffix: {binary_path.suffix})")
    else:
        print_check("No .exe extension needed (Unix)", True)
    
    return exists


def check_binary_executable(settings: AppSettings) -> bool:
    """Check if binary has execute permissions."""
    print_section("2. EXECUTABLE PERMISSIONS")
    binary_path = settings.whisper_binary_path
    
    if not binary_path.exists():
        print("  Skipped - binary path doesn't exist")
        return False
    
    # Unix-like systems: check execute permission
    if os.name != "nt":
        is_executable = os.access(binary_path, os.X_OK)
        print_check("Binary is executable", is_executable)
        
        # Show file permissions
        import stat
        mode = os.stat(binary_path).st_mode
        perms = oct(stat.S_IMODE(mode))
        print(f"  File permissions: {perms}")
    else:
        # Windows: check readability
        is_readable = os.access(binary_path, os.R_OK)
        print_check("Binary is readable (Windows)", is_readable)
    
    return is_executable if os.name != "nt" else is_readable


def check_binary_responds(settings: AppSettings) -> bool:
    """Check if binary actually works via subprocess."""
    print_section("3. SUBPROCESS EXECUTION")
    binary_path = settings.whisper_binary_path
    
    if not binary_path.exists():
        print("  Skipped - binary path doesn't exist")
        return False
    
    print(f"  Testing: {binary_path} --help")
    print()
    
    try:
        result = subprocess.run(
            [str(binary_path), "--help"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        
        # Check exit code
        success = result.returncode in (0, 1, 2)  # Help often returns 1 or 2
        print_check("Process executed", success, f"(exit code: {result.returncode})")
        
        if result.stdout:
            lines = result.stdout.split("\n")[:3]
            print(f"  Output sample: {lines[0][:60]}...")
        
        # Check for crash signals
        if result.returncode > 127:
            print(f"  ⚠ Warning: Exit code > 127 suggests signal termination")
            print(f"    This might indicate architecture mismatch or corruption")
        
        return success
    
    except subprocess.TimeoutExpired:
        print_check("Process executed", False, "timeout after 5s")
        return False
    except OSError as exc:
        print_check("Process executed", False, f"OSError: {exc}")
        return False


def check_model_path(settings: AppSettings) -> bool:
    """Check if Whisper model file exists."""
    print_section("4. MODEL FILE VALIDATION")
    model_path = settings.whisper_model_path
    
    print(f"  Configured path: {model_path}")
    print()
    
    # Check if model exists
    exists = model_path.exists()
    print_check("Model file exists", exists)
    
    if exists:
        # Check if it's a file
        is_file = model_path.is_file()
        print_check("Path is file (not directory)", is_file)
        
        # Check readability
        is_readable = os.access(model_path, os.R_OK)
        print_check("Model is readable", is_readable)
        
        # Check file size
        try:
            size_mb = model_path.stat().st_size / (1024 * 1024)
            print_check("File size", True, f"{size_mb:.1f} MB")
        except OSError:
            pass
    
    return exists


def check_output_directory(settings: AppSettings) -> bool:
    """Check if output directory exists and is writable."""
    print_section("5. OUTPUT DIRECTORY VALIDATION")
    output_dir = settings.audio_output_dir
    
    print(f"  Configured path: {output_dir}")
    print()
    
    # Check or create directory
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        exists = True
        print_check("Directory exists or created", True)
    except OSError as exc:
        print_check("Directory exists or created", False, str(exc)[:40])
        return False
    
    # Check write permissions
    try:
        test_file = output_dir / ".jarvis_test"
        test_file.write_text("test")
        test_file.unlink()
        print_check("Directory is writable", True)
        return True
    except OSError as exc:
        print_check("Directory is writable", False, str(exc)[:40])
        return False


def print_summary(results: dict[str, bool]) -> None:
    """Print summary of all checks."""
    print_section("SUMMARY")
    
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    
    print(f"  Passed: {passed}/{total}\n")
    
    for check, result in results.items():
        status = "✓" if result else "✗"
        print(f"  {status} {check}")
    
    print()
    
    if passed == total:
        print("  ✓ All checks passed! STT service should initialize successfully.")
        return True
    else:
        print("  ✗ Some checks failed. See details above for fixes.")
        print()
        print("  Most common issues:")
        print("  • Whisper.cpp not built or not at configured path")
        print("  • Whisper model (.bin file) not downloaded")
        print("  • Wrong CPU architecture (download vs build mismatch)")
        print("  • Missing execute permissions on Unix/Linux")
        return False


def main() -> None:
    """Run all diagnostic checks."""
    print("\n" + "="*60)
    print("  STT SERVICE DIAGNOSTICS")
    print("="*60)
    print("\n  This script validates Whisper.cpp runtime dependencies.")
    print("  It helps troubleshoot 'missing binary' or 'model not found' errors.\n")
    
    # Load settings
    try:
        settings = AppSettings.from_env()
        print(f"  ✓ Settings loaded from environment\n")
    except Exception as exc:
        print(f"  ✗ Failed to load settings: {exc}")
        sys.exit(1)
    
    # Run all checks
    results = {
        "Binary path configured": check_binary_path(settings),
        "Binary executable": check_binary_executable(settings),
        "Binary responds": check_binary_responds(settings),
        "Model file available": check_model_path(settings),
        "Output directory writable": check_output_directory(settings),
    }
    
    # Print summary
    all_passed = print_summary(results)
    
    # Exit with appropriate code
    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
