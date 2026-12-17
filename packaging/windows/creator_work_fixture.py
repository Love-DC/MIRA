"""Local author/cold-recipient fixtures for the installed Windows creator smoke.

This module validates bytes and the installed app's extracted selection. The
caller supplies actual Windows Open/Save input; this never starts software.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import compose_demo
import scout_names
import share_assembly


NAMES = ("River", "Flint")


@dataclass(frozen=True)
class AuthorWork:
    package: Path
    recipe: dict
    fingerprint: str


@dataclass(frozen=True)
class ColdRecipient:
    package: Path
    profile: Path
    temp: Path
    recipe: bytes
    names: bytes
    fingerprint: str
    declared_upstream: str


def create_source(work):
    """Create a baseline with one east relay and occlusion fog in a fresh area."""
    author = Path(work) / "author-fixture"
    author.mkdir()
    choice = compose_demo.derive_child(
        compose_demo.new_selection(), terrain="canal_crossings", routes="external", fog="shadow_fog",
    )
    raw = author / "author-choice.json"
    scout_names.write_pair(raw, choice, NAMES)
    package = share_assembly.pack(raw, author / ("A" + share_assembly.SUFFIX))
    return AuthorWork(package, choice, sha256(package.read_bytes()).hexdigest())


def prepare_recipient(source, derived, work):
    """Prove the website-free handoff carries a real edit and the exact direct source."""
    derived = Path(derived)
    if sha256(source.package.read_bytes()).hexdigest() != source.fingerprint:
        raise RuntimeError("The original author package changed")
    with TemporaryDirectory(prefix="mira-smoke-lineage-", dir=work) as scratch:
        received = share_assembly.open_work(derived, Path(scratch) / "checked")
        raw = received.composition.read_bytes()
        recipe = json.loads(raw)
        fog_off = "fog" in recipe and recipe["fog"] is None
        composition_intact = ({key: value for key, value in recipe.items() if key != "fog"}
                              == {key: value for key, value in source.recipe.items() if key != "fog"})
        print("MIRA_GUI work_recipe "
              f"fog_off={'passed' if fog_off else 'failed'} "
              f"composition_intact={'passed' if composition_intact else 'failed'}", flush=True)
        if not (fog_off and composition_intact):
            raise RuntimeError("The saved remix must preserve the composition and turn fog off")
        if scout_names.read_optional(received.composition) != NAMES:
            raise RuntimeError("The saved remix lost the original scout names")
        if received.declared_upstream != source.fingerprint or received.fingerprint == source.fingerprint:
            raise RuntimeError("The saved remix lacks the exact direct source fingerprint")
        names = scout_names.attachment_for(received.composition).read_bytes()
        archive = derived.read_bytes()
        if sha256(archive).hexdigest() != received.fingerprint:
            raise RuntimeError("The remix changed before handoff")
    root = Path(work) / "cold-recipient"
    root.mkdir()
    (inbox := root / "inbox").mkdir()
    (profile := root / "profile").mkdir()
    (temp := root / "temp").mkdir()
    # C receives exactly one file, with no access path to A in the package.
    package = inbox / ("B" + share_assembly.SUFFIX)
    with package.open("xb") as stream:
        stream.write(archive)
    source.package.rename(source.package.with_name("author fixture unavailable.zip"))
    return ColdRecipient(package, profile, temp, raw, names, received.fingerprint, source.fingerprint)


def recipient_loaded(receipt):
    """Poll external evidence that the cold installed Creator opened the received archive."""
    matches = list(receipt.temp.glob("mira-assembly-work-*/work/composition.json"))
    if len(matches) != 1:
        return False
    choice = matches[0]
    names = scout_names.attachment_for(choice)
    try:
        return choice.read_bytes() == receipt.recipe and names.read_bytes() == receipt.names
    except FileNotFoundError:
        return False
