import datetime
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from dk_cpr_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Danish CPR', 'Denmark CPR', 'DK CPR', 'dk.cpr', 'CPR number in Denmark', 'Det Centrale Personregister', 'Danish citizen number', 'Danish personal identification number'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate CPR', 'We check personnummer', 'CPR is verified for resuscitation'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```\nvalidate Danish CPR\n```\n~~~\ncheck DK CPR\n~~~')), (False, False))

    def test_evidence(self):
        for module in ('cpr', 'personalid'):
            for source in (f'import stdnum.dk.{module}\nstdnum.dk.{module}.validate(x)', f'import stdnum.dk.{module} as c\nc.is_valid(x)', f'from stdnum.dk import {module} as c\nc.validate(x)', f'from stdnum.dk.{module} import validate as v\nv(x)'):
                self.assertTrue(evidence(source), source)
        for source in ('validate_dk_cpr(x)', 'is_valid_danish_cpr(x)', 'check_denmark_cpr(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('validate_cpr(x)', 'from stdnum.dk.cpr import validate\nvalidate = other\nvalidate(x)', 'from stdnum.dk import cpr as c\nc = other\nc.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.dk.cvr', 'stdnum.dk.vat', 'stdnum.se.personnummer'):
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_dk_cpr\nvalidate_dk_cpr(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Danish CPR.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.dk.cpr import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'dk_cpr_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-dk-cpr-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Danish CPR.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.dk.cpr import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-dk-cpr-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check Danish CPR.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'dk_cpr_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        result = subprocess.run([sys.executable, '-m', 'dk_cpr_validation_claim_audit', 'audit', str(ROOT)], env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.dk import cpr, personalid, cvr, vat
        self.assertIs(cpr, personalid)
        self.assertIs(cvr, vat)
        for name in ('compact', 'checksum', 'get_birth_date', 'validate', 'is_valid', 'format'):
            self.assertTrue(callable(getattr(cpr, name)))
        for name in ('calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_state', 'get_gender', 'to_isin'):
            self.assertFalse(hasattr(cpr, name))

    def test_values(self):
        from stdnum.dk import cpr
        for value in ('211062-5629', '2110625629', ' 211062-5629 ', '211062 5629', '2110625628', '0101000000', '3112999999', '2902004000', '2902040000'):
            with self.subTest(value=value):
                self.assertEqual(cpr.validate(value), cpr.compact(value))
                self.assertTrue(cpr.is_valid(value))
        self.assertEqual(cpr.compact('211062-5629'), '2110625629')
        self.assertEqual(cpr.compact('211062 5629'), '2110625629')
        self.assertEqual(cpr.checksum('2110625629'), 0)
        self.assertEqual(cpr.checksum('2110625628'), 10)
        for value, expected in (('2110620629', (1962, 10, 21)), ('0101585000', (1858, 1, 1)), ('0101374000', (1937, 1, 1)), ('0101009000', (2000, 1, 1))):
            self.assertEqual(cpr.get_birth_date(value), datetime.date(*expected))
        self.assertEqual(cpr.format('2110625629'), '211062-5629')
        self.assertEqual(cpr.format('123'), '123-')

    def test_errors(self):
        from stdnum.dk import cpr
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidComponent
        for error, values in ((InvalidFormat, ('', '          ', '211062-562A', '211062.5629', '211062/5629', '211062\t5629')), (InvalidLength, ('211062562', '21106256290')), (InvalidComponent, ('511062-5629', '2113525629', '0000000000', '2902000000', '2110525629', '0101575000'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        cpr.validate(value)
                    self.assertFalse(cpr.is_valid(value))
