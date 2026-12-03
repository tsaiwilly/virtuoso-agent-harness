"""Offline tests for serdes-circuit-anatomy: the netlist reading tool, the card rules and section search.

The netlists below are synthetic textbook toys with round values and generic device names.
"""
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.normpath(os.path.join(HERE, "..", "..", "skills"))
SKILL = os.path.join(SKILLS, "serdes-circuit-anatomy")
TOOL = os.path.join(SKILL, "scripts", "netlist_anatomy.py")
UTF8 = dict(encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))

NETLIST = r"""// synthetic test netlist: textbook toy circuits with round values
simulator lang=spectre
global 0
subckt unit_p d g s
    M0 (d g s s) pmos_core l=200n w=2u nf=2
ends unit_p

subckt bias_bank VDD pref outa outb
    MREF (pref pref VDD VDD) pmos_core l=200n w=2u nf=2
    IA\<3\> (outa pref VDD) unit_p
    IA\<2\> (outa pref VDD) unit_p
    IA\<1\> (outa pref VDD) unit_p
    IA\<0\> (outa pref VDD) unit_p
    IB\<1\> (outb pref VDD) unit_p
    IB\<0\> (outb pref VDD) unit_p
ends bias_bank

subckt ctle VDD VSS inp inn outp outn ibias
    M1 (outn inp src1 VSS) nmos_core l=100n w=8u nf=4 ad=1p as=1p \
        pd=4u ps=4u
    M2 (outp inn src2 VSS) nmos_core l=100n w=8u nf=4 ad=1p
    RS (src1 src2) resistor r=400
    CS (src1 src2) capacitor c=200f
    RL1 (VDD outn) resistor r=1k
    RL2 (VDD outp) resistor r=1k
    MT1 (src1 ibias VSS VSS) nmos_core l=200n w=4u nf=4
    MT2 (src2 ibias VSS VSS) nmos_core l=200n w=4u nf=4
    MREF (ibias ibias VSS VSS) nmos_core l=200n w=4u nf=4
    CB (ibias VSS) capacitor c=1p
ends ctle

subckt eq_chain VDD VSS inp inn outp outn pref
    XB (VDD pref ba bb) bias_bank
    X1 (VDD VSS inp inn midp midn ba) ctle
    X2 (VDD VSS midp midn outp outn bb) ctle
ends eq_chain

subckt cml_latch VDD VSS dp dn ck ckb qp qn eq nb
    RL1 (VDD qn) resistor r=1k
    RL2 (VDD qp) resistor r=1k
    MD1 (qn dp ta VSS) nmos_core l=100n w=4u nf=4
    MD2 (qp dn ta VSS) nmos_core l=100n w=4u nf=4
    MX1 (qn qp tb VSS) nmos_core l=100n w=4u nf=4
    MX2 (qp qn tb VSS) nmos_core l=100n w=4u nf=4
    MC1 (ta ck t VSS) nmos_core l=100n w=4u nf=4
    MC2 (tb ckb t VSS) nmos_core l=100n w=4u nf=4
    MT (t nb VSS VSS) nmos_core l=200n w=4u nf=4
    MEQ (qp eq qn VSS) nmos_core l=100n w=1u nf=1
ends cml_latch

subckt toy_parts VDD VSS a b y sel\<1\> sel\<0\> spare
    RA_1__seg (a RA_1__seg) resistor r=1k
    RA_2__seg (RA_1__seg RA_2__seg) resistor r=1k
    RA_3__seg (RA_2__seg b) resistor r=1k
    MP (y a VDD VDD) pmos_core l=100n w=2u nf=2
    MN (y a VSS VSS) nmos_core l=100n w=1u nf=1
    MDMY (VSS VSS VSS VSS) nmos_core l=100n w=1u nf=1
    MCAP (VSS b VSS VSS) nmos_core l=200n w=2u nf=2
ends toy_parts

XTOP (vdd 0 a b c d pref) eq_chain
"""
# ctle: NMOS differential pair with RC source degeneration, resistor loads and one tail mirror; eq_chain: two
# ctle stages fed from a PMOS unit-cell bias bank (4 + 2 units); cml_latch: track pair, cross-coupled hold pair,
# clock pair and an equalising switch; toy_parts: unused bus pins, a resistor split into three segments by the
# netlister, an inverter, a dummy and a MOS capacitor.


