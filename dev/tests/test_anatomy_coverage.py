"""Knowledge coverage of the serdes-circuit-anatomy cards.

Each probe is a question an agent should be able to answer from the cards, the card and the section where the
answer lives, and the terms that answer needs. A rewrite (for style or size) that drops one of those terms
from that section fails here, so knowledge cannot disappear silently. When a card is reworded on purpose, update the
probe's terms to the new wording; when a card is removed or split, move its probes.

Terms are compared without case, backticks or asterisks, with runs of white space folded.
"""
import os
import re
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CARDS = os.path.normpath(os.path.join(HERE, "..", "..", "skills", "serdes-circuit-anatomy", "references"))

# (question, card relative to references/, section heading, terms the answer needs)
PROBES = [
    # TX
    ("Why are large mux ratios used only at a low rate?", "tx/serializer_stages.md",
     "How the devices affect each other", ["low rate", "2:1", "slower node"]),
    ("What fixes a negative hold margin at a serializer rate change?", "tx/serializer_stages.md",
     "Build order for a new design", ["hold", "half-cycle latch", "delay cell"]),
    ("How is the driver impedance trimmed, and how does the driver go high impedance?", "tx/sst_driver_slice.md",
     "Devices and connections", ["impedance trim", "binary", "high impedance"]),
    ("What is the skeleton of the TX serializer?", "tx/tx_chain_map.md",
     "Signal path", ["K:1", "2:1"]),
    ("Where should the duty cycle be sensed, and why there?", "tx/tx_clock_path_dcc.md",
     "Devices and connections", ["duty sense", "last buffer", "pads"]),
    ("How does receiver detection work?", "tx/tx_output_auxiliaries.md",
     "Role in the link", ["receiver detect", "common mode", "step"]),
    # RX
    ("What sets the CTLE zero frequency?", "rx/ctle_anatomy.md",
     "Devices and connections", ["fz = 1/(2π·Rs·Cs)", "degeneration"]),
    ("Why does a TIA-loaded CTLE need matched sinks?", "rx/ctle_anatomy.md",
     "Devices and connections", ["I_tail/2", "RF carries no DC"]),
    ("Why sum DFE taps at a TIA virtual ground?", "rx/dfe_summer_anatomy.md",
     "Role in the link", ["virtual ground", "low-impedance summing node", "settling"]),
    ("What sets the linearity of a phase interpolator?", "rx/phase_interpolator_anatomy.md",
     "Critical nodes", ["interpolation filter", "staircase", "amplitude loss"]),
    ("In what order does the RX signal pass the blocks?", "rx/rx_chain_map.md",
     "Signal path", ["CTLE", "summer", "slicer"]),
    ("What common deserializer ratios are used?", "rx/rx_chain_map.md",
     "Signal path", ["16:1", "32:1"]),
    ("What does the input termination do besides terminating?", "rx/rx_input_termination.md",
     "Role in the link", ["trimmed 50", "common mode", "electrical idle"]),
    ("How can the first DFE tap be closed in time?", "rx/slicer_first_tap_anatomy.md",
     "Role in the link", ["first-tap options", "switched reference", "speculative"]),
    # PLL
    ("How does a lane clock driver reach a high-impedance state?", "pll/clock_distribution_driver.md",
     "One unit driver (one phase pair)", ["split gates", "park devices", "high impedance"]),
    ("How is the VCO frequency set coarse and fine?", "pll/lc_vco_anatomy.md",
     "Role in the link", ["binary capacitor bank", "coarse", "varactor"]),
    ("What sets the loop-filter zero and damping?", "pll/loop_filter_anatomy.md",
     "Devices and connections", ["R_s", "zero", "damping"]),
    ("How are the up and down currents matched?", "pll/pfd_charge_pump_anatomy.md",
     "Charge pump", ["replica", "imbalance"]),
    ("In what order must the clock generator start?", "pll/pll_chain_map.md",
     "Start sequence", ["bandgap", "currents", "regulators", "sequencer"]),
    ("How is the feedback ratio formed from 2/3 cells?", "pll/pll_dividers_anatomy.md",
     "Role in the link", ["N = P × (2^n + code)", "prescaler", "2/3"]),
    # Common
    ("Why use a current-mode bandgap?", "common/bandgap_master_bias_anatomy.md",
     "Role in the link", ["PTAT", "CTAT", "resistor ratio", "trims by tap"]),
    ("What keeps level shifters safe while supplies come up?", "common/bias_and_level_shift.md",
     "Devices and connections", ["supply valid", "defined level"]),
    ("Where is the LDO dominant pole, and what keeps the loop alive at no load?", "common/ldo_anatomy.md",
     "Devices and connections", ["dominant pole", "minimum load"]),
    ("How does a supply monitor avoid chattering on a slow ramp?", "common/power_on_reset_anatomy.md",
     "Devices and connections", ["hysteresis", "positive feedback"]),
    # Patterns and method
    ("Why does every injected current need an equal sink?", "patterns/recurring_circuit_patterns.md",
     "P3. Every injected current has an equal sink at the same node", ["sink", "ΔI × RF", "common-mode loop"]),
    ("What are the two bias styles and their trade-off?", "patterns/recurring_circuit_patterns.md",
     "P2. Bias style: bias from the regulated supply, or current sources from a higher supply",
     ["regulated supply", "higher supply", "headroom"]),
    ("How is oscillation amplitude measured robustly?", "patterns/clock_generator_patterns.md",
     "P22. Amplitude measured as the difference between a detector and its replica", ["detector", "replica"]),
    ("How should statements from a netlist be graded?", "method/reading_a_reference_netlist.md",
     "Rules", ["observed", "inferred", "to measure"]),
]


