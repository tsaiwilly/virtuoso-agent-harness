"""console-src/bundle-privacy.ps1: the generic privacy rules of the console build, plus an optional patterns file."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.normpath(os.path.join(HERE, "..", "..", "console-src", "bundle-privacy.ps1"))
DRIVER = r"""param([string]$Lib, [string]$PatternsFile, [string]$TextFile)
$ErrorActionPreference = 'Stop'
if ($PatternsFile) { . $Lib -PatternsFile $PatternsFile } else { . $Lib }
foreach ($line in [IO.File]::ReadAllLines($TextFile)) {
    try { Assert-PortableBundleText $line 'sample'; "PASS $line" } catch { "FAIL $line" }
}
"""
SAMPLES = ["plain text", "an ExampleFab kit", "cells from zzlib99gp",
           "host 192.168.7.9", "C:\\Users\\bob\\x"]  # public-scan: allow (test fixture)


@unittest.skipUnless(os.name == "nt" and shutil.which("powershell"), "needs Windows PowerShell")
class TestBundlePrivacy(unittest.TestCase):
    def run_lib(self, patterns=None):
        """{sample: "PASS" or "FAIL"} from Assert-PortableBundleText, in a PowerShell with a temporary home."""
        with tempfile.TemporaryDirectory() as tmp:
            driver, texts = os.path.join(tmp, "driver.ps1"), os.path.join(tmp, "samples.txt")
            with open(driver, "w", encoding="utf-8-sig") as fh:
                fh.write(DRIVER)
            with open(texts, "w", encoding="utf-8") as fh:
                fh.write("\n".join(SAMPLES) + "\n")
            args = ["-Lib", LIB, "-TextFile", texts]
            if patterns is not None:
                path = os.path.join(tmp, "patterns.txt")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(patterns)
                args += ["-PatternsFile", path]
            env = dict(os.environ, USERPROFILE=tmp, HOME=tmp, APPDATA=tmp, LOCALAPPDATA=tmp, TEMP=tmp, TMP=tmp,
                       PSModuleAnalysisCachePath=os.path.join(tmp, "analysis.cache"), POWERSHELL_TELEMETRY_OPTOUT="1")
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                "-File", driver, *args], capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        return {ln[5:]: ln[:4] for ln in r.stdout.splitlines() if ln[:5] in ("PASS ", "FAIL ")}

    def test_generic_rules_without_a_patterns_file(self):
        self.assertEqual(self.run_lib(), {"plain text": "PASS", "an ExampleFab kit": "PASS", "cells from zzlib99gp": "PASS",
                                          SAMPLES[3]: "FAIL", SAMPLES[4]: "FAIL"})

    def test_patterns_file_adds_private_shapes(self):
        result = self.run_lib("# invented\n\n\\bexamplefab\\b\n  \\bzzlib99\\w*  \n")
        self.assertEqual(result, {"plain text": "PASS", "an ExampleFab kit": "FAIL", "cells from zzlib99gp": "FAIL",
                                  SAMPLES[3]: "FAIL", SAMPLES[4]: "FAIL"})


if __name__ == "__main__":
    unittest.main()