def run(*args):
    return subprocess.run([sys.executable, TOOL, *args], capture_output=True, **UTF8)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestNetlistAnatomy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        # a path with a space and non-ASCII characters
        folder = os.path.join(cls.tmp.name, "tést netlist")
        os.makedirs(folder)
        cls.nl = os.path.join(folder, "input.scs")
        with open(cls.nl, "w", encoding="utf-8") as fh:
            fh.write(NETLIST)
        cls.before = NETLIST

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_parse_continuation_ports_and_top(self):
        na = load(TOOL, "netlist_anatomy")
        subs = na.parse(self.nl)
        self.assertEqual(list(subs), ["unit_p", "bias_bank", "ctle", "eq_chain", "cml_latch", "toy_parts", na.TOP])
        self.assertEqual(subs["toy_parts"]["ports"][-3:], ["sel<1>", "sel<0>", "spare"])   # escaped bus pins, unused
        m1 = subs["ctle"]["inst"][0]
        self.assertEqual(m1["nodes"], ["outn", "inp", "src1", "VSS"])
        self.assertEqual(dict(m1["p"]), {"l": "100n", "w": "8u", "nf": "4"})   # continuation joined, diffusion parameters dropped
        self.assertEqual(subs[na.TOP]["inst"][0]["m"], "eq_chain")

    def test_list_and_tree(self):
        out = run("list", self.nl).stdout
        self.assertIn("ctle  ports=7", out)
        self.assertIn("unit_px6", out)
        self.assertEqual(run("list", self.nl, "--grep", "^eq").stdout.strip().splitlines()[0][:8], "eq_chain")
        tree = run("tree", self.nl, "TOP", "--depth", "3").stdout
        self.assertIn("eq_chain x1", tree)
        self.assertIn("    ctle x2", tree)
        self.assertIn("      unit_p x6", tree)

    def test_show_collapses_arrays_chains_and_hides_dummies(self):
        out = run("show", self.nl, "bias_bank").stdout
        self.assertIn("[x4]", out)                       # four unit cells on one output
        self.assertIn("[x2]", out)                       # two on the other
        out = run("show", self.nl, "toy_parts").stdout
        self.assertIn("RA  series chain x3  (a .. b)", out)
        self.assertNotIn("MDMY", out)
        self.assertIn("2 dummy devices hidden", out)     # MDMY and the MOS capacitor MCAP
        self.assertIn("MDMY", run("show", self.nl, "toy_parts", "--dummies").stdout)
        self.assertNotIn("ad=", run("show", self.nl, "ctle").stdout)

    def test_nets_marks_bias_and_lists_terminals(self):
        out = run("nets", self.nl, "ctle", "--min", "3").stdout
        self.assertRegex(out, r"ibias .*bias or control net")
        self.assertNotIn("VSS  [", out)                   # supplies are skipped
        one = run("nets", self.nl, "bias_bank", "--net", "pref").stdout
        self.assertIn("IA<3>.g", one)                     # subcircuit terminals use the master's port names
        self.assertIn("MREF.D", one)
        self.assertIn("M1.B", run("nets", self.nl, "ctle", "--net", "VSS").stdout)   # a supply asked by name is shown

    def test_find_structures(self):
        out = run("find", self.nl, "ctle").stdout
        sect = dict(re.findall(r"## ([^:]+): (\d+)", out))
        self.assertEqual(sect["differential pair (degenerated, sources joined by R or C)"], "1")
        self.assertIn("M1(", out.split("degenerated")[1].split("##")[0])
        self.assertNotIn("differential pair (common source)", out)              # the tails share only a supply
        self.assertIn("gate net ibias: reference MREF", out)
        self.assertTrue(out.rstrip().endswith("confirm sign, gain and bias by simulation."))
        out = run("find", self.nl, "cml_latch").stdout
        sect = dict(re.findall(r"## ([^:]+): (\d+)", out))
        self.assertEqual(sect["differential pair (common source)"], "2")       # track pair and clock pair
        self.assertEqual(sect["cross-coupled pair (positive feedback)"], "1")
        self.assertIn("MX1", out.split("cross-coupled")[1].split("##")[0])
        self.assertRegex(out, r"MEQ\(N .*between qp and qn, gate eq")
        out = run("find", self.nl, "toy_parts").stdout
        self.assertRegex(out, r"MP \+ MN: in a -> out y")
        self.assertIn("MDMY on VSS", out)

    def test_count_units_per_branch(self):
        out = run("count", self.nl, "bias_bank", "--master", "unit_p").stdout
        self.assertIn("ports: d g s", out)
        self.assertRegex(out, r"4 x \(outa pref VDD\)")
        self.assertRegex(out, r"2 x \(outb pref VDD\)")
        self.assertIn("6 units in 2 groups", out)

    def test_errors_are_plain_messages(self):
        r = run("show", self.nl, "equaliser")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no subcircuit 'equaliser'", r.stderr)
        r = run("show", self.nl, "CTLE")
        self.assertIn("Similar: ctle", r.stderr)
        r = run("count", self.nl, "ctle", "--master", "nothing")
        self.assertIn("no instance of 'nothing'", r.stderr)
        r = run("list", os.path.join(self.tmp.name, "missing.scs"))
        self.assertIn("cannot read", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_netlist_is_never_modified(self):
        for cmd in (["list"], ["show", "ctle"], ["find", "ctle"], ["nets", "ctle"]):
            run(cmd[0], self.nl, *cmd[1:])
        with open(self.nl, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), self.before)

    def test_custom_device_patterns(self):
        out = run("find", self.nl, "ctle", "--nmos", "^zzz", "--pmos", "^zzz").stdout
        self.assertIn("No MOS structure recognised", out)

    def test_default_patterns_accept_several_naming_styles(self):
        """One inverter per common transistor naming style; each is recognised without --nmos / --pmos."""
        styles = [("nmos_core", "pmos_core"), ("nmos_io", "pmos_io"), ("nmos", "pmos"), ("nch", "pch"), ("nfet", "pfet")]
        rows = ["subckt styles VDD VSS " + " ".join(f"a{k} y{k}" for k in range(len(styles)))]
        for k, (n, p) in enumerate(styles):
            rows += [f"    MP{k} (y{k} a{k} VDD VDD) {p} l=100n w=2u nf=2", f"    MN{k} (y{k} a{k} VSS VSS) {n} l=100n w=1u nf=1"]
        path = os.path.join(self.tmp.name, "styles.scs")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(rows + ["ends styles", ""]))
        out = run("find", path, "styles").stdout
        for k in range(len(styles)):
            self.assertIn(f"MP{k} + MN{k}: in a{k} -> out y{k}", out, styles[k])


