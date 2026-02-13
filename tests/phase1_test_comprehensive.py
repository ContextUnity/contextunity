"""Comprehensive Phase 1 Tests - All test types combined."""

import subprocess
import sys
from pathlib import Path


def run_test(test_file: str) -> tuple[bool, str]:
    """Run a test file and return (success, output)."""
    try:
        result = subprocess.run(
            [sys.executable, test_file],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return result.returncode == 0, result.stdout + result.stderr
    except subprocess.TimeoutExpired:
        return False, "Test timed out"
    except Exception as e:
        return False, str(e)


def main():
    """Run all Phase 1 tests."""
    print("=" * 70)
    print("Phase 1 Comprehensive Test Suite")
    print("=" * 70)
    
    tests = [
        ("Structure & Syntax", "tests/phase1_test_structure.py"),
        ("Unit Tests", "tests/phase1_test_unit.py"),
    ]
    
    results = {}
    
    for test_name, test_file in tests:
        print(f"\n{'='*70}")
        print(f"Running: {test_name}")
        print(f"{'='*70}\n")
        
        if not Path(test_file).exists():
            print(f"❌ Test file not found: {test_file}")
            results[test_name] = (False, "File not found")
            continue
        
        success, output = run_test(test_file)
        results[test_name] = (success, output)
        
        # Print output
        print(output)
        
        if success:
            print(f"\n✅ {test_name}: PASSED")
        else:
            print(f"\n❌ {test_name}: FAILED")
    
    # Summary
    print("\n" + "=" * 70)
    print("Test Summary")
    print("=" * 70)
    
    passed = sum(1 for success, _ in results.values() if success)
    total = len(results)
    
    for test_name, (success, _) in results.items():
        status = "✅ PASSED" if success else "❌ FAILED"
        print(f"{test_name:30} {status}")
    
    print("=" * 70)
    print(f"Total: {passed}/{total} test suites passed")
    
    if passed == total:
        print("\n🎉 All test suites passed!")
        return 0
    else:
        print(f"\n⚠️  {total - passed} test suite(s) failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
