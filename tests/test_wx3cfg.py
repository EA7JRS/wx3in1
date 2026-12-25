# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Manuel - EA7JRS
"""Tests for tools/wx3cfg.py (run: python3 -m unittest discover -s tests)."""
import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import wx3cfg  # noqa: E402

TEMPLATE = os.path.join(ROOT, 'config', 'wx3in1plus20_EA_plantilla.cfg')


def run(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = wx3cfg.main(['--no-color', '--lang', 'en'] + list(argv))
    return code, buf.getvalue()


class Passcode(unittest.TestCase):
    def test_known_values(self):
        self.assertEqual(wx3cfg.aprs_passcode('N0CALL'), 13023)
        self.assertEqual(wx3cfg.aprs_passcode('n0call-10'), 13023)

    def test_ssid_ignored(self):
        self.assertEqual(wx3cfg.aprs_passcode('EA7JRS'), wx3cfg.aprs_passcode('EA7JRS-10'))


class Coordinates(unittest.TestCase):
    def test_lat(self):
        self.assertTrue(wx3cfg.lat_ok('3723.10N'))
        self.assertFalse(wx3cfg.lat_ok('3760.00N'))
        self.assertFalse(wx3cfg.lat_ok('9100.00S'))
        self.assertFalse(wx3cfg.lat_ok('372.10N'))

    def test_lon(self):
        self.assertTrue(wx3cfg.lon_ok('00559.40W'))
        self.assertFalse(wx3cfg.lon_ok('0559.40W'))
        self.assertFalse(wx3cfg.lon_ok('18100.00E'))


class Country(unittest.TestCase):
    def test_ntp(self):
        self.assertEqual(wx3cfg.ntp_for('EA7JRS'), '0.es.pool.ntp.org')
        self.assertEqual(wx3cfg.ntp_for('EB1ABC'), '0.es.pool.ntp.org')
        self.assertEqual(wx3cfg.ntp_for('SQ3PLX'), '0.pl.pool.ntp.org')
        self.assertEqual(wx3cfg.ntp_for('ZZ9ZZZ'), 'pool.ntp.org')


class Template(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_template_needs_callsign(self):
        code, out = run('check', TEMPLATE)
        self.assertEqual(code, 2)
        self.assertIn('NOCALL', out)

    def test_fix_template_is_clean(self):
        dst = os.path.join(self.tmp, 'ok.cfg')
        code, out = run('fix', TEMPLATE, '-o', dst, '--callsign', 'EA7JRS-10',
                        '--lat', '3631.20N', '--lon', '00612.30W', '--random-passwords')
        self.assertEqual(code, 0, out)
        cfg = wx3cfg.Cfg(dst)
        self.assertEqual(cfg.get('APRS-IS', 'Aprsis_user'), 'EA7JRS-10')
        self.assertEqual(cfg.get('APRS-IS', 'Aprsis_pass'), str(wx3cfg.aprs_passcode('EA7JRS')))
        self.assertNotEqual(cfg.get('WWW', 'Www_pass'), 'admin')

    def test_fix_keeps_bytes_outside_changes(self):
        dst = os.path.join(self.tmp, 'same.cfg')
        run('fix', TEMPLATE, '-o', dst)
        with open(TEMPLATE, 'rb') as a, open(dst, 'rb') as b:
            self.assertEqual(a.read(), b.read())

    def test_errors_detected(self):
        dst = os.path.join(self.tmp, 'bad.cfg')
        run('fix', TEMPLATE, '-o', dst, '--callsign', 'EA7JRS',
            '--set', 'TXdelay=100', '--set', 'Latitude=3790.00N',
            '--set', 'Beacon1_msg=' + 'x' * 96, '--set', 'Callfilter_ssid3=16',
            '--set', 'Digipeater/Pathn1_lower=3', '--set', 'Pathn1_higher=2')
        code, out = run('check', dst)
        self.assertEqual(code, 2)
        for key in ('TXdelay', 'Latitude', 'Beacon1_msg', 'Callfilter_ssid3', 'Pathn1_lower'):
            self.assertIn(key, out)

    def test_smartbeaconing_without_gps(self):
        dst = os.path.join(self.tmp, 'sb.cfg')
        run('fix', TEMPLATE, '-o', dst, '--callsign', 'EA7JRS-9', '--lat', '3631.20N',
            '--lon', '00612.30W', '--set', 'ReportMode=1')
        code, out = run('check', dst)
        self.assertEqual(code, 2)
        self.assertIn('ReportMode', out)

    def test_wrong_passcode(self):
        dst = os.path.join(self.tmp, 'pc.cfg')
        run('fix', TEMPLATE, '-o', dst, '--callsign', 'EA7JRS', '--set', 'Aprsis_pass=12345')
        code, out = run('check', dst)
        self.assertIn('Aprsis_pass', out)


    def test_json_summary(self):
        import json
        dst = os.path.join(self.tmp, 'js.cfg')
        run('fix', TEMPLATE, '-o', dst, '--callsign', 'EA7JRS-10', '--lat', '3631.20N', '--lon', '00612.30W')
        code, out = run('check', '--json', dst)
        d = json.loads(out)
        self.assertEqual(d['summary']['callsign'], 'EA7JRS-10')
        self.assertTrue(d['summary']['digipeater']['on'])
        self.assertTrue(d['summary']['igate']['passcode_ok'])
        self.assertEqual(d['summary']['digipeater']['rules'][0]['n_max'], 2)
        self.assertIsNone(d['summary']['weather']['station'])
        self.assertNotIn('admin', json.dumps(d['summary']).replace('"user": "admin"', ''))
        self.assertEqual(d['counts']['error'], 0)


class CommonRules(unittest.TestCase):
    """tests/vectors/rules.tsv is the file of EA7JRS/aprs-core: the same cases in every program."""

    def test_vectors(self):
        n = 0
        with open(os.path.join(HERE, 'vectors', 'rules.tsv'), encoding='utf-8') as f:
            for line in f:
                if line.startswith('#') or not line.strip():
                    continue
                what, mode, text, want = line.rstrip('\r\n').split('\t')
                text = '' if text == '-' else text.replace('_', ' ')
                n += 1
                if what == 'passcode':
                    self.assertEqual(wx3cfg.aprs_passcode(text), int(want), repr(text))
                elif what == 'call':
                    self.assertEqual(wx3cfg.aprs_call_check(text, mode), want, (mode, text))
                else:
                    self.assertEqual(what, 'path')
                    level, reason, at, hops = wx3cfg.aprs_path_check(text, mode)
                    w = want.split()
                    self.assertEqual(level, w[0], (mode, text, reason))
                    for kv in w[1:]:
                        k, v = kv.split('=')
                        got = {'reason': reason, 'hops': str(hops), 'at': 'all' if at is None else str(at)}[k]
                        self.assertEqual(got, v, (mode, text, k))
        self.assertGreater(n, 100)

    def test_filter_reach(self):
        self.assertEqual(wx3cfg.aprs_is_filter_reach('m/40'), (40, []))
        self.assertEqual(wx3cfg.aprs_is_filter_reach('r/36.5/-6.2/500 m/20'), (500, []))
        self.assertEqual(wx3cfg.aprs_is_filter_reach('t/m/EA7JRS/50 f/EA7JRS/30'), (50, []))
        self.assertEqual(wx3cfg.aprs_is_filter_reach('t/poimqstunw b/EA7*'), (0, ['t/poimqstunw']))
        self.assertEqual(wx3cfg.aprs_is_filter_reach(''), (0, []))
        self.assertEqual(wx3cfg.aprs_is_filter_reach('m/x r/1 //'), (0, []))


class Rules(unittest.TestCase):
    """What a good file says after one change."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.good = os.path.join(self.tmp, 'good.cfg')
        code, out = run('fix', TEMPLATE, '-o', self.good, '--callsign', 'EA7JRS-10', '--lat', '3631.20N',
                        '--lon', '00612.30W', '--random-passwords')
        self.assertEqual(code, 0, out)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def after(self, *sets):
        dst = os.path.join(self.tmp, 'x.cfg')
        args = ['fix', self.good, '-o', dst, '--keep-digi']
        for kv in sets:
            args += ['--set', kv]
        run(*args)
        return run('check', dst)

    def expect(self, code, text, *sets):
        got, out = self.after(*sets)
        self.assertEqual(got, code, out)
        if text:
            self.assertIn(text, out)

    def test_good_file_is_clean(self):
        self.expect(0, '0 errors, 0 warnings, 0 info')

    def test_beacon_paths(self):
        self.expect(2, 'old paradigm', 'Beacon1_path_string=RELAY')
        self.expect(2, 'old paradigm', 'Beacon1_path_string=WIDE', 'Beacon1_path_ssid=')
        self.expect(2, 'asks for no hop', 'Beacon1_path_ssid=0')
        self.expect(2, 'asks for no hop', 'Beacon1_path_ssid=')
        self.expect(2, 'cannot exceed n', 'Beacon1_path_ssid=3')
        self.expect(1, 'floods the network', 'Beacon1_path_string=WIDE3', 'Beacon1_path_ssid=1')
        self.expect(1, 'floods the network', 'Beacon1_path_string=WIDE7', 'Beacon1_path_ssid=7')
        self.expect(2, 'APRS-IS, not to RF', 'Beacon1_path_string=TCPIP')
        self.expect(0, '', 'Beacon1_path_string=', 'Beacon1_path_ssid=')        # direct
        self.expect(0, '', 'Beacon1_path_string=wide2', 'Beacon1_path_ssid=2')
        self.expect(0, '', 'Beacon1_path_string=EA7XYZ', 'Beacon1_path_ssid=3')

    def test_paths_only_of_what_transmits(self):
        self.expect(0, '', 'Beacon2_path_string=RELAY')                         # beacon 2 has no text
        self.expect(0, '', 'Beacon1_path_string=RELAY', 'Beacon1_txrate_rf=0')  # APRS-IS only
        self.expect(0, '', 'Weather_path_string=RELAY')                         # no weather station
        self.expect(0, '', 'Teledata_path_string=RELAY')                        # telemetry off
        self.expect(0, '', 'Path1=RELAY')                                       # SmartBeaconing off

    def test_other_paths(self):
        self.expect(2, 'Weather_path_string', 'Weather_path_string=RELAY', 'Serial1_mode=1', 'Weather_stationtype=7')
        self.expect(1, 'Weather_path_string', 'Weather_path_string=WIDE7', 'Weather_path_ssid=7', 'Serial1_mode=1',
                    'Weather_stationtype=7')
        code, out = self.after('Tele_enable=1', 'Teledata_path_string=WIDE7', 'Teledata_path_ssid=7',
                               'Teleparams_path_string=TRACE')
        self.assertIn('Teledata_path_string', out)
        self.assertIn('Teleparams_path_string', out)
        self.expect(2, 'Aprsis_msg2rf_path', 'Aprsis_msg2rf_path=WIDE', 'Aprsis_msg2rf_ssid=2')
        self.expect(2, 'Aprsis_packet2rf_path', 'Aprsis_packet2rf_ssid=5')
        self.expect(0, '', 'Aprsis_packet2rf_ssid=5', 'Aprsis_packet2rf=0')
        code, out = self.after('ReportMode=1', 'Serial1_mode=2', 'Path1=WIDE2', 'SSID1=1', 'Path2=WIDE1', 'SSID2=1')
        self.assertIn('only works as the first element', out)
        code, out = self.after('ReportMode=1', 'Serial1_mode=2', 'Path2=WIDE2', 'SSID2=2')
        self.assertIn('3 hops', out)
        self.assertEqual(code, 0, out)

    def test_digipeater_rules(self):
        self.expect(1, 'old paradigm', 'Pathn1_name=TRACE')
        self.expect(1, 'old paradigm', 'Pathn2_name=RELAY', 'Pathn2_active=1', 'Pathn2_areaall=1')
        self.expect(1, 'n≤2', 'Pathn1_higher=3')
        self.expect(0, '', 'Pathn2_name=EA', 'Pathn2_active=1', 'Pathn2_areaall=1', 'Pathn2_higher=7')
        self.expect(0, '', 'Pathn3_name=TRACE')                                 # not active

    def test_aprsis_filter(self):
        self.expect(1, 'no distance limit', 'Aprsis_filter=t/poimqstunw')
        self.expect(1, 'no distance limit', 'Aprsis_filter=m/20 t/m')
        self.expect(1, 'Very wide', 'Aprsis_filter=m/500')
        self.expect(1, 'Very wide', 'Aprsis_filter=r/36.5/-6.2/500')
        self.expect(0, '', 'Aprsis_filter=t/m/EA7JRS/50')
        self.expect(0, '', 'Aprsis_filter=m/150')
        self.expect(0, '', 'Aprsis_filter=t/poimqstunw', 'Aprsis_packet2rf=0')

    def test_callsign(self):
        self.expect(2, 'at least one letter and one digit', 'Radio/Callsign=ABCDEF')
        self.expect(2, 'longer than 6', 'Radio/Callsign=EA7JRSX')
        self.expect(2, 'letters and digits', 'Radio/Callsign=EA7-JR')
        self.expect(2, 'NOCALL', 'Radio/Callsign=N0CALL')
        self.expect(2, 'too short', 'Radio/Callsign=E7')

    def test_reports_in_spanish_too(self):
        dst = os.path.join(self.tmp, 'es.cfg')
        run('fix', self.good, '-o', dst, '--set', 'Beacon1_path_string=RELAY')
        buf = io.StringIO()
        with redirect_stdout(buf):
            wx3cfg.main(['--no-color', '--lang', 'es', 'check', dst])
        self.assertIn('paradigma antiguo', buf.getvalue())


if __name__ == '__main__':
    unittest.main()
