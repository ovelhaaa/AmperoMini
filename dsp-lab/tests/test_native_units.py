"""Host-compiled unit tests for pure firmware modules.

The clock planner and the lock-free parameter/control banks are plain C with no
register access, so the same translation units used by the STM32H743 firmware
can be compiled and exercised on the host.  These tests are skipped when a host
C compiler is not available; they do not require the ARM toolchain.
"""
import os
import shutil
import subprocess
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
TARGET = LAB / "targets" / "stm32h743"
NATIVE = LAB / "tests" / "native"
BUILD = LAB / "build" / "native_tests"


def compiler():
    return shutil.which("gcc") or shutil.which("cc")


def binary_name(stem: str) -> str:
    return f"{stem}.exe" if os.name == "nt" else stem


def build_and_run(test: unittest.TestCase, sources: list[Path], stem: str) -> str:
    cc = compiler()
    if cc is None:
        test.skipTest("host C compiler not available")
    BUILD.mkdir(parents=True, exist_ok=True)
    binary = BUILD / binary_name(stem)
    command = [cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
               "-DAMP_HOST_TEST", f"-I{TARGET / 'include'}",
               *[str(source) for source in sources], "-o", str(binary)]
    result = subprocess.run(command, capture_output=True, text=True)
    test.assertEqual(result.returncode, 0, result.stderr)
    run = subprocess.run([str(binary)], capture_output=True, text=True)
    test.assertEqual(run.returncode, 0, run.stdout + run.stderr)
    return run.stdout


class ClockPlanTests(unittest.TestCase):
    def test_clock_plan_math(self):
        output = build_and_run(self, [NATIVE / "clock_plan_test.c"], "clock_plan_test")
        self.assertIn("clock_plan_test: PASS", output)


class ParamBankTests(unittest.TestCase):
    def test_double_buffered_snapshot(self):
        output = build_and_run(
            self,
            [TARGET / "src" / "param_bank.c", NATIVE / "param_bank_test.c"],
            "param_bank_test")
        self.assertIn("param_bank_test: PASS", output)


class Crc32Tests(unittest.TestCase):
    def test_firmware_crc_convention(self):
        output = build_and_run(
            self,
            [TARGET / "src" / "crc32.c", NATIVE / "crc32_test.c"],
            "crc32_test")
        self.assertIn("crc32_test: PASS", output)


if __name__ == "__main__":
    unittest.main()
