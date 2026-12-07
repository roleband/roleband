import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

WINDOWS = Path(__file__).resolve().parents[1]
SHELL = shutil.which("pwsh") or "powershell"
SDK = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Windows Kits/10/bin/10.0.26100.0/x64"


@unittest.skipUnless(os.name == "nt" and (SDK / "makeappx.exe").is_file(), "Windows package tooling requires Windows SDK 10.0.26100.0")
class CommandManifestTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="roleband-command-package-")
        self.root = Path(self.temporary.name)
        self.bundle = self.root / "bundle"
        runtime = self.bundle / "Resources/runtime"
        runtime.mkdir(parents=True)
        shutil.copyfile(sys.executable, runtime / "python.exe")
        base = Path(sys._base_executable).parent
        for name in ("python3.dll", f"python{sys.version_info.major}{sys.version_info.minor}.dll"):
            if (base / name).is_file():
                shutil.copyfile(base / name, runtime / name)
        (runtime / "pyvenv.cfg").write_text(f"home = {base}\ninclude-system-site-packages = false\n", encoding="utf-8")

    def tearDown(self):
        assert self.root.resolve().parent == Path(tempfile.gettempdir()).resolve()
        assert self.root.name.startswith("roleband-command-package-")
        self.temporary.cleanup()

    def manifest(self, channel, script=WINDOWS):
        """The manifest `script`'s Package.ps1 writes into the bundle for `channel`; it reads the manifest beside it."""
        resources = self.bundle / "Resources"
        if channel == "trial":
            marker = {"format": 1, "trial_only": True, "trial_id": "a" * 32, "dirty_paths": []}
            name = "trial.json"
        else:
            marker = {"format": 1, "channel": "release", "version": "0.0.0", "dirty_paths": []}
            name = "build.json"
            (resources / "release-identity.json").write_text(json.dumps({
                "package_name": "RoleBand.RoleBand", "publisher": "CN=RoleBand Manifest Fixture",
            }), encoding="utf-8")
        (resources / name).write_text(json.dumps(marker), encoding="utf-8")
        hashes = {str(file.relative_to(self.bundle)): hashlib.sha256(file.read_bytes()).hexdigest()
                  for file in self.bundle.rglob("*") if file.is_file()}
        (self.bundle / "bundle-hashes.json").write_text(json.dumps(hashes), encoding="utf-8")
        result = subprocess.run([SHELL, "-NoProfile", "-File", str(script / "Package.ps1"),
                                 "-Bundle", str(self.bundle), "-Destination", str(self.root / "fixture.msix")],
                                capture_output=True, text=True, encoding="utf-8", timeout=60)
        # An absent resource index stops the fixture after the real manifest transformation.
        self.assertIn("no RoleBand.App.pri", result.stdout + result.stderr)
        self.assertNotEqual(result.returncode, 0)
        return ElementTree.parse(self.bundle / "AppxManifest.xml").getroot()

    NAMESPACE = {"m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
                 "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
                 "uap5": "http://schemas.microsoft.com/appx/manifest/uap/windows10/5"}

    def names(self, manifest):
        """Each application's display name and description, by its Id."""
        return {application.get("Id"): (visual.get("DisplayName"), visual.get("Description"))
                for application in manifest.findall("m:Applications/m:Application", self.NAMESPACE)
                for visual in application.findall("uap:VisualElements", self.NAMESPACE)}

    def test_release_and_trial_aliases_do_not_claim_each_others_name(self):
        namespace = self.NAMESPACE
        trial = self.manifest("trial")
        self.assertEqual(["roleband-trial.exe"], [alias.get("Alias") for alias in trial.findall(".//uap5:ExecutionAlias", namespace)])
        self.assertEqual({"App": ("RoleBand Windows trial", "RoleBand synthetic development trial"),
                          "Command": ("RoleBand command", "RoleBand command")}, self.names(trial))
        (self.bundle / "Resources/trial.json").unlink()
        release = self.manifest("release")
        self.assertEqual(["roleband.exe"], [alias.get("Alias") for alias in release.findall(".//uap5:ExecutionAlias", namespace)])
        self.assertEqual({"App": ("RoleBand", "RoleBand"), "Command": ("RoleBand command", "RoleBand command")}, self.names(release))
        application = release.find("m:Applications/m:Application[@Id='Command']", namespace)
        self.assertEqual(r"Command\roleband.exe", application.get("Executable"))
        uap10 = "{http://schemas.microsoft.com/appx/manifest/uap/windows10/10}"
        self.assertEqual("console", application.get(uap10 + "Subsystem"))
        self.assertEqual("true", application.get(uap10 + "SupportsMultipleInstances"))
        self.assertEqual("RoleBand.App.exe", release.find("m:Applications/m:Application[@Id='App']", namespace).get("Executable"))

    def test_a_release_names_its_app_whichever_application_the_manifest_lists_first(self):
        # A copy of the script beside a manifest that lists the command first: the release name still goes to the app.
        script = self.root / "script"
        (script / "Tools").mkdir(parents=True)
        (script / "Assets").mkdir()
        shutil.copyfile(WINDOWS / "Package.ps1", script / "Package.ps1")
        shutil.copyfile(WINDOWS / "Tools/pe_certificates.py", script / "Tools/pe_certificates.py")
        text = (WINDOWS / "AppxManifest.xml").read_text(encoding="utf-8")
        applications = re.findall(r"    <Application Id=\"(?:App|Command)\".*?</Application>\n", text, re.S)
        self.assertEqual(2, len(applications))
        (script / "AppxManifest.xml").write_text(text.replace("".join(applications), "".join(reversed(applications))),
                                                 encoding="utf-8", newline="")
        release = self.manifest("release", script)
        self.assertEqual(["Command", "App"],
                         [application.get("Id") for application in release.findall("m:Applications/m:Application", self.NAMESPACE)])
        self.assertEqual({"App": ("RoleBand", "RoleBand"), "Command": ("RoleBand command", "RoleBand command")}, self.names(release))

    def test_windows_sdk_accepts_the_console_alias_in_both_channels(self):
        # Valid GUI/console PE fixtures exercise manifest validation without activating an app.
        system = Path(os.environ["SYSTEMROOT"]) / "System32"
        shutil.copyfile(system / "notepad.exe", self.bundle / "RoleBand.App.exe")
        (self.bundle / "Command").mkdir()
        shutil.copyfile(system / "where.exe", self.bundle / "Command/roleband.exe")
        for channel in ("trial", "release"):
            if channel == "release":
                (self.bundle / "Resources/trial.json").unlink()
            self.manifest(channel)
            result = subprocess.run([str(SDK / "makeappx.exe"), "pack", "/d", str(self.bundle),
                                     "/p", str(self.root / f"{channel}.msix"), "/o"],
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(0, result.returncode, result.stdout[-3000:] + result.stderr[-3000:])
