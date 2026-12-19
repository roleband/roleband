import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from identity import PACKAGE_NAME, PUBLISHER
from store import FIELDS, TEST_IDENTITY, check, filled, store_identity

WINDOWS = Path(__file__).resolve().parents[1]
#: As Partner Center's Product identity page shows them; the values are synthetic.
PARTNER_CENTER = {"format": 1, "package_name": "12345RoleBandFixture.RoleBand",
                  "publisher": "CN=0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9",
                  "publisher_display_name": "RoleBand Fixture", "display_name": "RoleBand"}


class StoreIdentityTests(unittest.TestCase):
    """The Store copy is only ever Partner Center's package: a file not filled in, or one that would make Windows take
    the Store copy for the GitHub copy or the trial, is refused before anything is built."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        (self.root / "launcher/windows").mkdir(parents=True)
        shutil.copyfile(WINDOWS / "AppxManifest.xml", self.root / "launcher/windows/AppxManifest.xml")

    def tearDown(self):
        self.directory.cleanup()

    def write(self, record):
        (self.root / "launcher/windows/store-identity.json").write_text(json.dumps(record), encoding="utf-8")

    def test_the_committed_file_is_empty_or_partner_center_s_whole_identity(self):
        committed = json.loads((WINDOWS / "store-identity.json").read_text(encoding="utf-8"))
        identity = filled(WINDOWS.parents[1])
        if identity is None:
            self.assertEqual({"format": 1, **dict.fromkeys(FIELDS)}, committed)
        else:
            self.assertEqual(committed, identity)
            self.assertNotEqual(TEST_IDENTITY["package_name"], identity["package_name"])

    def test_an_empty_file_names_where_its_values_come_from(self):
        self.write({"format": 1, **dict.fromkeys(FIELDS)})
        self.assertIsNone(filled(self.root))
        with self.assertRaisesRegex(ValueError, "Fill package_name, publisher, publisher_display_name, display_name "
                                                "in launcher/windows/store-identity.json from Partner Center: "
                                                "Product management > Product identity"):
            store_identity(self.root)

    def test_partner_center_s_identity_is_taken_as_it_is(self):
        self.write(PARTNER_CENTER)
        self.assertEqual(PARTNER_CENTER, store_identity(self.root))
        self.assertEqual(PARTNER_CENTER, filled(self.root))

    def test_a_missing_or_blank_value_is_named(self):
        for field in FIELDS:
            for value in (None, "", "  ", 7):
                with self.subTest(field=field, value=value):
                    self.write({**PARTNER_CENTER, field: value})
                    with self.assertRaisesRegex(ValueError, f"Fill {field} in"):
                        store_identity(self.root)

    def test_the_github_copy_s_or_the_trial_s_identity_is_refused(self):
        for fields in ({"package_name": PACKAGE_NAME}, {"package_name": PACKAGE_NAME.upper()}, {"publisher": PUBLISHER},
                       {"package_name": "RoleBand.Windows.Trial"}, {"publisher": "CN=RoleBand Windows Trial"}):
            with self.subTest(fields=fields):
                self.write({**PARTNER_CENTER, **fields})
                with self.assertRaisesRegex(ValueError, "names the (GitHub copy's|trial's) package or publisher"):
                    store_identity(self.root)

    def test_values_windows_or_partner_center_would_not_accept_are_refused(self):
        for fields, reason in (({"package_name": "Role Band"}, "not a package name"),
                               ({"package_name": "RB"}, "not a package name"),
                               ({"package_name": "R" * 51}, "not a package name"),
                               ({"publisher": "O=RoleBand"}, "not a publisher as Partner Center shows it")):
            with self.subTest(fields=fields):
                self.write({**PARTNER_CENTER, **fields})
                with self.assertRaisesRegex(ValueError, reason):
                    store_identity(self.root)
        for damaged in ("[]", '{"format": 2}'):
            (self.root / "launcher/windows/store-identity.json").write_text(damaged, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "damaged"):
                store_identity(self.root)
        (self.root / "launcher/windows/store-identity.json").write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "damaged"):
            store_identity(self.root)
        (self.root / "launcher/windows/store-identity.json").unlink()
        with self.assertRaisesRegex(ValueError, "needs launcher/windows/store-identity.json"):
            store_identity(self.root)

    def test_a_test_build_uses_the_test_identity_whatever_the_file_holds(self):
        self.write({"format": 1, **dict.fromkeys(FIELDS)})
        self.assertEqual(TEST_IDENTITY, store_identity(self.root, test=True))
        self.assertIsNone(filled(self.root), "a file not filled in names no Store copy for a release to look for")

    def test_a_file_filled_in_part_way_stops_a_release_build(self):
        self.write({**dict.fromkeys(FIELDS), "format": 1, "package_name": PARTNER_CENTER["package_name"]})
        with self.assertRaisesRegex(ValueError, "Fill publisher, publisher_display_name, display_name"):
            filled(self.root)


def package(directory: Path, manifest: str, files: tuple[str, ...] = ()) -> Path:
    path = directory / "RoleBand.msix"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("AppxManifest.xml", manifest)
        for name in files:
            archive.writestr(name, b"")
    return path


def store_manifest(identity=PARTNER_CENTER, version="1.0.0.0") -> str:
    """A Store package's manifest, rewritten from the template here; `test_command_package` runs `check` on the one
    Package.ps1 itself writes."""
    text = (WINDOWS / "AppxManifest.xml").read_text(encoding="utf-8")
    start = text.index("    <virtualization:FileSystemWriteVirtualization>")
    end = text.index("</virtualization:FileSystemWriteVirtualization>\n") + len("</virtualization:FileSystemWriteVirtualization>\n")
    text = text[:start] + text[end:]
    text = text.replace('    <rescap:Capability Name="unvirtualizedResources" />\n', "")
    text = text.replace('Name="RoleBand.Windows.Trial" Publisher="CN=RoleBand Windows Trial" Version="0.1.1.1"',
                        f'Name="{identity["package_name"]}" Publisher="{identity["publisher"]}" Version="{version}"')
    text = text.replace("<DisplayName>RoleBand Windows trial</DisplayName>", f"<DisplayName>{identity['display_name']}</DisplayName>")
    text = text.replace("<PublisherDisplayName>RoleBand</PublisherDisplayName>",
                        f"<PublisherDisplayName>{identity['publisher_display_name']}</PublisherDisplayName>")
    return text.replace('DisplayName="RoleBand Windows trial" Description="RoleBand synthetic development trial"',
                        f'DisplayName="{identity["display_name"]}" Description="{identity["display_name"]}"')


class PackageCheckTests(unittest.TestCase):
    """`store.py check` is the last step before upload: it reads the package's own manifest."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)

    def tearDown(self):
        self.directory.cleanup()

    def test_a_store_package_with_partner_center_s_identity_is_ready(self):
        self.assertEqual([], check(package(self.root, store_manifest()), PARTNER_CENTER))

    def test_the_test_identity_is_never_ready_to_upload(self):
        self.assertEqual(["The identity is the local test identity, which Partner Center never names"],
                         check(package(self.root, store_manifest(TEST_IDENTITY)), TEST_IDENTITY))

    def test_another_identity_or_display_name_is_named(self):
        other = {**PARTNER_CENTER, "package_name": "999Other.RoleBand", "publisher_display_name": "Someone"}
        problems = check(package(self.root, store_manifest(other)), PARTNER_CENTER)
        self.assertEqual(["Identity Name is 999Other.RoleBand, not 12345RoleBandFixture.RoleBand from Partner Center",
                          "PublisherDisplayName is Someone, not RoleBand Fixture from Partner Center"], problems)

    def test_a_revision_other_than_zero_is_refused(self):
        problems = check(package(self.root, store_manifest(version="1.0.0.3")), PARTNER_CENTER)
        self.assertEqual(["Version 1.0.0.3 must end in .0: the Store keeps the fourth part"], problems)

    def test_a_package_that_carries_plugin_wheels_is_refused(self):
        wheel = "Resources/plugin-wheels/roleband_plugin_sdk-0.1.0-py3-none-any.whl"
        self.assertEqual(["The package carries plugin wheels, which the Store copy does not run (decision 0049)"],
                         check(package(self.root, store_manifest(), (wheel, "Resources/engine/tracker/__init__.py")),
                               PARTNER_CENTER))
        # Negative control: the engine's own files, the SDK among them in the runtime, are not plugin wheels.
        self.assertEqual([], check(package(self.root, store_manifest(), (
            "Resources/engine/tracker/plugins/host.py",
            "Resources/runtime/Lib/site-packages/roleband_plugin_sdk/__init__.py")), PARTNER_CENTER))

    def test_a_version_before_1_0_0_is_refused(self):
        for version in ("0.4.1.0", "0.0.1.0", "00.9.0.0"):
            with self.subTest(version=version):
                self.assertEqual([f"Version {version} starts with 0, which the Store does not accept: "
                                  "release 1.0.0 or later first"],
                                 check(package(self.root, store_manifest(version=version)), PARTNER_CENTER))
        for version in ("1.0.0.0", "10.2.3.0"):
            with self.subTest(version=version):
                self.assertEqual([], check(package(self.root, store_manifest(version=version)), PARTNER_CENTER))

    def test_the_github_copy_s_kept_folder_and_capability_are_refused(self):
        kept = (WINDOWS / "AppxManifest.xml").read_text(encoding="utf-8")
        start = kept.index("    <virtualization:FileSystemWriteVirtualization>")
        end = kept.index("  </Properties>")
        manifest = store_manifest().replace("  </Properties>", kept[start:end] + "  </Properties>", 1)
        manifest = manifest.replace('    <rescap:Capability Name="runFullTrust" />',
                                    '    <rescap:Capability Name="runFullTrust" />\n    <rescap:Capability Name="unvirtualizedResources" />')
        self.assertEqual(["The package keeps a folder outside its own: a Store copy keeps its data in its package's folder",
                          "The package declares unvirtualizedResources, which the Store copy does not use"],
                         check(package(self.root, manifest), PARTNER_CENTER))

    def test_a_package_without_full_trust_or_for_another_architecture_is_refused(self):
        manifest = store_manifest().replace('    <rescap:Capability Name="runFullTrust" />\n', "")
        manifest = manifest.replace('ProcessorArchitecture="x64"', 'ProcessorArchitecture="arm64"')
        self.assertEqual(["The package is not the x64 build",
                          "The package does not declare runFullTrust, which the app and its engine need"],
                         check(package(self.root, manifest), PARTNER_CENTER))


if __name__ == "__main__":
    unittest.main()