# A second synthetic file: a two-stage amplifier with a self-biased cascode reference, a Miller RC branch,
# an off device and an enable inverter, and small cells for the other cases. Each of these is a case `roles`
# and `constraints` must label correctly.
OTA = r"""// synthetic test netlist: textbook toy circuits
simulator lang=spectre
subckt ota VDD VSS inp inn out pb vcasn en
    M1 (n1 inp tail VSS) nmos_core l=100n w=2u nf=4
    M2 (n2 inn tail VSS) nmos_core l=100n w=2u nf=4
    MT (tail nb VSS VSS) nmos_core l=200n w=4u nf=4
    MPB (nb pb VDD VDD) pmos_core l=200n w=4u nf=4
    MRC (nb vcasn nrb VSS) nmos_core l=100n w=4u nf=4
    MRB (nrb nb VSS VSS) nmos_core l=200n w=4u nf=4
    M3 (n1 n1 VDD VDD) pmos_core l=100n w=2u nf=4
    M4 (n2 n1 VDD VDD) pmos_core l=100n w=2u nf=4
    M6 (out n2 VDD VDD) pmos_core l=100n w=8u nf=8
    M7C (out vcasn n7 VSS) nmos_core l=100n w=4u nf=4
    M7 (n7 nb VSS VSS) nmos_core l=200n w=4u nf=4
    RZ (n2 nz) resistor r=2k
    CC (nz out) capacitor c=500f
    MOFF (out VSS n7 VSS) nmos_core l=100n w=1u nf=1
    MPI (enb en VDD VDD) pmos_core l=100n w=1u nf=1
    MNI (enb en VSS VSS) nmos_core l=100n w=0.5u nf=1
    MSW (nb enb VSS VSS) nmos_core l=100n w=1u nf=1
ends ota

subckt hiz VDD VSS a b y
    MA (x a VSS VSS) nmos_core l=100n w=1u nf=1
    MB (x b VDD VDD) pmos_core l=100n w=1u nf=1
    MC (y x VSS VSS) nmos_core l=100n w=1u nf=1
ends hiz

subckt skew VDD VSS inp inn op on nb
    MA (on inp t VSS) nmos_core l=100n w=2u nf=4
    MB (op inn t VSS) nmos_core l=100n w=3u nf=6
    MT (t nb VSS VSS) nmos_core l=200n w=4u nf=4
ends skew

subckt dcell VDD VSS vreg inp inn op on
    MPM1 (on inp vreg VDD) pmos_core l=100n w=8u nf=8
    MPM2 (op inn vreg VDD) pmos_core l=100n w=8u nf=8
    MPL1 (on op vreg VDD) pmos_core l=100n w=2u nf=2
    MPL2 (op on vreg VDD) pmos_core l=100n w=2u nf=2
    MPON (keep VSS on VDD) pmos_core l=100n w=1u nf=1
    MNON (keep VDD on VSS) nmos_core l=100n w=1u nf=1
    MK (z keep VSS VSS) nmos_core l=100n w=1u nf=1
ends dcell

subckt fcota VDD VSS inp inn out pb pc nc nb
    MT (tail nb VSS VSS) nmos_core l=200n w=4u nf=4
    MIP (fa inp tail VSS) nmos_core l=100n w=8u nf=8
    MIN (fb inn tail VSS) nmos_core l=100n w=8u nf=8
    MPA (fa pb VDD VDD) pmos_core l=200n w=6u nf=6
    MPB (fb pb VDD VDD) pmos_core l=200n w=6u nf=6
    MCA (x pc fa VDD) pmos_core l=100n w=4u nf=4
    MCB (out pc fb VDD) pmos_core l=100n w=4u nf=4
    MNCA (x nc ya VSS) nmos_core l=100n w=2u nf=2
    MNCB (out nc yb VSS) nmos_core l=100n w=2u nf=2
    MNA (ya x VSS VSS) nmos_core l=200n w=2u nf=2
    MNB (yb x VSS VSS) nmos_core l=200n w=2u nf=2
ends fcota

subckt open VDD VSS inp inn pb nb g1 g2 g3 g4 s1 s2 s3 s4
    MA (da inp t VSS) nmos_core l=100n w=2u nf=4
    MB (db inn t VSS) nmos_core l=100n w=2u nf=4
    MT (t nb VSS VSS) nmos_core l=200n w=4u nf=4
    MLA (da pb VDD VDD) pmos_core l=200n w=2u nf=2
    MLB (db pb VDD VDD) pmos_core l=200n w=3u nf=3
    M1 (da g1 s1 VSS) nmos_core l=100n w=1u nf=1
    M2 (da g2 s2 VSS) nmos_core l=100n w=1u nf=1
    M3 (db g3 s3 VSS) nmos_core l=100n w=1u nf=1
    M4 (db g4 s4 VSS) nmos_core l=100n w=1u nf=1
ends open

subckt inv VSS VDD in out
    MP (out in VDD VDD) pmos_core l=100n w=2u nf=2
    MN (out in VSS VSS) nmos_core l=100n w=1u nf=1
ends inv

subckt pdbuf VSS VDD inp inn outp outn
    I1 (VSS VDD inp a) inv
    I2 (VSS VDD inn b) inv
    I3 (VSS VDD a b) inv
    I4 (VSS VDD b a) inv
    I5 (VSS VDD a outn) inv
    I6 (VSS VDD b outp) inv
ends pdbuf

subckt chain VSS VDD ck ckb qp qn vbp vbn
    I1 (VSS VDD ck a) inv
    I2 (VSS VDD ckb b) inv
    I3 (VSS VDD a qn) inv
    I4 (VSS VDD b qp) inv
    MBP (qp vbp VDD VDD) pmos_core l=200n w=1u nf=1
    MBN (qn vbn VSS VSS) nmos_core l=200n w=1u nf=1
ends chain

subckt c2mos VSS VDD d ck ckb q
    MP1 (x d VDD VDD) pmos_core l=100n w=2u nf=2
    MP2 (q ckb x VDD) pmos_core l=100n w=2u nf=2
    MN2 (q ck y VSS) nmos_core l=100n w=1u nf=1
    MN1 (y d VSS VSS) nmos_core l=100n w=1u nf=1
ends c2mos

subckt bus VDD VSS inp inn pb pc pd
    MA (da\<1\> inp t VSS) nmos_core l=100n w=2u nf=4
    MB (db\<1\> inn t VSS) nmos_core l=100n w=2u nf=4
    ML\<1\> (da\<1\> pb VDD VDD) pmos_core l=200n w=2u nf=2
    MR\<1\> (db\<1\> pb VDD VDD) pmos_core l=200n w=2u nf=2
    ML\<2\> (da\<2\> pb VDD VDD) pmos_core l=200n w=2u nf=2
    MR\<2\> (db\<2\> pb VDD VDD) pmos_core l=200n w=2u nf=2
    MC (da\<2\> pc da\<1\> VSS) nmos_core l=100n w=2u nf=4
    MD (db\<2\> pc db\<1\> VSS) nmos_core l=100n w=2u nf=4
    MT (t nbi VSS VSS) nmos_core l=200n w=4u nf=4
    MPD (nx pd nbi VSS) nmos_core l=100n w=1u nf=1
    MREF (nx nbi VSS VSS) nmos_core l=200n w=4u nf=4
ends bus
"""


