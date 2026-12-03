import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/virtuoso-design-sim/scripts"))
from audit_dut import audit_dut


class PhysicalDutInventory(unittest.TestCase):
    def setUp(self):
        self.policy = {"blocks": ["design/top", "design/bias"], "leaves": {"process/fet": "transistor"}}
        self.child = {"name": "M", "lib": "process", "cell": "fet", "view": "symbol"}

    def audit(self):
        def read(lib, cell):
            if cell == "top":
                return {"instances": [{"name": "X", "lib": "design", "cell": "bias", "view": "symbol"}]}
            return {"instances": [self.child]}
        return audit_dut("design", "top", self.policy, read)

    def test_physical_child(self):
        self.assertIn("2 schematic definitions", self.audit())

    def test_hidden_ideal(self):
        for cell in ("gnd", "idc", "vdc", "res", "cap"):
            self.child.update(lib="analogLib", cell=cell)
            with self.subTest(cell=cell), self.assertRaisesRegex(ValueError, f"top/X/M.*analogLib/{cell}"):
                self.audit()

    def test_unknown_and_ignored(self):
        self.child["cell"] = "unclassified"
        with self.assertRaisesRegex(ValueError, "unapproved"):
            self.audit()
        self.child.update(cell="fet", nlAction="ignore")
        with self.assertRaisesRegex(ValueError, "override"):
            self.audit()

    def test_wrapper_cycle(self):
        self.child.update(lib="design", cell="top")
        with self.assertRaisesRegex(ValueError, "recursive hierarchy"):
            self.audit()
