import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        mock = self.directory / 'wkhtmltopdf'
        mock.write_text(
            '#!/usr/bin/python3\nimport json, os, sys\n'
            'if os.getenv("MOCK_EXIT"): sys.exit(int(os.environ["MOCK_EXIT"]))\n'
            'if os.getenv("MOCK_FAIL_FINAL") and "--run-script" not in sys.argv: sys.exit(23)\n'
            'with open(os.environ["MOCK_CALLS"], "a") as log: log.write(json.dumps(sys.argv[1:])+"\\n")\n'
            'target = open("/dev/stdout", "w") if os.getenv("REOPEN_STDOUT") else sys.stdout\n'
            'json.dump({"args": sys.argv[1:], "html": sys.stdin.read()}, target)\n'
        )
        mock.chmod(0o755)
        gs = self.directory / 'gs'
        gs.write_text('#!/bin/sh\nprintf "%s\\n" "${MOCK_BBOX:-%%HiResBoundingBox: 10 8300 200 8500}" >&2\n')
        gs.chmod(0o755)
        self.ppd = self.directory / 'printer.ppd' 
        self.env = dict(os.environ, PATH=f'{self.directory}:{os.environ["PATH"]}', PPD=str(self.ppd), MOCK_CALLS=str(self.directory / "calls.jsonl"), TMPDIR=str(self.directory))
        self.html = '<html>  two   spaces\n* [brackets] & café\n</html>\n'

    def render(self, ppd, options='', from_file=False):
        self.ppd.write_text('*ColorDevice: False\n' + ppd)
        args = [str(ROOT / 'wkhtmltopdfcupsfilter'), '1', 'tester', 'receipt', '1', options]
        if from_file:
            source = self.directory / 'receipt with spaces.html'
            source.write_text(self.html)
            args.append(str(source))
        return subprocess.run(args, env=self.env, input=self.html, text=True, capture_output=True)

    def assert_dimensions(self, result, width, height):
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        args = data['args']
        self.assertEqual(args[args.index('--page-width') + 1], width)
        self.assertEqual(args[args.index('--page-height') + 1], height)
        self.assertEqual(data['html'], self.html)

    def test_paper_dimension_and_override(self):
        result = self.render(
            '*DefaultAutoHeight: True\n*DefaultPageSize: Other\n*PaperDimension Ticket:     "227 595"\n',
            'copies=1 PageSize=Ticket',
        )
        self.assert_dimensions(result, '80.1', '83.0')

    def test_page_size_with_additional_dictionary_entries(self):
        result = self.render(
            '*DefaultAutoHeight: True\n*DefaultPageSize: Ticket\n'
            '*PageSize Ticket/80mm x 210mm:     '
            '"<</PageSize[227 595]/HWResolution[203 203]/ImagingBBox null>>setpagedevice"\n'
        )
        self.assert_dimensions(result, '80.1', '83.0')

    def test_decimal_ppd_dimensions(self):
        result = self.render('*DefaultAutoHeight: True\n*DefaultPageSize: Ticket\n*PaperDimension Ticket: "226.8 595.2"\n')
        self.assert_dimensions(result, '80.0', '83.0')

    def test_custom_decimal_dimensions_and_filename_with_spaces(self):
        result = self.render('*DefaultAutoHeight: True\n*DefaultPageSize: A4\n', 'PageSize=Custom.80.5x210mm', from_file=True)
        self.assert_dimensions(result, '80.5', '83.0')

    def test_auto_height_measures_once_then_renders_and_cleans_up(self):
        result = self.render('*DefaultAutoHeight: True\n*DefaultPageSize: Ticket\n*PaperDimension Ticket: "227 595"\n')
        self.assert_dimensions(result, '80.1', '83.0')
        calls = [json.loads(line) for line in (self.directory / 'calls.jsonl').read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        self.assertIn('--run-script', calls[0])
        self.assertNotIn('--run-script', calls[1])
        self.assertEqual(calls[0][calls[0].index('--page-height') + 1], '3000')
        self.assertEqual(list(self.directory.glob('wkhtmltopdfcupsfilter.*')), [])

    def test_auto_height_disabled_by_job_uses_explicit_dimensions(self):
        for options in ('AutoHeight=False PageSize=Custom.80.5x210mm',
                        'PageSize=Custom.80.5x210mm AutoHeight=false'):
            with self.subTest(options=options):
                result = self.render('*DefaultPageSize: A4\n*DefaultAutoHeight: True\n', options)
                self.assert_dimensions(result, '80.5', '210')
        calls = [json.loads(line) for line in (self.directory / 'calls.jsonl').read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        self.assertTrue(all('--run-script' not in call for call in calls))
        self.assertEqual(list(self.directory.glob('wkhtmltopdfcupsfilter.*')), [])

    def test_missing_auto_height_defaults_to_fixed_dimensions(self):
        result = self.render('*DefaultPageSize: Ticket\n*PaperDimension Ticket: "227 595"\n')
        self.assert_dimensions(result, '80.1', '209.9')
        calls = [json.loads(line) for line in (self.directory / 'calls.jsonl').read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertNotIn('--run-script', calls[0])
        self.assertEqual(list(self.directory.glob('wkhtmltopdfcupsfilter.*')), [])

    def test_auto_height_ppd_default_false_uses_named_dimensions(self):
        result = self.render('*DefaultPageSize: Ticket\n*PaperDimension Ticket: "227 595"\n'
                             '*DefaultAutoHeight: False\n', from_file=True)
        self.assert_dimensions(result, '80.1', '209.9')

    def test_auto_height_job_true_overrides_ppd_false(self):
        result = self.render('*DefaultPageSize: Ticket\n*PaperDimension Ticket: "227 595"\n'
                             '*DefaultAutoHeight: False\n', 'AutoHeight=True')
        self.assert_dimensions(result, '80.1', '83.0')

    def test_auto_height_boolean_shorthand(self):
        result = self.render('*DefaultPageSize: Ticket\n*PaperDimension Ticket: "227 595"\n',
                             'noAutoHeight')
        self.assert_dimensions(result, '80.1', '209.9')

    def test_invalid_auto_height_fails_before_rendering(self):
        for default, options in (('True', 'AutoHeight=invalid'), ('invalid', '')):
            with self.subTest(default=default, options=options):
                result = self.render('*DefaultPageSize: A4\n'
                                     f'*DefaultAutoHeight: {default}\n', options)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')
                self.assertIn('AutoHeight must be True or False', result.stderr)
        self.assertFalse((self.directory / 'calls.jsonl').exists())

    def test_standard_size_with_auto_height_disabled(self):
        result = self.render('*DefaultPageSize: Letter\n', 'AutoHeight=False')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['args'],
                         ['--copies', '1', '--page-size', 'Letter', '-g', '-', '-'])

    def test_probe_render_failure_stops_before_measurement(self):
        self.env['MOCK_EXIT'] = '17'
        result = self.render('*DefaultAutoHeight: True\n*DefaultPageSize: Ticket\n*PaperDimension Ticket: "227 595"\n')
        self.assertEqual(result.returncode, 17)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.directory.glob('wkhtmltopdfcupsfilter.*')), [])

    def test_ghostscript_failure_stops_before_final_render(self):
        (self.directory / 'gs').write_text('#!/bin/sh\nexit 19\n')
        result = self.render('*DefaultAutoHeight: True\n*DefaultPageSize: Ticket\n*PaperDimension Ticket: "227 595"\n')
        self.assertEqual(result.returncode, 19)
        self.assertEqual(result.stdout, '')
        calls = (self.directory / 'calls.jsonl').read_text().splitlines()
        self.assertEqual(len(calls), 1)
        self.assertEqual(list(self.directory.glob('wkhtmltopdfcupsfilter.*')), [])

    def test_invalid_measurement_fails_without_pdf(self):
        self.env['MOCK_BBOX'] = '%%HiResBoundingBox: 0 0 0 0'
        result = self.render('*DefaultAutoHeight: True\n*DefaultPageSize: Ticket\n*PaperDimension Ticket: "227 595"\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.directory.glob('wkhtmltopdfcupsfilter.*')), [])

    def test_final_render_failure_does_not_send_probe_to_cups(self):
        self.env['MOCK_FAIL_FINAL'] = '1'
        result = self.render('*DefaultAutoHeight: True\n*DefaultPageSize: Ticket\n*PaperDimension Ticket: "227 595"\n')
        self.assertEqual(result.returncode, 23)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.directory.glob('wkhtmltopdfcupsfilter.*')), [])

    def test_unknown_size_fails_without_rendering(self):
        result = self.render('*DefaultPageSize: Missing\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')

    def test_renderer_failure_is_not_hidden_by_cat(self):
        self.env['MOCK_EXIT'] = '17'
        result = self.render('*DefaultPageSize: A4\n')
        self.assertEqual(result.returncode, 17)

    def test_standard_size(self):
        result = self.render('*DefaultPageSize: Letter\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['args'], ['--copies', '1', '--page-size', 'Letter', '-g', '-', '-'])

    def test_renderer_can_reopen_stdout_with_restricted_inherited_pipe(self):
        self.ppd.write_text('*DefaultPageSize: A4\n*ColorDevice: False\n')
        read_fd, write_fd = os.pipe()
        # Existing writes are valid, but reopening /dev/stdout for writing is not.
        os.fchmod(write_fd, 0o400)
        try:
            process = subprocess.Popen(
                [str(ROOT / 'wkhtmltopdfcupsfilter'), '1', 'tester', 'receipt', '1', ''],
                env=dict(self.env, REOPEN_STDOUT='1'),
                stdin=subprocess.PIPE, stdout=write_fd, stderr=subprocess.PIPE,
            )
        finally:
            os.close(write_fd)
        process.stdin.write(self.html.encode())
        process.stdin.close()
        with os.fdopen(read_fd, 'rb') as stream:
            output = stream.read()
        with process.stderr:
            error = process.stderr.read().decode()
        self.assertEqual(process.wait(), 0, error)
        self.assertEqual(json.loads(output)['html'], self.html)

    def test_staged_install_replaces_old_rules_and_preserves_backup(self):
        staging = self.directory / 'staging'
        conf = staging / 'etc/cups/wkhtmltopdf.convs'
        conf.parent.mkdir(parents=True)
        old = 'text/html application/pdf 100 wkhtmltopdfcupsfilter\napplication/pdf application/vnd.cups-postscript 0 pdftops\n'
        conf.write_text(old)
        env = dict(self.env, DESTDIR=str(staging))
        for _ in range(2):
            result = subprocess.run([str(ROOT / 'install.sh')], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        rules = [line for line in conf.read_text().splitlines() if line and not line.startswith('#')]
        self.assertEqual(rules, ['text/html application/pdf 0 wkhtmltopdfcupsfilter', 'application/pdf application/vnd.cups-raster 0 gstoraster'])
        target = staging / 'usr/lib/cups/filter/wkhtmltopdfcupsfilter'
        self.assertEqual(target.read_bytes(), (ROOT / 'wkhtmltopdfcupsfilter').read_bytes())
        self.assertEqual(target.stat().st_mode & 0o777, 0o755)
        backups = list((staging / 'var/backups').glob('*/wkhtmltopdf.convs'))
        self.assertTrue(any(path.read_text() == old for path in backups))


if __name__ == '__main__':
    unittest.main()
