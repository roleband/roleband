"""Whether a `swift test` run ran to its end: python3 whole_test_run.py LOG [BUNDLES]

A test process can exit with status 0 before its last test, for one when its main run loop
is stopped, and `swift test` then reports success. This reads what the run printed and fails
unless every run and every test that started also ended. BUNDLES is how many test bundles
had to report a run; without it, one is enough.
"""

import re
import sys
from collections import Counter
from pathlib import Path

ESCAPES = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')
# The symbol before `Test` tells a report from a sentence a test prints. A report can follow
# such output on the same line, so nothing here is anchored to a line's start.
REPORT = r'[^\w\s] +Test '
RUN_STARTED = re.compile(REPORT + r'run started\.')
RUN_ENDED = re.compile(REPORT + r'run with \d+ tests? .*?(?:passed|failed|cancelled) after ')
# A display name in quotes, or a function with its argument labels. A test's own words can follow
# its name in a report ("recorded an issue: ... started."), so the name's shape is matched whole.
NAME = r'(".*?"(?: \(aka .*?\))?|(?:`[^`\n]+`|\w+)\([^\s()]*\))'
STARTED = re.compile(REPORT + NAME + r' started\.[ \t]*$', re.M)
ENDED = re.compile(REPORT + NAME + r'(?: with \d+ test cases?)? (?:passed|failed|was cancelled) after [\d.]+ seconds')


def problems(text, bundles=None):
    text = ESCAPES.sub('', text).replace('\r', '\n')
    runs, ends = len(RUN_STARTED.findall(text)), len(RUN_ENDED.findall(text))
    found = []
    if ends < runs:
        found.append(f'{runs} test runs started and {ends} printed "Test run with N tests"')
    elif not ends:
        found.append('no test run printed "Test run with N tests"')
    if bundles is not None and ends < bundles:
        found.append(f'{bundles} test bundles are built and {ends} printed "Test run with N tests" '
                     '(`swift package clean` removes the bundle of a deleted test target)')
    open_tests = Counter(STARTED.findall(text)) - Counter(ENDED.findall(text))
    found += [f'started and never ended: {name}' for name in open_tests.elements()]
    return found


def main():
    text = Path(sys.argv[1]).read_text(encoding='utf-8', errors='replace')
    found = problems(text, int(sys.argv[2]) if len(sys.argv) > 2 else None)
    if found:
        raise SystemExit('\n'.join(['The test run is incomplete, so its result does not count:', *(f'  {line}' for line in found)]))


if __name__ == '__main__':
    main()
