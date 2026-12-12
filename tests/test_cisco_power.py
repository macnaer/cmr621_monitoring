"""Tests for the Cisco power supply plugin of this repository."""

import importlib.util
import io
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

PLUGIN_PATH = (
    Path(__file__).resolve().parents[1]
    / "bootstrap"
    / "plugins"
    / "check_cisco_power_cmr621.py"
)
SPEC = importlib.util.spec_from_file_location("check_cisco_power_cmr621", PLUGIN_PATH)
power = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(power)


def supply(index, state, name=None, description=""):
    """Build one power supply as read_power_supplies returns it."""
    return {
        "index": index,
        "name": name or "Power Supply Module {0}".format(index),
        "description": description,
        "state": state,
    }


class ParseWalkTests(unittest.TestCase):
    def test_integer_column_keeps_only_its_own_rows(self):
        output = "\n".join([
            ".1.3.6.1.2.1.47.1.1.1.1.5.1 = 3",
            ".1.3.6.1.2.1.47.1.1.1.1.5.13 = 6",
            ".1.3.6.1.2.1.47.1.1.1.1.5.1000 = 9",
            ".1.3.6.1.2.1.47.1.1.1.1.7.3 = \"Power Supply Module 0\"",
            "No Such Object available on this agent at this OID",
        ])
        values = power.parse_walk(output, power.ENTITY_CLASS)
        self.assertEqual(values, {1: "3", 13: "6", 1000: "9"})

    def test_string_values_keep_their_spaces(self):
        output = '.1.3.6.1.2.1.47.1.1.1.1.7.3 = "Power Supply Module 0"'
        values = power.parse_walk(output, power.ENTITY_NAME)
        self.assertEqual(power.clean_string(values[3]), "Power Supply Module 0")

    def test_non_numeric_integer_rows_are_skipped(self):
        self.assertEqual(power.parse_integer("2"), 2)
        self.assertEqual(power.parse_integer("INTEGER: 2"), 2)
        self.assertIsNone(power.parse_integer("No Such Instance"))


class ReadPowerSuppliesTests(unittest.TestCase):
    def test_only_fru_controlled_power_supplies_are_counted(self):
        columns = {
            power.ENTITY_CLASS: {1: "3", 2: "5", 3: "6", 13: "6", 22: "5"},
            power.ENTITY_NAME: {
                3: '"Power Supply Module 0"',
                13: '"Power Supply 0"',
                22: '"Power Supply Bay 1"',
            },
            power.ENTITY_DESCR: {3: '"250W AC Power Supply for Cisco ISR4430"'},
            power.FRU_OPER_STATE: {3: "2"},
        }

        def fake_walk(address, community, oid, timeout):
            return columns[oid]

        with mock.patch.object(power, "walk_column", side_effect=fake_walk):
            supplies = power.read_power_supplies(
                "10.7.0.101", "public", 5, time.monotonic() + 30)

        self.assertEqual(len(supplies), 1)
        self.assertEqual(supplies[0]["index"], 3)
        self.assertEqual(supplies[0]["name"], "Power Supply Module 0")
        self.assertEqual(
            supplies[0]["description"],
            "250W AC Power Supply for Cisco ISR4430")
        self.assertEqual(supplies[0]["state"], power.STATE_ON)

    def test_description_is_the_name_fallback(self):
        columns = {
            power.ENTITY_CLASS: {3: "6"},
            power.ENTITY_NAME: {},
            power.ENTITY_DESCR: {3: '"250W AC Power Supply for Cisco ISR4430"'},
            power.FRU_OPER_STATE: {3: "2"},
        }

        def fake_walk(address, community, oid, timeout):
            return columns[oid]

        with mock.patch.object(power, "walk_column", side_effect=fake_walk):
            supplies = power.read_power_supplies(
                "10.7.0.101", "public", 5, time.monotonic() + 30)

        self.assertEqual(supplies[0]["name"], "250W AC Power Supply for Cisco ISR4430")


