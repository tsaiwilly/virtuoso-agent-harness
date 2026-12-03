"""Offline tests for scripts/skill_search.py (section-level keyword retrieval over the skill files).

Two groups:
 1. unit tests on a small synthetic skill folder (chunking, ranking, aliases, filters, CLI)
 2. retrieval-quality tests on the real skills: every golden query must return the expected
    file within the first three results. Add a line here whenever a model fails to find a card.
"""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.normpath(os.path.join(HERE, "..", "..", "skills"))
ANALOG = os.path.join(SKILLS, "analog-design-methodology")
SCRIPT = os.path.join(ANALOG, "scripts", "skill_search.py")
sys.path.insert(0, os.path.join(ANALOG, "scripts"))
import skill_search as ss  # noqa: E402

# Child processes always write UTF-8 and the parent always decodes UTF-8, whatever the console code page
# (UTF-8 or a legacy ANSI/DBCS page) or PYTHONIOENCODING/PYTHONUTF8 of the terminal that runs the tests.
UTF8 = dict(encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))

OTA = """# Two-stage OTA

Intro text about the amplifier.

## Sizing procedure

1. Pick the compensation capacitor.

```text
## this line is inside a code fence and is not a heading
```

## Device-by-device tuning

| Device | Sets | W up |
|---|---|---|
| M6 | second-stage gm, phase margin | pole p2 moves out |

### Tuning order

1. Operating point first.

## Debug table

Low phase margin: raise gm6.
"""

LDO = """# LDO regulator

## Sizing procedure

Size the pass device for dropout.

## Debug table

Ringing on load step: check the loop.
"""

SKILL = """---
name: demo
description: "Use when testing."
---

# Demo skill

Read the cards.
"""


def make_skill(root, name="demo"):
    d = os.path.join(root, name)
    os.makedirs(os.path.join(d, "references", "blocks"))
    os.makedirs(os.path.join(d, "references", "serdes"))
    for rel, body in (("SKILL.md", SKILL), ("references/blocks/ota.md", OTA), ("references/serdes/ldo.md", LDO)):
        with open(os.path.join(d, *rel.split("/")), "w", encoding="utf-8") as fh:
            fh.write(body)
    return d


