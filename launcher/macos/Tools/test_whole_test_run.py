import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from whole_test_run import problems

SCRIPT = Path(__file__).resolve().parents[1] / 'test-core.sh'

CHECKS = '''◇ Test run started.
↳ Testing Library Version: 2503
◇ Test refusesUnsafeTargets(raw:) started.
◇ Test case passing 1 argument raw → "http://127.0.0.1/other" to refusesUnsafeTargets(raw:) started.
✔ Test refusesUnsafeTargets(raw:) with 9 test cases passed after 0.001 seconds.
✔ Test run with 1 test in 0 suites passed after 0.001 seconds.
'''
MODEL = '''◇ Test run started.
➜ Test bundledPostgresStops() skipped: "Requires an assembled bundle"
◇ Test aQuitLetsTheShutdownRun() started.
◇ Test "a name of its own" started.
✘ Test aQuitLetsTheShutdownRun() recorded an issue at LifecycleTests.swift:1:1: Expectation failed
✘ Test aQuitLetsTheShutdownRun() failed after 1.047 seconds with 1 issue.
✔ Test "a name of its own" passed after 0.001 seconds.
✔ Test run with 3 tests in 1 suite passed after 1.050 seconds.
'''
# The process exited while its second test ran.
CUT_SHORT = MODEL[:MODEL.index('✔ Test "a name')]
# The process exited between two tests: every test that started ended, but the run did not.
CUT_BETWEEN = MODEL[:MODEL.index('✔ Test run with')]


class WholeRunTests(unittest.TestCase):
    def test_a_run_whose_tests_and_bundles_all_ended_is_whole(self):
        self.assertEqual(problems(CHECKS + MODEL, 2), [])
        self.assertEqual(problems(MODEL), [])

    def test_a_process_that_exits_during_a_test_is_reported_with_that_test(self):
        found = problems(CUT_SHORT + CHECKS, 2)
        self.assertTrue(any('"a name of its own"' in line for line in found), found)
        self.assertFalse(any('aQuitLets' in line for line in found), found)

    def test_a_process_that_exits_between_two_tests_is_reported(self):
        self.assertIn('2 test runs started and 1 printed', problems(CUT_BETWEEN + CHECKS)[0])

    def test_a_bundle_that_printed_nothing_is_reported(self):
        self.assertIn('3 test bundles are built and 2 printed', problems(CHECKS + MODEL, 3)[0])
        for bundles in (None, 0):
            self.assertEqual(problems('Build complete!\n', bundles), ['no test run printed "Test run with N tests"'])

    def test_the_same_name_in_two_files_has_to_end_twice(self):
        twice = MODEL.replace('◇ Test "a name', '◇ Test aQuitLetsTheShutdownRun() started.\n◇ Test "a name')
        self.assertEqual(problems(twice), ['started and never ended: aQuitLetsTheShutdownRun()'])

    def test_words_of_a_test_that_read_like_a_report_do_not_count_as_one(self):
        self.assertEqual(problems(MODEL.replace('✘ Test aQuitLetsTheShutdownRun() failed', """\
━ Test aQuitLetsTheShutdownRun() recorded a known issue at A.swift:6:58: Caught error: the engine never started.
- Test server started.
✘ Test aQuitLetsTheShutdownRun() failed""")), [])
        self.assertEqual(problems(MODEL.replace('"a name of its own"', '"says it passed after a retry"')), [])

    def test_a_cancelled_test_has_ended(self):
        self.assertEqual(problems(MODEL.replace('✔ Test "a name of its own" passed', '✘ Test "a name of its own" was cancelled')), [])

    def test_a_terminal_s_colours_line_ends_and_a_test_s_own_output_change_nothing(self):
        def terminal(text):
            return ''.join(f'\x1b[92m{line[0]}\x1b[0m{line[1:]}\r\n' for line in text.splitlines())
        self.assertEqual(problems(terminal(MODEL)), [])
        self.assertTrue(problems(terminal(CUT_SHORT)))
        self.assertEqual(problems(MODEL.replace('◇ Test "a', 'printed by a test◇ Test "a').replace('✔ Test "a', 'and more✔ Test "a')), [])


@unittest.skipUnless(sys.platform == 'darwin', 'test-core.sh runs on a Mac')
class ScriptTests(unittest.TestCase):
    """The real test-core.sh with a stand-in `swift` that prints a recorded run."""

    def run_script(self, printed, *options, status=0, bundles=2, terminal=False):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for number in range(bundles):
                (root / f'products/{number}.xctest').mkdir(parents=True)
            (root / 'printed').write_text(printed)
            tools = {'swift': 'case "$1" in\n'
                              f'build) echo "{root}/products" ;;\n'
                              'test) if [ -t 1 ]; then echo "on a terminal"; else echo "through a pipe"; fi\n'
                              f'echo "arguments: $*"; cat "{root}/printed"; exit {status} ;;\nesac',
                     'xcrun': 'echo /nowhere/bin/swiftc'}
            (root / 'bin').mkdir()
            for name, body in tools.items():
                (root / 'bin' / name).write_text(f'#!/bin/sh\n{body}\n')
                (root / 'bin' / name).chmod(0o755)
            command = [str(SCRIPT), *options]
            if terminal:
                command = ['script', '-q', '/dev/null', *command]
            return subprocess.run(command, env=dict(os.environ, PATH=f'{root}/bin:{os.environ["PATH"]}', TMPDIR=folder),
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)

    def test_a_run_cut_short_fails_on_a_terminal_and_through_a_pipe(self):
        for terminal in (False, True):
            with self.subTest(terminal=terminal):
                whole = self.run_script(CHECKS + MODEL, '--no-parallel', terminal=terminal)
                self.assertEqual(whole.returncode, 0, whole.stdout + whole.stderr)
                self.assertIn('Test run with 3 tests', whole.stdout)
                self.assertIn('on a terminal' if terminal else 'through a pipe', whole.stdout)
                cut = self.run_script(CHECKS + CUT_SHORT, '--no-parallel', terminal=terminal)
                self.assertNotEqual(cut.returncode, 0)
                self.assertIn('started and never ended: "a name of its own"', cut.stdout + cut.stderr)

    def test_every_bundle_must_report_unless_tests_are_selected(self):
        for options in ([], ['--no-parallel'], ['--skip-build', '--no-parallel']):
            self.assertNotEqual(self.run_script(MODEL, *options).returncode, 0, options)
        selected = self.run_script(MODEL, '--filter', 'aQuit')
        self.assertEqual(selected.returncode, 0)
        self.assertRegex(selected.stdout, r'arguments: test .* --filter aQuit\n')
        self.assertNotEqual(self.run_script(CUT_BETWEEN, '--filter', 'aQuit').returncode, 0)

    def test_a_build_that_ran_no_tests_fails(self):
        self.assertNotEqual(self.run_script('Build complete!\n', bundles=0).returncode, 0)

    def test_a_failed_run_keeps_its_status(self):
        for terminal in (False, True):
            self.assertEqual(self.run_script(CHECKS + MODEL, status=3, terminal=terminal).returncode, 3)


if __name__ == '__main__':
    unittest.main()
