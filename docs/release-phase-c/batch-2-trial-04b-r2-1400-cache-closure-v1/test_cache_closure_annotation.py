"""Focused, offline tests for the exact APT trailing empty-list annotation."""

import unittest

import cache_closure_v04b as closure


ACTUAL_LINE = (
    'Inst libheif-plugin-aomdec '
    '(1.17.6-1ubuntu4.9 Ubuntu:24.04/noble-updates, '
    'Ubuntu:24.04/noble-security [amd64]) []'
)
BARE_LINE = ACTUAL_LINE[:-3]


def simulation(lines, *, upgraded=0, newly=None, removed=0, not_upgraded=1):
    if newly is None:
        newly = len(lines)
    return ('\n'.join(lines) + '\n' +
            f'{upgraded} upgraded, {newly} newly installed, '
            f'{removed} to remove and {not_upgraded} not upgraded.\n')


class AptEmptyListAnnotationTests(unittest.TestCase):
    def test_actual_failing_line_is_accepted(self):
        self.assertEqual(
            closure.selections(simulation([ACTUAL_LINE]), {}),
            {'libheif-plugin-aomdec': '1.17.6-1ubuntu4.9'})

    def test_original_unannotated_form_still_accepted(self):
        self.assertEqual(
            closure.selections(simulation([BARE_LINE]), {}),
            {'libheif-plugin-aomdec': '1.17.6-1ubuntu4.9'})

    def test_annotation_is_exact_and_only_trailing(self):
        for invalid in (
            BARE_LINE + ' [ ]',
            BARE_LINE + ' [[]]',
            BARE_LINE + ' [x]',
            BARE_LINE + ' [] []',
            BARE_LINE + '[]',
            BARE_LINE + '  []',
            BARE_LINE + ' [] ',
            BARE_LINE + ' []junk',
            BARE_LINE + ' trailing',
            BARE_LINE[:-1] + ' []',
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                closure.selections(simulation([invalid]), {})

    def test_genuine_upgrade_syntax_rejected(self):
        upgraded = ACTUAL_LINE.replace('libheif-plugin-aomdec (',
                                       'libheif-plugin-aomdec [1.17.6-1ubuntu4.8] (')
        with self.assertRaises(ValueError):
            closure.selections(simulation([upgraded], upgraded=1, newly=0), {})

    def test_existing_and_residual_package_operations_rejected(self):
        for status in ('install ok installed', 'deinstall ok config-files',
                       'install ok unpacked'):
            rows = {('libheif-plugin-aomdec', 'amd64'):
                    ('1.17.6-1ubuntu4.8', status)}
            with self.subTest(status=status), self.assertRaises(ValueError):
                closure.selections(simulation([ACTUAL_LINE]), rows)

    def test_removal_rejected(self):
        with self.assertRaises(ValueError):
            closure.selections(simulation([ACTUAL_LINE]) + 'Remv other\n', {})

    def test_warning_and_root_fallback_rejected(self):
        for warning in ('W: warning\n', 'E: failed\n',
                        'Download is performed unsandboxed as root\n',
                        'Permission denied\n'):
            with self.subTest(warning=warning), self.assertRaises(ValueError):
                closure.selections(simulation([ACTUAL_LINE]) + warning, {})

    def test_duplicate_package_rejected(self):
        with self.assertRaises(ValueError):
            closure.selections(simulation([ACTUAL_LINE, ACTUAL_LINE]), {})

    def test_chrony_and_timesyncd_rejected(self):
        for name in ('chrony', 'systemd-timesyncd'):
            line = ACTUAL_LINE.replace('libheif-plugin-aomdec', name)
            with self.subTest(name=name), self.assertRaises(ValueError):
                closure.selections(simulation([line]), {})

    def test_missing_and_inconsistent_summary_rejected(self):
        for text in (ACTUAL_LINE + '\n',
                     simulation([ACTUAL_LINE], newly=2),
                     simulation([ACTUAL_LINE], removed=1),
                     simulation([ACTUAL_LINE], upgraded=1),
                     simulation([ACTUAL_LINE]) + simulation([ACTUAL_LINE])):
            with self.subTest(text=text), self.assertRaises(ValueError):
                closure.selections(text, {})

    def test_malformed_inst_line_rejected(self):
        for line in ('Inst', 'Inst  ' + ACTUAL_LINE[5:],
                     ACTUAL_LINE.replace('Inst ', 'Inst  ', 1),
                     ACTUAL_LINE.replace(' (', ' ', 1),
                     ACTUAL_LINE.replace(' [amd64])', ' [amd64]')):
            with self.subTest(line=line), self.assertRaises(ValueError):
                closure.selections(simulation([line]), {})


if __name__ == '__main__':
    unittest.main()
