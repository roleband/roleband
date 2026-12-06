import shutil
import tempfile
import unittest
from pathlib import Path

from lock_runtime import LOCK, ROOT, check_lock

CONSTRAINTS = "backend/constraints/windows-x86_64.txt"
REQUIREMENTS = "backend/requirements.txt"
HASHED = " --hash=sha256:" + "a" * 64
RERUN = "rerun Tools/lock_runtime.py on Windows"


class RuntimeLockTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="roleband-lock-test-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def tree(self, lock, constraints, requirements):
        for path, text in ((LOCK, lock), (CONSTRAINTS, constraints), (REQUIREMENTS, requirements)):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(text, encoding="utf-8")

    def refused(self):
        with self.assertRaises(ValueError) as refused:
            check_lock(self.root)
        message = str(refused.exception)
        self.assertIn(RERUN, message)
        return message

    def test_the_committed_lock_agrees_with_the_backend_pins(self):
        check_lock(ROOT)

    def test_a_backend_pin_bump_without_a_new_lock_is_refused(self):
        # The committed files, with the lock still on the version a pin bump left behind.
        for path in (CONSTRAINTS, REQUIREMENTS):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / path, self.root / path)
        lock = (ROOT / LOCK).read_text(encoding="utf-8")
        line = next(line for line in lock.splitlines() if line.startswith("SQLAlchemy=="))
        version = line.split("==", 1)[1].split()[0]
        (self.root / LOCK).parent.mkdir(parents=True)
        (self.root / LOCK).write_text(lock.replace(line, line.replace(f"=={version}", "==2.0.36")), encoding="utf-8")
        message = self.refused()
        self.assertIn(f"sqlalchemy is locked at 2.0.36, the constraints pin {version}", message)
        self.assertIn(f"requirements.txt pins {version}", message)
        self.assertNotIn("numpy", message)

    def test_names_compare_normalized_and_the_generator_extra_needs_no_constraint(self):
        self.tree(f"SQLAlchemy==2.1.9{HASHED}\ntyping_extensions==4.16.0{HASHED}\nsetuptools==84.2.1{HASHED}\n",
                  "sqlalchemy==2.1.9\n    # via -r requirements.txt\ntyping-extensions==4.16.0\n",
                  "sqlalchemy[asyncio]==2.1.9  # the ORM\n")
        check_lock(self.root)

    def test_each_kind_of_disagreement_is_refused_and_named(self):
        constraints = "alpha==1.0\nbeta==2.0\n"
        requirements = "alpha==1.0\nbeta==2.0\n"
        good = f"alpha==1.0{HASHED}\nbeta==2.0{HASHED}\n"
        self.tree(good, constraints, requirements)
        check_lock(self.root)
        for case, lock, constraints_, requirements_, named in [
            ("stale version", good.replace("beta==2.0", "beta==2.1"), constraints, requirements,
             "beta is locked at 2.1, the constraints pin 2.0"),
            ("requirement bumped without the constraints", good, constraints, "alpha==1.1\nbeta==2.0\n",
             "alpha is locked at 1.0, requirements.txt pins 1.1"),
            ("missing requirement", f"alpha==1.0{HASHED}\n", constraints, requirements, "beta is required but not locked"),
            ("package the constraints never resolved", good + f"gamma==3.0{HASHED}\n", constraints, requirements,
             "gamma 3.0 is locked but not in the constraints"),
            ("no hash", good.replace(f"beta==2.0{HASHED}", "beta==2.0"), constraints, requirements,
             "beta has no sha256 hash"),
            ("indented, no hash", good.replace(f"beta==2.0{HASHED}", "  beta==2.0"), constraints, requirements,
             "beta has no sha256 hash"),
        ]:
            with self.subTest(case):
                self.tree(lock, constraints_, requirements_)
                self.assertIn(named, self.refused())

    def test_only_packages_windows_needs_must_be_locked(self):
        good = f"alpha==1.0{HASHED}\n"
        for marker, required in [('sys_platform == "win32"', True), ("sys_platform == 'darwin'", False),
                                 ('sys_platform != "darwin"', True), ('sys_platform != "win32"', False)]:
            with self.subTest(marker):
                self.tree(good, "alpha==1.0\ndelta==4.0\n", f"alpha==1.0\ndelta==4.0; {marker}\n")
                if required:
                    self.assertIn("delta is required but not locked", self.refused())
                else:
                    check_lock(self.root)


if __name__ == "__main__":
    unittest.main()
