"""OP gate through the Maestro path: generated OP() outputs -> scalar readback -> op_table."""
import unittest

from test_design_sim import run, tmp, vb


class TestOpViaMaestro(unittest.TestCase):
    def test_expr_outputs(self):
        outs = vb.op_expr_outputs({"M1": "/I0/M1", "M5": "/I0/M5"}, params=("id", "vdsat"))
        self.assertEqual(outs["M1.id"], 'OP("/I0/M1" "id")')
        self.assertEqual(len(outs), 4)
        with self.assertRaises(ValueError):
            vb.op_expr_outputs({"M1": "I0/M1"})

    def test_scalars_into_op_table(self):
        text = '(("M1.id" 2.6e-05) ("M1.gm" 3.9e-04) ("M1.vds" 0.42) ("M1.vdsat" 0.11) ("M1.region" 2) ("M5.id" nil) ("A0" 32.1))'
        expect = tmp(".csv", "device,id\nM1,2.5e-05\nM5,5e-05\n")
        code, msg = run("op_table.py", "--scalars-text", text, "--expect", expect)
        self.assertEqual(code, 1, msg)
        self.assertIn("| M1 | 26uA | 25uA | 1.04 |", msg)
        self.assertIn("2 (saturation)", msg)
        self.assertIn("| M5 |", msg)
        self.assertIn("NOT FOUND", msg)          # M5.id evaluated to nil -> no data -> flagged


if __name__ == "__main__":
    unittest.main()
