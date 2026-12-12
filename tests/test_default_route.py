import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bootstrap' / 'plugins'))
from check_default_route import parse_route, run_check, OK, CRITICAL, UNKNOWN


def entry(col, index, value):
    return f'.1.3.6.1.2.1.4.21.1.{col}.{index} = {value}'


OTHER = entry(1, '192.0.2.0', 'IpAddress: 192.0.2.0')
ROUTE = '\n'.join([entry(1, '0.0.0.0', 'IpAddress: 0.0.0.0'),
                   entry(7, '0.0.0.0', 'IpAddress: 192.0.2.1'),
                   entry(8, '0.0.0.0', 'INTEGER: 4'),
                   entry(11, '0.0.0.0', 'IpAddress: 0.0.0.0')])


class RouteTests(unittest.TestCase):
    def test_valid_route(self):
        self.assertEqual(parse_route(ROUTE), (OK, 'Default IPv4 route found', '192.0.2.1'))

    def test_missing_route(self):
        self.assertEqual(parse_route(OTHER)[0], CRITICAL)

    def test_empty_table(self):
        self.assertEqual(parse_route('')[0], UNKNOWN)

    def test_unsupported_table(self):
        self.assertEqual(parse_route('No Such Object available on this agent')[0], UNKNOWN)

    def test_partial_row(self):
        self.assertEqual(parse_route(ROUTE.splitlines()[0])[0], UNKNOWN)

    def test_bad_address(self):
        self.assertEqual(parse_route(ROUTE.replace('192.0.2.1', '999.0.0.1'))[0], UNKNOWN)

    def test_invalid_route(self):
        self.assertEqual(parse_route(ROUTE.replace('INTEGER: 4', 'INTEGER: 2'))[0], CRITICAL)

    def test_no_addressable_hop(self):
        self.assertEqual(parse_route(ROUTE.replace('192.0.2.1', '0.0.0.0'))[0], UNKNOWN)

    def test_wrong_mask(self):
        self.assertEqual(parse_route(ROUTE.replace('11.0.0.0.0 = IpAddress: 0.0.0.0', '11.0.0.0.0 = IpAddress: 255.0.0.0'))[0], CRITICAL)

    def test_enum(self):
        self.assertEqual(parse_route(ROUTE.replace('INTEGER: 4', 'INTEGER: indirect(4)'))[0], OK)


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.secret = Path(self.tmp.name) / 'mock_community'
        self.secret.write_text('test_fixture_only')

    def execute(self, walk_code=0, ping_code=0, output=ROUTE):
        runner = Mock(side_effect=[subprocess.CompletedProcess([], walk_code, output, ''),
                                   subprocess.CompletedProcess([], ping_code, '', '')])
        result = run_check('router.example.test', self.secret, runner)
        return result, runner

    def test_ok(self):
        result, runner = self.execute()
        self.assertEqual(result[0], OK)
        self.assertEqual(runner.call_count, 2)
        self.assertNotIn('test_fixture_only', str(runner.call_args_list[0].args))
        self.assertEqual(runner.call_args_list[1].args[0][-1], '192.0.2.1')

    def test_ping_no_reply(self):
        self.assertEqual(self.execute(ping_code=1)[0][0], CRITICAL)

    def test_ping_error(self):
        self.assertEqual(self.execute(ping_code=2)[0][0], UNKNOWN)

    def test_snmp_error(self):
        result, runner = self.execute(walk_code=1)
        self.assertEqual(result[0], UNKNOWN)
        self.assertEqual(runner.call_count, 1)

    def test_no_route_skips_ping(self):
        result, runner = self.execute(output=OTHER)
        self.assertEqual(result[0], CRITICAL)
        self.assertEqual(runner.call_count, 1)

    def test_timeout(self):
        runner = Mock(side_effect=subprocess.TimeoutExpired('snmpwalk', 12))
        self.assertEqual(run_check('router.example.test', self.secret, runner)[0], UNKNOWN)

    def test_missing_secret(self):
        runner = Mock()
        self.assertEqual(run_check('router.example.test', self.secret.with_name('missing'), runner)[0], UNKNOWN)
        runner.assert_not_called()

    def test_recovery(self):
        self.assertEqual(self.execute(ping_code=1)[0][0], CRITICAL)
        self.assertEqual(self.execute(ping_code=0)[0][0], OK)


if __name__ == '__main__':
    unittest.main()