def run_main(argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = ss.main(argv)
    return code, buf.getvalue()


class TestChunking(unittest.TestCase):
    def test_sections_and_heading_paths(self):
        secs = ss.split_sections(OTA)
        paths = [" > ".join(s.headings) for s in secs]
        self.assertEqual(paths, [
            "Two-stage OTA",
            "Two-stage OTA > Sizing procedure",
            "Two-stage OTA > Device-by-device tuning",
            "Two-stage OTA > Device-by-device tuning > Tuning order",
            "Two-stage OTA > Debug table",
        ])

    def test_code_fence_is_not_a_heading(self):
        sizing = [s for s in ss.split_sections(OTA) if s.headings[-1] == "Sizing procedure"][0]
        self.assertIn("inside a code fence", sizing.text)

    def test_frontmatter_is_skipped(self):
        secs = ss.split_sections(SKILL)
        self.assertEqual([s.headings[-1] for s in secs], ["Demo skill"])
        self.assertNotIn("description:", secs[0].text)

    def test_line_numbers_point_at_the_heading(self):
        tuning = [s for s in ss.split_sections(OTA) if s.headings[-1] == "Device-by-device tuning"][0]
        self.assertEqual(OTA.splitlines()[tuning.line - 1], "## Device-by-device tuning")


class TestTokens(unittest.TestCase):
    def test_tokenize_lowercases_and_splits(self):
        self.assertEqual(ss.tokenize("gm/ID of M6, Phase-Margin"), ["gm", "id", "of", "m6", "phase", "margin"])

    def test_plural_is_folded(self):
        self.assertEqual(ss.tokenize("corners"), ss.tokenize("corner"))
        self.assertEqual(ss.tokenize("loss"), ["loss"])

    def test_alias_expansion(self):
        self.assertIn("margin", ss.expand_query("PM"))
        self.assertIn("bandwidth", ss.expand_query("BW too low"))
        self.assertIn("margin", ss.expand_query("相位裕度不夠"))
        self.assertIn("jitter", ss.expand_query("抖動"))


class TestSearch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.skill = make_skill(self.tmp.name)
        self.corpus = ss.load_corpus([self.skill])

    def tearDown(self):
        self.tmp.cleanup()

    def test_categories(self):
        self.assertEqual(sorted({s.category for s in self.corpus}), ["blocks", "serdes", "skill"])

    def test_exact_token_ranks_its_section_first(self):
        hits = ss.search(self.corpus, "M6 pole")
        self.assertEqual(hits[0].section.headings[-1], "Device-by-device tuning")
        self.assertTrue(any("M6" in line for line in hits[0].snippets))

    def test_heading_match_beats_body_mention(self):
        hits = ss.search(self.corpus, "debug table phase margin")
        self.assertEqual(hits[0].section.path, "references/blocks/ota.md")
        self.assertEqual(hits[0].section.headings[-1], "Debug table")

    def test_alias_query_finds_section(self):
        hits = ss.search(self.corpus, "PM")
        self.assertEqual(hits[0].section.path, "references/blocks/ota.md")

    def test_category_filter(self):
        hits = ss.search(self.corpus, "sizing procedure", category="serdes")
        self.assertTrue(hits)
        self.assertTrue(all(h.section.path == "references/serdes/ldo.md" for h in hits))

    def test_no_match_returns_empty(self):
        self.assertEqual(ss.search(self.corpus, "zzzunknownword"), [])

    def test_results_are_deterministic(self):
        a = [(h.section.path, h.section.headings) for h in ss.search(self.corpus, "sizing procedure")]
        b = [(h.section.path, h.section.headings) for h in ss.search(self.corpus, "sizing procedure")]
        self.assertEqual(a, b)


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.skill = make_skill(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_prints_categories_and_files(self):
        code, out = run_main(["--skill-dir", self.skill, "list"])
        self.assertEqual(code, 0)
        for text in ("blocks", "serdes", "references/blocks/ota.md", "Two-stage OTA"):
            self.assertIn(text, out)

    def test_search_prints_path_heading_and_show_command(self):
        code, out = run_main(["--skill-dir", self.skill, "search", "phase", "margin", "M6"])
        self.assertEqual(code, 0)
        self.assertIn("references/blocks/ota.md > Device-by-device tuning", out)
        self.assertIn('show references/blocks/ota.md --section "Device-by-device tuning"', out)

    def test_search_without_match_exits_1_and_points_to_list(self):
        code, out = run_main(["--skill-dir", self.skill, "search", "zzzunknownword"])
        self.assertEqual(code, 1)
        self.assertIn("list", out)

    def test_unknown_category_exits_2_and_names_the_valid_ones(self):
        code, out = run_main(["--skill-dir", self.skill, "search", "sizing", "--category", "nope"])
        self.assertEqual(code, 2)
        self.assertIn("blocks", out)

    def test_show_outline(self):
        code, out = run_main(["--skill-dir", self.skill, "show", "references/blocks/ota.md"])
        self.assertEqual(code, 0)
        self.assertIn("Device-by-device tuning", out)
        self.assertIn("Tuning order", out)
        self.assertNotIn("second-stage gm", out)  # outline only, no body

    def test_show_section_includes_subsections_only(self):
        code, out = run_main(["--skill-dir", self.skill, "show", "references/blocks/ota.md", "--section", "device-by-device"])
        self.assertEqual(code, 0)
        self.assertIn("second-stage gm", out)
        self.assertIn("Operating point first", out)  # the ### subsection belongs to it
        self.assertNotIn("raise gm6", out)  # next ## section does not

    def test_show_unknown_section_lists_headings(self):
        code, out = run_main(["--skill-dir", self.skill, "show", "references/blocks/ota.md", "--section", "nope"])
        self.assertEqual(code, 2)
        self.assertIn("Debug table", out)

    def test_show_rejects_paths_outside_the_skill(self):
        code, _ = run_main(["--skill-dir", self.skill, "show", "../../secret.md"])
        self.assertEqual(code, 2)

    def test_ascii_output_on_legacy_consoles(self):
        self.assertEqual(ss.to_ascii("gm ↑ → p2 ≥ 2·GBW, 10 µm ± 5 %"), "gm up -> p2 >= 2*GBW, 10 um +/- 5 %")


GOLDEN = [
    # (query, expected file within the first three results, search all sibling skills?)
    ("which transistor to resize for phase margin two-stage miller", "ota_two_stage_miller.md", False),
    ("PM too low two stage op-amp", "ota_two_stage_miller.md", False),
    ("output swing folded cascode headroom", "ota_folded_cascode.md", False),
    ("W up at fixed current what happens to gm and Vdsat", "sizing_tuning_rules.md", False),
    ("current-defined or voltage-defined device", "sizing_tuning_rules.md", False),
    ("DFE tap weight DAC differential P/N outputs", "current_dac.md", False),
    ("SS-LMS dLev eye height DAC", "current_dac.md", False),
    ("phase interpolator uniform steps across corners", "phase_interpolator.md", False),
    ("bootstrapped switch glitch track and hold", "sample_hold_switch.md", False),
    ("T-coil ESD capacitance bandwidth", "rx_frontend_passive.md", False),
    ("CTLE negative capacitance peaking", "ctle.md", False),
    ("CTLE linearity compression", "ctle.md", False),
    ("VGA gain steps", "vga.md", False),
    ("h1 tap timing loop unrolling", "dfe_summer.md", False),
    ("slicer offset noise BER", "slicer_ber.md", False),
    ("TX FFE driver swing de-emphasis", "tx_ffe_driver.md", False),
    ("CDR Kp Ki latency jitter tolerance", "cdr.md", False),
    ("PLL charge pump loop filter phase margin", "pll.md", False),
    ("single-ended Vref S2D DDR", "single_ended_rx.md", False),
    ("LDO load transient PSRR", "ldo.md", False),
    ("bandgap temperature coefficient trim", "bandgap.md", False),
    ("dcmatch Monte Carlo current mirror mismatch", "bias_current_reference.md", False),
    ("StrongARM comparator offset kickback", "comparator_strongarm.md", False),
    ("gm/ID choose L W new transistor", "gmid_cheatsheet.md", False),
    ("margin target THIN OVER good enough", "good_design_criteria.md", False),
    ("相位裕度不夠 two-stage", "ota_two_stage_miller.md", False),
    ("PCIe differential link budget", "link_architecture.md", False),
    ("Maestro read_results returns empty", "troubleshooting.md", True),
    ("operating point table ID within 30%", "results_handoff.md", True),
    ("stb loop gain probe testbench", "testbench_recipes.md", True),
    ("corner section temperature netlist", "spectre_standalone.md", True),
    # typical lookups
    ("build gm/ID lookup table from PDK", "gmid_cheatsheet.md", False),
    ("low supply headroom input common mode range", "gmid_cheatsheet.md", False),
    ("phase margin negative stb loop gain", "maestro_expressions.md", True),
    ("dcmatch variation zero mismatch statistics", "spectre_standalone.md", True),
    ("stb option keys Maestro analysis", "maestro.md", True),
    ("total width wrong finger width fingers callback", "dut_and_symbol.md", True),
    ("parameters without a value design variables netlist", "spectre_standalone.md", True),
    ("run netlist classic spectre verdict", "spectre_standalone.md", True),
    ("design variable replaced by model file parameter same name", "troubleshooting.md", True),
    ("Monte Carlo samples in another operating state start-up", "matching_layout.md", True),
    ("phase noise dBc pss pnoise jitter result", "spectre_standalone.md", True),
    ("gain depends on drain voltage table gm_gds", "gmid_cheatsheet.md", False),
    ("error amplifier input common-mode range LDO minimum VIN", "ldo.md", False),
    ("clock duty cycle frequency measure waveform", "clocking_datapath_timing.md", False),
    ("input and output common mode differ feedback DC source", "ota_folded_cascode.md", False),
    # clock-generator anatomy cards
    ("loop polarity which input raises control voltage", "pfd_charge_pump_anatomy.md", True),
    ("Kvco sign control voltage frequency falls", "lc_vco_anatomy.md", True),
    ("loop filter open-loop preset control voltage band selection", "loop_filter_anatomy.md", True),
    ("start sequence enable order bandgap currents regulators", "pll_chain_map.md", True),
    # block cards and calculators
    ("reversed nested miller RNMC damping zeta pole pair", "ota_multistage_cmfb.md", False),
    ("gain boosted rail to rail multistage CMFB", "ota_multistage_cmfb.md", False),
    ("SAR ADC CDAC unit capacitor matching reference settling", "adc_sar_deltasigma.md", False),
    ("Delta Sigma modulator DWA oversampling", "adc_sar_deltasigma.md", False),
    ("photodiode transimpedance amplifier TIA feedback capacitor Cf", "filters_tia_sc.md", False),
    ("switched capacitor bottom plate early clock phi1e", "filters_tia_sc.md", False),
    ("LC VCO startup voltage limited phase noise FoM", "oscillator_vco.md", False),
    ("charge pump slow switching fast switching R_SSL R_FSL", "dcdc_chargepump_levelshifter.md", False),
    ("cross domain level shifter contention FS cold VDDL", "dcdc_chargepump_levelshifter.md", False),
    ("Morris elementary effects mu_star sigma global screening", "circuit_reasoning_engine.md", False),
    ("trap tie NMOS bulk to source", "proven_methods.md", False),
    ("Touchstone s4p port pairing Sdd21 passivity", "channel_and_ctle.md", False),
    ("triangle symbol OP slicer functional hierarchy", "hierarchy_and_symbols.md", True),
    # advanced OTA, comparator, reference and RF topologies
    ("recycling folded cascode RFC Monticelli Class-AB", "ota_classab_rfc_dynamic.md", False),
    ("floating inverter amplifier FIA reservoir capacitor ringamp", "ota_classab_rfc_dynamic.md", False),
    ("chopper CCIA ripple reduction loop RRL NEF neural", "precision_instrumentation_chopper.md", False),
    ("Banba sub-1V bandgap subthreshold CMOS reference FVF capless LDO", "sub1v_references_fvf_ldo.md", False),
    ("double-tail comparator offset canceling sense amplifier", "dynamic_comparators_senseamp.md", False),
    ("inductively degenerated cascode LNA noise canceling passive mixer", "rf_lna_mixer_pa.md", False),
    ("schematic import digitization polarity bug unsized critique", "analog_canvas_mastery.md", True),
    # SerDes receivers, adaptation and topology invention
    ("PAM4 ADC-based receiver time-interleaved SAR sequence detection", "adc_dsp_receiver.md", False),
    ("sub-sampling PLL SSPLL dead zone quadrature QEC JTF peaking", "sspll_quadrature_clocking.md", False),
    ("UCIe forwarded clock crosstalk cancellation LPO optical modulator", "ucie_d2d_optical_lpo.md", False),
    ("Mueller-Muller DFE deadlock SS-LMS adaptation COM", "adaptive_loops_com.md", False),
    ("orthogonal structural operators topology invention conservation wall", "self_evolving_invention.md", False),
    # clocking, VCO, Frac-N PLL, MDLL/ILCM, PI & hybrid CDR
    ("harmonic tank shaping common-mode resonance multi-core mode rejection VCO", "vco_harmonic_multicore_classf.md", False),
    ("fractional-N PLL DTC gain calibration near-integer spur", "fractional_pll_dtc_cascaded.md", False),
    ("MDLL subharmonic ILCM injection FTL reference spur false lock quadrature DLL", "mdll_ilcm_dll_clocking.md", False),
    ("integrating phase interpolator rotation spur", "phase_interpolator.md", False),
    ("PAM4 CDR low-latency proportional path jitter-attenuating retimer", "cdr.md", False),
    ("multi-stage Miller OTA polarity inversion SOA V_max passive quantization recalibration", "end_to_end_closed_loop.md", False),
    ("noVNC schZoomFit open_and_fit_schematic browser screenshot", "hierarchy_and_symbols.md", True),
]


class TestGoldenQueries(unittest.TestCase):
    """Retrieval quality on the real skills (recall@3)."""

    @classmethod
    def setUpClass(cls):
        cls.own = ss.load_corpus([ANALOG])
        cls.everything = ss.load_corpus(ss.sibling_skills(ANALOG))

    def test_expected_file_is_in_top_three(self):
        missed = []
        for query, expected, use_all in GOLDEN:
            hits = ss.search(self.everything if use_all else self.own, query, top=3)
            names = [os.path.basename(h.section.path) for h in hits]
            if expected not in names:
                missed.append(f"{query!r}: expected {expected}, got {names}")
        self.assertEqual(missed, [], "\n" + "\n".join(missed))

    def test_cli_runs_from_any_working_directory(self):
        with tempfile.TemporaryDirectory() as cwd:
            p = subprocess.run([sys.executable, SCRIPT, "search", "phase", "interpolator", "--top", "2"],
                               capture_output=True, **UTF8, cwd=cwd)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("references/serdes/phase_interpolator.md", p.stdout)

    def test_all_flag_reaches_the_sibling_skill(self):
        p = subprocess.run([sys.executable, SCRIPT, "search", "Maestro", "readback", "--all"], capture_output=True, **UTF8)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("@virtuoso-design-sim", p.stdout)


if __name__ == "__main__":
    unittest.main()