class TestRolesAndConstraints(unittest.TestCase):
    """`roles` and `constraints` on the synthetic toys: each test is a case that must be labelled correctly."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.nl = os.path.join(cls.tmp.name, "input.scs")
        cls.ota = os.path.join(cls.tmp.name, "ota.scs")
        for path, text in ((cls.nl, NETLIST), (cls.ota, OTA)):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @staticmethod
    def section(out, title):
        """Body of the '## <title>...' section of the output."""
        for part in out.split("\n## ")[1:]:
            if part.startswith(title):
                return part.split("\n", 1)[1] if "\n" in part else ""
        return ""

    def test_constraints_pairs_are_wired_as_pairs_and_equal(self):
        out = run("constraints", self.nl, "ctle").stdout
        pairs = set(re.findall(r"PAIR \((\w+), (\w+)\)", out))
        self.assertEqual(pairs, {("M1", "M2"),                       # degenerated input pair
                                 ("MT1", "MT2"),                     # tails on one bias gate, drains on the two sides
                                 ("RL1", "RL2")})                    # passives are matched too
        nets = set(re.findall(r"DIFF_NET \((\w+), (\w+)\)", out))
        self.assertEqual(nets, {("inn", "inp"), ("outn", "outp"), ("src1", "src2")})   # no bias net in it
        self.assertIn("## Symmetry Warnings: 0", out)
        self.assertIn("MIRROR gate=ibias (MT1 x4, MT2 x4, MREF x4) reference MREF", out)
        self.assertIn("AXIS RS", out)                                 # joins the two sources: on the centre line
        self.assertIn("AXIS CS", out)
        rest = self.section(out, "Not paired and in no group")
        self.assertIn("CB", rest)                                     # what the search did not pair is named, not dropped
        self.assertNotIn("MREF", rest)                                # it is in the mirror group
        self.assertIn("It does not mean 'needs no matching'", rest)
        self.assertIn("this is evidence, not the constraint list", out)
        out = run("constraints", self.nl, "cml_latch").stdout
        self.assertEqual(set(re.findall(r"PAIR \((\w+), (\w+)\)", out)),
                         {("MD1", "MD2"), ("MX1", "MX2"), ("MC1", "MC2"), ("RL1", "RL2")})
        self.assertIn("PAIR (MX1, MX2)  [wired as a pair: cross-coupled]", out)
        self.assertIn("AXIS MEQ", out)                                # joins the two outputs: on the centre line
        self.assertEqual(set(re.findall(r"DIFF_NET \((\w+), (\w+)\)", out)), {("ck", "ckb"), ("dn", "dp"), ("qn", "qp"), ("ta", "tb")})
        self.assertIn("## Symmetry Warnings: 0", out)

    def test_constraints_unequal_pair_is_a_warning_not_a_pair(self):
        out = run("constraints", self.ota, "skew").stdout
        self.assertIn("## Symmetric pairs (common-centroid / matched orientation): 0", out)
        self.assertIn("WARNING: MA vs MB: wired as a pair: common source, but not the same device", out)
        out = run("constraints", self.ota, "ota").stdout
        self.assertEqual(re.findall(r"PAIR \((\w+), (\w+)\)", out), [("M1", "M2"), ("M3", "M4")])   # input pair and its mirror load
        self.assertIn("MIRROR gate=nb (MT x4, MRB x4, M7 x4) reference MRB, diode-connected through series device MRC", out)
        self.assertIn("## Symmetry Warnings: 0", out)

    def test_constraints_follow_the_symmetry_to_loads_cascodes_and_mirrors(self):
        """A folded cascode: every matched pair is listed, not only the input pair, and the rest is named."""
        out = run("constraints", self.ota, "fcota").stdout
        self.assertEqual(re.findall(r"PAIR \((\w+), (\w+)\)", out),
                         [("MIP", "MIN"), ("MPA", "MPB"), ("MCA", "MCB"), ("MNCA", "MNCB"), ("MNA", "MNB")])
        self.assertIn("MIRROR gate=x (MNA x2, MNB x2) reference MNA, diode-connected through series device MNCA", out)
        self.assertIn("GROUP gate=pb (MPA x6, MPB x6)", out)
        self.assertEqual(set(re.findall(r"DIFF_NET \((\w+), (\w+)\)", out)), {("fa", "fb"), ("inn", "inp"), ("out", "x"), ("ya", "yb")})
        self.assertIn("## Symmetry Warnings: 0", out)
        self.assertEqual(self.section(out, "Not paired and in no group").split("\n")[0].strip(), "MT")
        roles = run("roles", self.ota, "fcota").stdout
        self.assertIn("[N-mirror 1x] ref MNA -> out MNB (gate=x, out_drain=yb, ref diode-connected through series device MNCA)", roles)
        self.assertIn("## No Label: 1 of 11 transistors\n  MT\n", roles)        # an unlabelled device is named, not dropped

    def test_constraints_on_a_block_made_of_cells(self):
        """A pseudo-differential path built from cell instances: cells are paired, and the output says how to go deeper."""
        out = run("constraints", self.ota, "pdbuf").stdout
        self.assertEqual(re.findall(r"PAIR \((\w+), (\w+)\)", out), [("I1", "I2"), ("I3", "I4"), ("I5", "I6")])
        self.assertIn("PAIR (I3, I4)  [wired as a pair: cross-coupled cells]", out)       # two inverters back to back
        self.assertRegex(out, r"NOTE: 6 device\(s\) at this level are cells.*Run again with --flatten")
        flat = run("constraints", self.ota, "pdbuf", "--flatten").stdout
        self.assertEqual(len(re.findall(r"PAIR \(", flat)), 6)
        self.assertNotIn("--flatten", flat)
        none = run("constraints", self.ota, "lane_like", "--flatten")                     # unknown block: plain message
        self.assertNotIn("Traceback", none.stderr)

    def test_constraints_use_port_names_last_and_say_so(self):
        """Two parallel paths with no cross-coupling: only the port names ck / ckb say that they are a pair."""
        out = run("constraints", self.ota, "chain").stdout
        self.assertIn("PAIR (I1, I2)  [mirror image on ck / ckb, ports named as a pair: confirm]", out)
        self.assertIn("PAIR (I3, I4)  [mirror image on a / b, ports named as a pair: confirm]", out)   # the doubt is inherited
        nets = set(re.findall(r"DIFF_NET \((\w+), (\w+)\)", out))
        self.assertEqual(nets, {("ck", "ckb"), ("a", "b"), ("qn", "qp")})
        self.assertNotIn("vbn", "".join(map(str, nets)))          # vbp / vbn look like a pair by name; no equal devices hang on them
        wired = run("constraints", self.ota, "fcota").stdout
        self.assertNotIn("named as a pair", wired)                # wiring evidence is not relabelled

    def test_bus_bits_are_one_line_and_a_mirror_reference_behind_a_switch(self):
        out = run("constraints", self.ota, "bus").stdout
        self.assertIn("PAIR (ML<1:2>, MR<1:2>) x2", out)
        self.assertEqual(len(re.findall(r"PAIR \(M[LR]", out)), 1)
        self.assertIn("MIRROR gate=nbi (MT x4, MREF x4) reference MREF, diode-connected through series device MPD", out)

    def test_roles_clocked_inverter_switches_are_not_cascodes(self):
        """Clocked-inverter switches are named as switches, not as cascodes."""
        out = run("roles", self.ota, "c2mos").stdout
        self.assertIn("in d -> out q: data devices MP1 + MN1, switches MP2 (gate=ckb) + MN2 (gate=ck)", out)
        self.assertNotIn("cascode]", out)
        self.assertNotIn("## No Label", out)
        self.assertIn("[P-cascode] MCA", run("roles", self.ota, "fcota").stdout)          # real cascodes stay

    def test_constraints_do_not_guess_when_the_wiring_does_not_decide(self):
        out = run("constraints", self.ota, "open").stdout
        self.assertEqual(re.findall(r"PAIR \((\w+), (\w+)\)", out), [("MA", "MB")])
        self.assertIn("WARNING: MLA vs MLB: mirror image on da / db, but not the same device", out)   # a skewed load is reported
        self.assertIn("CANDIDATE M1 with one of: M3, M4", out)                  # two equal choices: left to the reader
        self.assertIn("CANDIDATE M2 with one of: M3, M4", out)

    def test_roles_cross_coupled_pair_is_not_an_input_stage(self):
        out = run("roles", self.nl, "cml_latch").stdout
        inputs = self.section(out, "Differential Input")
        self.assertIn("[PRIMARY INPUT STAGE, common-source] MD1 + MD2", inputs)
        self.assertIn("[PRIMARY INPUT STAGE, common-source] MC1 + MC2", inputs)           # the clock pair
        self.assertNotRegex(inputs, r"\] MX1 \+ MX2")                                     # its gates are outputs
        self.assertIn("[CROSS-COUPLED] MX1 + MX2 (N): nets qn / qp, common source tb", self.section(out, "Cross-Coupled Pairs"))
        self.assertNotIn("Cascode Stacks", out)                                           # pairs on their own tail nodes
        self.assertIn("[BRIDGE SWITCH] MEQ (N, gate=eq) joins qp and qn", out)            # a switch across the outputs
        self.assertTrue(out.rstrip().endswith("Confirm sign, gain and bias by simulation."))

    def test_roles_degenerated_input_pair_and_stage_ranking(self):
        out = run("roles", self.nl, "ctle").stdout
        self.assertIn("[PRIMARY INPUT STAGE, RC-degenerated] M1 + M2", self.section(out, "Differential Input"))
        self.assertNotIn("Series-RC Compensation", out)                                   # RS + CS is source degeneration
        out = run("roles", self.nl, "eq_chain", "--flatten").stdout
        inputs = self.section(out, "Differential Input")
        self.assertIn("[PRIMARY INPUT STAGE, RC-degenerated] X1.M1 + X1.M2", inputs)       # gates on the block's ports
        self.assertIn("[INTERNAL DIFF STAGE, RC-degenerated] X2.M1 + X2.M2", inputs)       # gates on internal nets
        self.assertIn("[P-mirror 4x] ref XB.MREF", out)                                   # parallel unit cells merged
        self.assertIn("[P-mirror 2x] ref XB.MREF", out)

    def test_roles_cascodes_off_devices_and_high_z(self):
        out = run("roles", self.ota, "ota").stdout
        self.assertIn("[PRIMARY INPUT STAGE, common-source] M1 + M2 (N): gates inp/inn -> drains n1/n2, tail=tail, tail_src=MT", out)
        stacks = self.section(out, "Cascode Stacks")
        self.assertEqual(re.findall(r"cascode\] (\w+) .* stacked on (\w+)", stacks), [("MRC", "MRB"), ("M7C", "M7")])
        self.assertIn("[OFF] MOFF (N, gate=VSS)", out)                                    # gate on ground: not a cascode
        self.assertIn("RZ + CC between n2 and out (internal node nz)", out)               # a true Miller branch stays
        self.assertNotIn("[HIGH-Z]", out)       # nb: diode through the cascode; enb: output of an inverter
        out = run("roles", self.ota, "hiz").stdout
        self.assertIn("[HIGH-Z] x:", out)       # two opposing drains with different gates are still reported

    def test_latch_device_next_to_an_input_device_on_one_source(self):
        """A delay cell whose main pair and cross-coupled pair share one regulated source node."""
        out = run("roles", self.ota, "dcell").stdout
        inputs = self.section(out, "Differential Input")
        self.assertEqual(len(inputs.strip().splitlines()), 1, inputs)
        self.assertIn("[PRIMARY INPUT STAGE, common-source] MPM1 + MPM2", inputs)
        self.assertIn("[CROSS-COUPLED] MPL1 + MPL2", out)
        self.assertNotIn("[HIGH-Z] keep", out)  # behind a switch that is always closed: it follows the net `on`
        out = run("constraints", self.ota, "dcell").stdout
        self.assertEqual(set(re.findall(r"PAIR \((\w+), (\w+)\)", out)), {("MPM1", "MPM2"), ("MPL1", "MPL2")})
        self.assertIn("## Symmetry Warnings: 0", out)

    def test_flattened_block_of_thousands_of_devices_is_fast(self):
        """A flattened block of thousands of devices must stay fast (no all-pairs comparison)."""
        rows = ["subckt big VDD VSS ck ckb"]
        for k in range(4000):
            rows.append(f"    MN{k} (n{k} n{k - 1 if k else 'ck'} VSS VSS) nmos_core l=100n w=1u nf=2")
            rows.append(f"    MP{k} (n{k} n{k - 1 if k else 'ck'} VDD VDD) pmos_core l=100n w=2u nf=2")
        path = os.path.join(self.tmp.name, "big.scs")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(rows + ["ends big", ""]))
        import time
        for cmd in ("roles", "constraints"):
            start = time.time()
            r = run(cmd, path, "big")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertLess(time.time() - start, 20, cmd)
        self.assertNotIn("[HIGH-Z]", run("roles", path, "big").stdout)


class TestAnatomyCards(unittest.TestCase):
    def test_privacy_pattern(self):
        text = read(os.path.join(HERE, "..", "check_skill.py"))
        pattern = re.search(r'ABSOLUTE_SIZE = re\.compile\(r"(.+)"\)', text).group(1)
        private = re.compile(pattern)
        for bad in ("l=100n w=1.2u", "w=2u", "l=400n"):
            self.assertTrue(private.search(bad), bad)
        for ok in ("10 uA into 4 segments", "5 fF", "L = 2 Lmin", "20 mV", "1 : 30 mirror", "0.7 UI", "24 units",
                   "nmos_core", "a 2-unit mirror"):
            self.assertFalse(private.search(ok), ok)

    def test_private_patterns_file_extends_the_card_check(self):
        """check_skill.py --patterns FILE adds the regular expressions in FILE (any case) to the absolute-size rule.
        A hit names the line but not the matched text. The invented pattern here
        matches a heading that every anatomy card has."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "patterns.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("# invented\n\nrole in THE link\n")
            r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(HERE, "..", "check_skill.py"), "--patterns", path],
                               capture_output=True, cwd=os.path.normpath(os.path.join(HERE, "..", "..")), **UTF8)
        hits = [ln for ln in r.stdout.splitlines() if ln.endswith(": matches a private pattern")]
        self.assertEqual(r.returncode, 1, r.stdout[-2000:] + r.stderr)
        self.assertTrue([ln for ln in hits if ln.startswith("ERROR [serdes-circuit-anatomy] references/tx/")], r.stdout[-2000:])
        self.assertTrue(all(ln.startswith("ERROR [serdes-circuit-anatomy] ") for ln in hits), hits[:3])
        self.assertNotIn("Role in the link", r.stdout)

    def test_every_card_is_routed_from_skill_md(self):
        skill_md = read(os.path.join(SKILL, "SKILL.md"))
        for folder in ("tx", "rx", "pll", "common", "method", "patterns"):
            for f in os.listdir(os.path.join(SKILL, "references", folder)):
                self.assertIn(f"references/{folder}/{f}", skill_md, f)

    def test_pattern_numbers_used_in_cards_exist(self):
        folder = os.path.join(SKILL, "references", "patterns")
        patterns = "\n".join(read(os.path.join(folder, f)) for f in sorted(os.listdir(folder)))
        found = re.findall(r"^## (P\d+)\.", patterns, re.M)
        defined = set(found)
        self.assertEqual(len(found), len(defined), "a pattern number is defined twice")
        self.assertGreaterEqual(len(defined), 22)
        for d, _, files in os.walk(os.path.join(SKILL, "references")):
            for f in files:
                body = read(os.path.join(d, f))
                for p in set(re.findall(r"\b[Pp]attern (P\d+)\b", body)):
                    self.assertIn(p, defined, f"{f}: {p}")

    def test_doc_commands_use_real_subcommands(self):
        helptext = run("-h").stdout
        subs = set(re.search(r"\{([a-z,]+)\}", helptext).group(1).split(","))
        self.assertEqual(subs, {"list", "tree", "show", "nets", "find", "count", "roles", "constraints", "equiv"})
        for d, _, files in os.walk(SKILL):
            for f in files:
                if f.endswith(".md"):
                    body = read(os.path.join(d, f))
                    for cmd in re.findall(r"netlist_anatomy\.py ([a-z]+) ", body):
                        self.assertIn(cmd, subs, f"{f}: {cmd}")