class EvaluateTests(unittest.TestCase):
    def test_single_supply_on_is_ok_with_a_note(self):
        supplies = [supply(3, power.STATE_ON, "Power Supply Module 0")]
        state, counts = power.evaluate(supplies)
        self.assertEqual(state, power.OK)
        self.assertEqual(
            power.summarize(supplies, state, counts),
            "1 power supply on (Power Supply Module 0); "
            "single PSU, redundancy not available")
        self.assertEqual(
            power.performance_data(counts),
            "psu_total=1 psu_on=1 psu_off=0")

    def test_two_supplies_on_are_ok(self):
        supplies = [supply(3, power.STATE_ON), supply(4, power.STATE_ON)]
        state, counts = power.evaluate(supplies)
        self.assertEqual(state, power.OK)
        self.assertEqual(
            power.summarize(supplies, state, counts),
            "2 power supplies on (Power Supply Module 3, Power Supply Module 4)")

    def test_supply_off_is_critical(self):
        supplies = [supply(3, power.STATE_OFF, "Power Supply Module 0")]
        state, counts = power.evaluate(supplies)
        self.assertEqual(state, power.CRITICAL)
        self.assertEqual(
            power.summarize(supplies, state, counts),
            "Power Supply Module 0 off")
        self.assertEqual(
            power.performance_data(counts),
            "psu_total=1 psu_on=0 psu_off=1")

    def test_supply_not_functioning_is_critical(self):
        supplies = [supply(3, power.STATE_NOT_FUNCTIONING, "Power Supply Module 0")]
        state, counts = power.evaluate(supplies)
        self.assertEqual(state, power.CRITICAL)
        self.assertEqual(
            power.summarize(supplies, state, counts),
            "Power Supply Module 0 not functioning")

    def test_unknown_state_is_unknown(self):
        supplies = [supply(3, power.STATE_UNKNOWN)]
        state, counts = power.evaluate(supplies)
        self.assertEqual(state, power.UNKNOWN)
        self.assertEqual(
            power.summarize(supplies, state, counts),
            "Power Supply Module 3 unknown")

    def test_unexpected_state_is_unknown(self):
        supplies = [supply(3, 9)]
        state, counts = power.evaluate(supplies)
        self.assertEqual(state, power.UNKNOWN)
        self.assertEqual(
            power.summarize(supplies, state, counts),
            "Power Supply Module 3 unexpected (9)")

    def test_missing_second_supply_is_warning(self):
        supplies = [
            supply(3, power.STATE_ON, "Power Supply Module 0"),
            supply(4, power.STATE_NOT_PRESENT, "Power Supply Module 1"),
        ]
        state, counts = power.evaluate(supplies)
        self.assertEqual(state, power.WARNING)
        self.assertEqual(
            power.summarize(supplies, state, counts),
            "1 power supply on, 1 not present "
            "(Power Supply Module 0, Power Supply Module 1); "
            "redundancy not available")

    def test_no_present_supply_is_unknown(self):
        supplies = [supply(3, power.STATE_NOT_PRESENT)]
        state, counts = power.evaluate(supplies)
        self.assertEqual(state, power.UNKNOWN)
        self.assertEqual(power.summarize(supplies, state, counts),
                         "no power supply present")

    def test_no_fru_controlled_supply_is_unknown(self):
        state, counts = power.evaluate([])
        self.assertEqual(state, power.UNKNOWN)
        self.assertEqual(power.summarize([], state, counts),
                         "no FRU-controlled power supply found")
        self.assertEqual(power.performance_data(counts),
                         "psu_total=0 psu_on=0 psu_off=0")

    def test_details_name_the_entity_and_its_description(self):
        supplies = [supply(
            3, power.STATE_ON, "Power Supply Module 0",
            "250W AC Power Supply for Cisco ISR4430")]
        self.assertEqual(
            power.details(supplies),
            ["Power Supply Module 0 (entity 3): on, "
             "250W AC Power Supply for Cisco ISR4430"])


class MainTests(unittest.TestCase):
    def run_main(self, supplies, community="public"):
        argv = [
            "check_cisco_power_cmr621",
            "-H", "10.7.0.101",
            "-C", community,
        ]
        output = io.StringIO()
        with mock.patch.object(power, "read_power_supplies", return_value=supplies):
            with mock.patch.object(sys, "argv", argv):
                with redirect_stdout(output):
                    state = power.main()
        return state, output.getvalue()

    def test_single_psu_output(self):
        supplies = [supply(
            3, power.STATE_ON, "Power Supply Module 0",
            "250W AC Power Supply for Cisco ISR4430")]
        state, output = self.run_main(supplies)
        lines = output.splitlines()
        self.assertEqual(state, power.OK)
        self.assertEqual(
            lines[0],
            "OK - 1 power supply on (Power Supply Module 0); "
            "single PSU, redundancy not available "
            "| psu_total=1 psu_on=1 psu_off=0")
        self.assertEqual(
            lines[1],
            "Power Supply Module 0 (entity 3): on, "
            "250W AC Power Supply for Cisco ISR4430")

    def test_community_never_appears_in_the_output(self):
        supplies = [supply(3, power.STATE_ON)]
        _, output = self.run_main(supplies, community="very-secret-community")
        self.assertNotIn("very-secret-community", output)


class SnmpErrorTests(unittest.TestCase):
    def test_error_message_never_contains_the_community(self):
        result = subprocess.CompletedProcess(
            args=[], returncode=1, stdout="",
            stderr="Timeout: No Response from 10.7.0.101")
        with mock.patch.object(subprocess, "run", return_value=result):
            with self.assertRaises(power.PluginError) as raised:
                power.run_snmp(
                    ["snmpwalk", "-c", "very-secret-community", "10.7.0.101"],
                    5,
                )
        self.assertNotIn("very-secret-community", str(raised.exception))

    def test_error_message_redacts_a_community_printed_by_the_tool(self):
        result = subprocess.CompletedProcess(
            args=[], returncode=1, stdout="",
            stderr="Bad community very-secret-community")
        with mock.patch.object(subprocess, "run", return_value=result):
            with self.assertRaises(power.PluginError) as raised:
                power.run_snmp(
                    ["snmpwalk", "-c", "very-secret-community", "10.7.0.101"],
                    5,
                )
        self.assertNotIn("very-secret-community", str(raised.exception))
        self.assertIn("***", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
