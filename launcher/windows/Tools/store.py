"""The Microsoft Store copy of RoleBand: its package identity, and the check a package passes before it is uploaded.

The identity is what Partner Center shows under Product management > Product identity, committed in
`launcher/windows/store-identity.json`. A Store bundle is built from it with `assemble.py --channel store`;
`--store-test` builds one under a fixed test identity instead, to install and try locally, which `check` refuses.

`check --package <file.msix>` reads the package's own manifest and refuses one that Partner Center would not match
to the committed identity, or that keeps the GitHub copy's data folder or the capability it needs.
"""

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from identity import FOUNDATION, PACKAGE_NAME, PUBLISHER

WINDOWS = Path(__file__).resolve().parents[1]
IDENTITY_FILE = "launcher/windows/store-identity.json"
FIELDS = ("package_name", "publisher", "publisher_display_name", "display_name")
#: A package built to try the Store copy on one machine. Partner Center never names it, so it is never uploaded.
TEST_IDENTITY = {"format": 1, "package_name": "RoleBand.StoreTest", "publisher": "CN=RoleBand Store Test",
                 "publisher_display_name": "RoleBand", "display_name": "RoleBand Store test"}
#: Windows' rule for a package name: letters, digits, dots and hyphens, 3 to 50 of them.
NAME = re.compile(r"[-.A-Za-z0-9]{3,50}")
RESCAP = "{http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities}"
VIRTUALIZATION = "{http://schemas.microsoft.com/appx/manifest/virtualization/windows10}"
UAP = "{http://schemas.microsoft.com/appx/manifest/uap/windows10}"


def _trial(manifest: Path) -> tuple[str, str]:
    stated = ElementTree.parse(manifest).getroot().find(f"{FOUNDATION}Identity")
    return stated.get("Name"), stated.get("Publisher")


def read_store_identity(record: object, manifest: Path = WINDOWS / "AppxManifest.xml") -> dict:
    """The Store copy's identity from Partner Center, refusing one not filled in or one that names the GitHub copy's
    package or publisher, or the trial's, which Windows would take for that app."""
    if not isinstance(record, dict) or record.get("format") != 1:
        raise ValueError(f"{IDENTITY_FILE} is damaged")
    missing = [field for field in FIELDS if not isinstance(record.get(field), str) or not record[field].strip()]
    if missing:
        raise ValueError(f"Fill {', '.join(missing)} in {IDENTITY_FILE} from Partner Center: "
                         "Product management > Product identity")
    if not NAME.fullmatch(record["package_name"]):
        raise ValueError(f"{record['package_name']} is not a package name Windows accepts")
    if not record["publisher"].startswith("CN="):
        raise ValueError(f"{record['publisher']} is not a publisher as Partner Center shows it (CN=...)")
    trial_name, trial_publisher = _trial(manifest)
    for name, publisher, whose in ((PACKAGE_NAME, PUBLISHER, "the GitHub copy's"), (trial_name, trial_publisher, "the trial's")):
        if record["package_name"].lower() == name.lower() or record["publisher"] == publisher:
            raise ValueError(f"The Store copy's identity names {whose} package or publisher")
    return {"format": 1, **{field: record[field] for field in FIELDS}}


def store_identity(root: Path, test: bool = False) -> dict:
    """The identity a Store bundle is built with: the committed one from Partner Center, or the test identity."""
    if test:
        return dict(TEST_IDENTITY)
    path = root / IDENTITY_FILE
    if not path.is_file():
        raise ValueError(f"A Store build needs {IDENTITY_FILE}")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{IDENTITY_FILE} is damaged") from error
    return read_store_identity(record, root / "launcher/windows/AppxManifest.xml")


def filled(root: Path) -> dict | None:
    """The committed Store identity once it is filled in, for a GitHub build to recognise the Store copy; None while it
    holds no values at all. One filled in part way is refused, so a mistake is found before a release, not at upload."""
    path = root / IDENTITY_FILE
    if not path.is_file():
        return None
    record = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(record, dict) and record.get("format") == 1 and all(record.get(field) is None for field in FIELDS):
        return None
    return read_store_identity(record, root / "launcher/windows/AppxManifest.xml")


def check(package: Path, identity: dict) -> list[str]:
    """What stops `package` from being uploaded as the Store copy named by `identity`; empty when nothing does."""
    if identity["package_name"] == TEST_IDENTITY["package_name"]:
        return ["The identity is the local test identity, which Partner Center never names"]
    with zipfile.ZipFile(package) as archive:
        manifest = ElementTree.fromstring(archive.read("AppxManifest.xml"))
        entries = archive.namelist()
    stated = manifest.find(f"{FOUNDATION}Identity")
    properties = manifest.find(f"{FOUNDATION}Properties")
    problems = []
    for attribute, field in (("Name", "package_name"), ("Publisher", "publisher")):
        if stated.get(attribute) != identity[field]:
            problems.append(f"Identity {attribute} is {stated.get(attribute)}, not {identity[field]} from Partner Center")
    for element, field in (("DisplayName", "display_name"), ("PublisherDisplayName", "publisher_display_name")):
        value = properties.findtext(f"{FOUNDATION}{element}")
        if value != identity[field]:
            problems.append(f"{element} is {value}, not {identity[field]} from Partner Center")
    version = stated.get("Version", "").split(".")
    if len(version) != 4 or version[3] != "0":
        problems.append(f"Version {stated.get('Version')} must end in .0: the Store keeps the fourth part")
    # Microsoft's package requirements: a Store version's first part cannot be 0 (decision 0049).
    if version[0].isdigit() and int(version[0]) == 0:
        problems.append(f"Version {stated.get('Version')} starts with 0, which the Store does not accept: "
                        "release 1.0.0 or later first")
    if stated.get("ProcessorArchitecture") != "x64":
        problems.append("The package is not the x64 build")
    if properties.find(f"{VIRTUALIZATION}FileSystemWriteVirtualization") is not None:
        problems.append("The package keeps a folder outside its own: a Store copy keeps its data in its package's folder")
    capabilities = {capability.get("Name") for capability in manifest.iter(f"{RESCAP}Capability")}
    if "unvirtualizedResources" in capabilities:
        problems.append("The package declares unvirtualizedResources, which the Store copy does not use")
    if "runFullTrust" not in capabilities:
        problems.append("The package does not declare runFullTrust, which the app and its engine need")
    if any(entry.lower().startswith("resources/plugin-wheels/") for entry in entries):
        problems.append("The package carries plugin wheels, which the Store copy does not run (decision 0049)")
    applications = manifest.find(f"{FOUNDATION}Applications")
    names = {visual.get("DisplayName") for visual in applications.iter(f"{UAP}VisualElements")}
    if identity["display_name"] not in names:
        problems.append(f"No application is shown as {identity['display_name']}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="action", required=True)
    verify = commands.add_parser("check")
    verify.add_argument("--package", type=Path, required=True, help="the .msix Package.ps1 wrote from a Store bundle")
    args = parser.parse_args(argv)
    try:
        identity = store_identity(WINDOWS.parents[1])
        problems = check(args.package, identity)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError) as error:
        parser.exit(1, f"{error}\n")
    if problems:
        parser.exit(1, "".join(f"{problem}\n" for problem in problems))
    print(f"{args.package.name} is {identity['package_name']} by {identity['publisher']}: ready to upload")


if __name__ == "__main__":
    sys.exit(main())