def _norm(text):
    text = text.replace("`", "").replace("*", "").replace("−", "-").replace("‑", "-")
    return re.sub(r"\s+", " ", text).lower()


def sections(text):
    """Heading (## or ###) -> normalised body up to the next heading of either level."""
    out, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"^#{2,3} (.+?)\s*$", line)
        if m:
            cur = m.group(1)
            out[cur] = []
        elif cur is not None:
            out[cur].append(line)
    return {k: _norm("\n".join(v)) for k, v in out.items()}


def missing_terms(cards_dir, probe):
    """Problems for one probe: a missing card or section, or each term absent from that section."""
    _question, card, section, terms = probe
    path = os.path.join(cards_dir, *card.split("/"))
    if not os.path.isfile(path):
        return [f"card {card} not found"]
    with open(path, encoding="utf-8") as fh:
        secs = sections(fh.read())
    if section not in secs:
        return [f"{card}: no section '{section}'"]
    return [f"{card} / {section}: missing '{t}'" for t in terms if _norm(t) not in secs[section]]


class TestAnatomyCoverage(unittest.TestCase):
    def test_every_probe_is_answered_where_expected(self):
        problems = []
        for probe in PROBES:
            for p in missing_terms(CARDS, probe):
                problems.append(f"{probe[0]} -> {p}")
        self.assertEqual(problems, [], "\n" + "\n".join(problems))

    def test_every_card_has_a_probe(self):
        cards = sorted(os.path.relpath(os.path.join(d, f), CARDS).replace(os.sep, "/")
                       for d, _, files in os.walk(CARDS) for f in files if f.endswith(".md"))
        probed = {p[1] for p in PROBES}
        self.assertEqual([c for c in cards if c not in probed], [])

    def test_a_dropped_term_is_caught(self):
        probe = next(p for p in PROBES if p[1] == "rx/ctle_anatomy.md")
        with tempfile.TemporaryDirectory() as tmp:
            copy = os.path.join(tmp, "references")
            shutil.copytree(CARDS, copy)
            path = os.path.join(copy, "rx", "ctle_anatomy.md")
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text.replace("fz = 1/(2π·Rs·Cs)", "the zero"))
            self.assertEqual(missing_terms(copy, probe),
                             ["rx/ctle_anatomy.md / Devices and connections: missing 'fz = 1/(2π·Rs·Cs)'"])

    def test_a_renamed_section_is_caught(self):
        probe = ("q", "rx/ctle_anatomy.md", "No such section", ["x"])
        self.assertEqual(missing_terms(CARDS, probe), ["rx/ctle_anatomy.md: no section 'No such section'"])


if __name__ == "__main__":
    unittest.main()
