import math
import unittest

from test_scripts import grab, run


class TestDac(unittest.TestCase):
    def test_unit_sigma_area_and_ranges(self):
        code, out = run("analog_calc.py", "dac", "--bits", "7", "--thermo", "2", "--inl", "0.5", "--gmid", "6",
                        "--avt", "3", "--l", "0.5", "--ilsb", "3u", "--r", "300", "--steered")
        self.assertEqual(code, 0, out)
        sig = 2 * 0.5 / (3 * math.sqrt(128))
        self.assertAlmostEqual(grab(r"required sigma_u .*?\s+([\d.]+) %", out), 100 * sig, delta=0.01)
        self.assertAlmostEqual(grab(r"worst-code sigma\(DNL\)\s+([\d.]+) LSB", out), math.sqrt(63) * sig, delta=0.002)
        self.assertAlmostEqual(grab(r"W\*L of one LSB unit source\s+([\d.]+) um", out), (6 * 3e-3) ** 2 / (2 * sig ** 2), delta=0.002)
        self.assertAlmostEqual(grab(r"differential LSB = 2\*I_LSB\*R\s+([\d.]+) mV", out), 1.80, delta=0.01)
        self.assertIn("does not move with code", out)

    def test_binary_not_monotonic_warning(self):
        code, out = run("analog_calc.py", "dac", "--bits", "8", "--thermo", "0", "--inl", "1.5")
        # sigma_u = 2*1.5/(3*16) = 6.25 %; major carry sigma = sqrt(255)*0.0625 = 0.998 LSB -> 3 sigma > 1 LSB
        self.assertIn("NO -> use more thermometer bits", out)


if __name__ == "__main__":
    unittest.main()
