"""Exercise the installed CLI contracts in throwaway repositories."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FAST = ROOT / 'skills/ship-fastlane/scripts/fastlane.py'
LOOP = ROOT / 'skills/ship-loop/scripts/loopctl.py'


class Ship(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        self.call('git', 'init', '-q')
        self.doc = self.cwd / 'README.md'
        self.doc.write_text('start\n')
        self.work = self.cwd / '.agent-work/x'

    def call(self, *args, ok=True):
        p = subprocess.run(args, cwd=self.cwd, text=True, capture_output=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout

    def loop(self, action, *args, **kw):
        return self.call(sys.executable, LOOP, action, 'x', *args, **kw)

    def test_staged_dependency(self):
        for name in ['requirements.txt', 'requirements-dev.txt', 'CMakeLists.txt']:
            with self.subTest(name=name):
                (self.cwd/name).write_text('example==1')
                self.call('git', 'add', name)
                self.call(sys.executable, FAST, 'check', ok=False)
                self.call('git', 'rm', '-f', name)

    def test_missing_gate_notes(self):
        self.review()
        (self.work/'peer.json').write_text(json.dumps(dict(reviewer='other', revision=self.loop('revision').strip(), passed=True, findings=[])))
        for stage in ['review', 'verify']:
            self.loop('gate', stage, '--run', 'git diff --check', '--evidence', str(self.work/(stage+'.log')))
        for name in ['review.md', 'verification.md']:
            note = self.work/name
            text = note.read_text()
            note.unlink()
            self.loop('complete', 'handoff', ok=False)
            note.write_text(text)
        self.loop('complete', 'handoff')
        (self.work/'review.md').write_text('altered')
        self.loop('handoff', ok=False)

    def test_staged(self):
        self.doc.write_text('line\n' * 100)
        self.call('git', 'add', '.')
        self.call(sys.executable, FAST, 'check', ok=False)

    def test_split(self):
        self.doc.write_text('line\n' * 30)
        self.call('git', 'add', '.')
        self.doc.write_text('line\n' * 42)
        self.call(sys.executable, FAST, 'check', '--files', 'README.md', ok=False)

    def test_scope(self):
        (self.cwd / 'app.py').write_text('print(1)')
        self.call(sys.executable, FAST, 'check', '--files', 'README.md', ok=False)

    def start(self, *args):
        self.loop('init', *args)
        for name in ('spec', 'impact', 'traceability', 'review', 'verification', 'handoff'):
            (self.work / (name + '.md')).write_text('Test fixture: ' + name)
        self.loop('complete', 'intake')

    def review(self):
        self.start()
        for stage in ('implement', 'impact', 'requirements'):
            self.loop('complete', stage)

    def test_no_skip(self):
        self.review()
        self.loop('complete', 'review', ok=False)

    def test_no_text_override(self):
        self.review()
        (self.work/'log').write_text('passed')
        self.loop('gate', 'review', '--evidence', str(self.work/'log'), ok=False)

    def test_standard(self):
        self.loop('init', '--lane', 'standard')
        self.assertEqual(json.loads((self.work/'loop-state.json').read_text())['max_iterations'], 4)

    def test_bug(self):
        self.start('--bug')
        self.loop('complete', 'implement', ok=False)
        (self.cwd/'check.py').write_text('assert open("README.md").read().strip() == "fixed", "expected fixed"')
        self.loop('red', '--run', 'python3 check.py', '--expect', 'expected fixed')
        self.loop('complete', 'implement', ok=False)
        self.doc.write_text('fixed')
        self.loop('complete', 'implement')

    def test_review_and_receipts(self):
        self.review()
        cmd = ['--run', "python3 -c \"print('100 passed, 0 failed')\""]
        peer = self.work / 'peer.json'
        args = ['review', '--evidence', str(self.work/'log'), *cmd]
        self.loop('gate', *args, ok=False)
        verdict = dict(reviewer='implementer', revision=self.loop('revision').strip(), passed=True, findings=[])
        peer.write_text(json.dumps(verdict))
        self.loop('gate', *args, ok=False)
        verdict['reviewer'] = 'separate-test-reviewer'
        peer.write_text(json.dumps(verdict))
        self.loop('gate', *args)
        self.loop('gate', 'verify', '--evidence', str(self.work/'proof'), *cmd)
        self.assertEqual(json.loads((self.work/'proof.json').read_text())['exit_code'], 0)
        self.loop('complete', 'handoff')
        self.loop('handoff')
        self.doc.write_text('changed')
        self.loop('handoff', ok=False)


    def test_structured_failure(self):
        self.review()
        (self.work/'peer.json').write_text(json.dumps(dict(reviewer='other', revision=self.loop('revision').strip(), passed=True, findings=[])))
        cmd = "python3 -c \"print('{" + r'\"passed\":true,\"failed\":1}' + "')\""
        self.loop('gate','review','--json-result','--run',cmd,'--evidence',str(self.work/'result'),ok=False)
        self.assertEqual(json.loads(self.loop('status'))['stage'], 'implement')

    def test_review_evidence_cannot_replace_verdict(self):
        self.review()
        peer = self.work / 'peer.json'
        peer.write_text(json.dumps(dict(reviewer='other', revision=self.loop('revision').strip(), passed=True, findings=[])))
        self.loop('gate','review','--run','git diff --check','--evidence',str(self.work/'peer'),ok=False)
        self.assertTrue(json.loads(peer.read_text())['passed'])

    def test_fast_rejects_config(self):
        (self.cwd/'tests').mkdir()
        (self.cwd/'tests/.env').write_text('x')
        self.call(sys.executable, FAST, 'check', ok=False)

    def test_paused(self):
        self.review()
        self.loop('checkpoint','--question','scope?')
        self.loop('gate','review','--failed',ok=False)

    def test_empty_scaffold(self):
        self.loop('init','--compact')
        self.call(sys.executable, FAST, 'scaffold', 'x')
        self.loop('complete','intake',ok=False)

    def test_standard_complete(self):
        self.loop('init','--lane','standard','--require','browser')
        (self.work/'fastlane.md').write_text(''.join('## '+s+'\nExample fixture\n' for s in 'intake implement impact requirements review verify handoff'.split()))
        for stage in 'intake implement impact requirements'.split():
            self.loop('complete',stage)
        (self.work/'peer.json').write_text(json.dumps(dict(reviewer='other', revision=self.loop('revision').strip(), passed=True, findings=[])))
        self.loop('gate','review','--run','git diff --check','--evidence',str(self.work/'review.log'))
        args=['verify','--run','git diff --check','--evidence',str(self.work/'verify.log')]
        self.loop('gate',*args,ok=False)
        (self.work/'browser.md').write_text('Fixture')
        self.loop('gate',*args)
        self.loop('complete','handoff')
        notes = self.work/'fastlane.md'
        text = notes.read_text()
        notes.write_text(text.replace('## review','## missing'))
        self.loop('handoff',ok=False)
        notes.write_text(text)
        (self.work/'review.log').write_text('edited')
        self.loop('handoff',ok=False)


if __name__ == '__main__':
    unittest.main()
