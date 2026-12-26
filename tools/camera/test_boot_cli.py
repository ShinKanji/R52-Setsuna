"""Validate BOOT command-line compatibility without loading a device backend."""
import contextlib
import io
import json
import sys
import unittest
from unittest.mock import patch

import bootdisk


class BootCliTests(unittest.TestCase):
    def test_confirmation_aliases_are_equivalent(self):
        cases = []
        for name in ('--confirm-boot-change', '--accept-unvalidated-fw132-bootstrap'):
            with patch.object(sys, 'argv', ['bootdisk.py', 'enable', name]):
                cases.append(vars(bootdisk.parse()[1]))
        self.assertEqual(cases[0], cases[1])
        self.assertIs(cases[0]['confirm_boot_change'], True)

    def test_confirmation_is_explicit(self):
        with patch.object(sys, 'argv', ['bootdisk.py', 'disable']):
            self.assertIs(bootdisk.parse()[1].confirm_boot_change, False)

    def test_all_default_actions_are_offline(self):
        for action in ('status', 'enable', 'disable'):
            with self.subTest(action=action), patch.object(sys, 'argv', ['bootdisk.py', action]), \
                    patch.dict(sys.modules, {'boot_native': None, 'boot_flow': None, 'device_version': None}), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                bootdisk.main()
            report = json.loads(output.getvalue())
            self.assertTrue(report['offline'])
            self.assertFalse(report['original_module_used'])
            self.assertEqual(report['backend'], 'native_boot_c1')
            self.assertEqual(report['persistent_write'], action != 'status')
            self.assertTrue(report['hardware_tested'])
            self.assertIn('one FW1.3.2 body', report['hardware_scope'])


if __name__ == '__main__':
    unittest.main()