class TestAnatomySearch(unittest.TestCase):
    QUERIES = [
        ("DFE summer tap cell current summing node", "dfe_summer_anatomy.md"),
        ("CTLE zero frequency source degeneration capacitor", "ctle_anatomy.md"),
        ("TX driver slice segment impedance trim", "sst_driver_slice.md"),
        ("TX clock path duty cycle corrector sense loop", "tx_clock_path_dcc.md"),
        ("slicer first DFE tap switched reference", "slicer_first_tap_anatomy.md"),
        ("phase interpolator current steering mixer weight DAC", "phase_interpolator_anatomy.md"),
        ("on-chip LDO error amplifier pass device load capacitor", "ldo_anatomy.md"),
        ("bias distribution level shifter supply valid", "bias_and_level_shift.md"),
        ("how to study a reference netlist and write an anatomy card", "reading_a_reference_netlist.md"),
        ("TX output receiver detect common-mode hold", "tx_output_auxiliaries.md"),
        ("TX driver slice final 2:1 mux", "sst_driver_slice.md"),
        ("DFE summer offset correction current", "dfe_summer_anatomy.md"),
        ("CTLE gm stage offset correction current", "ctle_anatomy.md"),
        ("half-rate DFE summer taps from the other parity", "dfe_summer_anatomy.md"),
        ("reading mistakes to check before writing a card", "reading_a_reference_netlist.md"),
        ("LC VCO capacitor bank switch varactor", "lc_vco_anatomy.md"),
        ("LC VCO amplitude detector replica", "lc_vco_anatomy.md"),
        ("charge pump current steering dummy branch replica", "pfd_charge_pump_anatomy.md"),
        ("PFD reset delay dead zone", "pfd_charge_pump_anatomy.md"),
        ("PLL loop filter zero resistor open-loop preset", "loop_filter_anatomy.md"),
        ("programmable feedback divider modulus chain", "pll_dividers_anatomy.md"),
        ("current-mode divide-by-2 sampling pair holding pair", "pll_dividers_anatomy.md"),
        ("clock distribution line driver to the lanes", "clock_distribution_driver.md"),
        ("bandgap master bias current reference trim", "bandgap_master_bias_anatomy.md"),
        ("power-on reset supply monitor hysteresis comparator", "power_on_reset_anatomy.md"),
        ("clock generator start sequence band selection", "pll_chain_map.md"),
        ("feedback loop closed in the parent cell", "clock_generator_patterns.md"),
    ]

    def test_every_clock_generator_card_has_a_search_query(self):
        expected = {name for _, name in self.QUERIES}
        for f in os.listdir(os.path.join(SKILL, "references", "pll")):
            self.assertIn(f, expected, f"add a QUERIES entry for {f}")

    def test_cards_are_found_from_the_methodology_search_tool(self):
        ss = load(os.path.join(SKILLS, "analog-design-methodology", "scripts", "skill_search.py"), "skill_search_t")
        roots = ss.sibling_skills(ss.OWN_SKILL)
        self.assertTrue(any(os.path.basename(r) == "serdes-circuit-anatomy" for r in roots))
        sections = ss.load_corpus(roots)
        missed = []
        for query, expected in self.QUERIES:
            names = [os.path.basename(h.section.path) for h in ss.search(sections, query, top=3)]
            if expected not in names:
                missed.append(f"{query!r}: expected {expected}, got {names}")
        self.assertEqual(missed, [], "\n" + "\n".join(missed))


if __name__ == "__main__":
    unittest.main()
