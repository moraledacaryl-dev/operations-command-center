"""Offline role-media installer. No keys, real profile, or data in this bundle."""
import hashlib
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile

# App-specific immutable manifest and launcher location are added when built.
APP = 'Operations'
EXPECTED = {'staff': {'graded': {'counter:1': {'file': 'HO-28-INV-01.mp4', 'sha256': 'f24312aabbcf0215e3272b500a8a17960728bbfd5702cf948a4261bfab955fe8', 'approved': True}, 'counter:2': {'file': 'HO-30-INV-20.mp4', 'sha256': '4cd6eb547128abf93da8530995684ad50224d28a7f094bab2d3fbd17b68875ef', 'approved': True}, 'counter:4': {'file': 'HO-32-INV-13.mp4', 'sha256': 'c91bac5e9d1a736da9b2d9d3e78ddce60d7e266776a9626b2e9a2037bbb88b53', 'approved': True}, 'receiver:0': {'file': 'HO-33-INV-02.mp4', 'sha256': 'ae9d2be6dff5d49757f36beb494b99769169cfcce5d22cefcb3e32ce7e0b41ab', 'approved': True}, 'cook:2': {'file': 'HO-35-INV-12.mp4', 'sha256': '44e20ec5b62f22f7ddca2a11b78825a4631352bb0522034a43289cf6516864ad', 'approved': True}, 'cook:0': {'file': 'HO-37-INV-03.mp4', 'sha256': 'd6664d98ac1d620e12e77cc7f95de6e8e9b327feb5e9ef7d5b51bd956658c2e8', 'approved': True}, 'procurement:0': {'file': 'HO-39-INV-07.mp4', 'sha256': '6b026f76d92e4f8f6f2e8e04b8ef736e67588563536ab9ec16f2aaf51bf574ae', 'approved': True}, 'reception:0': {'file': 'HO-54-CX-03.mp4', 'sha256': 'ee1b786bbca6fcd6677a16a60401e58105f035a2becd391283701ad607319180', 'approved': True}, 'reception:1': {'file': 'HO-57-CX-05.mp4', 'sha256': '38789cf65faaf1e9e509dfa0bbc5cd9e71c4ad5e53fccd9c2944e44cf9739d76', 'approved': True}, 'staff:0': {'file': 'HO-58-CX-06.mp4', 'sha256': 'ea0691a017aa3adbf6d0ac4dca4744c2e8d50263e849f02db7b8eddca981ae35', 'approved': True}, 'housekeeping:0': {'file': 'HO-63-CX-11.mp4', 'sha256': '3d0cab1ff54667b4bf836c6292c7306a2a1029090a46c9fc3394c0217ffabb21', 'approved': True}, 'housekeeping:1': {'file': 'HO-67-CX-15.mp4', 'sha256': '6d889a2583e0131b396a5fe8bc64be56ed69cf64bf69f56938326c6c20fed3b5', 'approved': True}, 'reception:2': {'approved': True, 'file': 'HO-71-INV-REQUEST-RECEPTION.mp4', 'sha256': 'dd516453632f6a4741c5abcbf099e5cf393a4823b4864e9e3719f110676f8eb7'}, 'staff:1': {'approved': True, 'file': 'HO-72-INV-REQUEST-TEAM.mp4', 'sha256': '002f61c1eeecbbb81d81d8dac7a0fb981b0f6c448bc47526917e3249ae23d10e'}}, 'companion': {'ref-inv-00': {'approved': True, 'file': 'HO-27-INV-00.mp4', 'sha256': '27f0fc2301c30aeacd86e45dde6899a9649bff78f29f6023c0656ae31caac1cf'}, 'ref-inv-23': {'approved': True, 'file': 'HO-31-INV-23.mp4', 'sha256': '6043c7c4a19e95687178f5c9f6fd9059caf536e8fd66e0271d08994e89e77a43'}, 'ref-inv-08': {'approved': True, 'file': 'HO-34-INV-08.mp4', 'sha256': '35c3525d9ec167e4ed32783e28d66e0bcc54826ca9b0ef68b9df080b866d2935'}, 'ref-inv-21': {'approved': True, 'file': 'HO-36-INV-21.mp4', 'sha256': 'cd6e1ad780a532381b7fcce6d1eb25443fe3e86cf50ca00e804d29a92e410d40'}, 'ref-inv-09': {'approved': True, 'file': 'HO-38-INV-09.mp4', 'sha256': 'cf7c11feff62193625df15fdbd23bf4e3d41870ffa152a36308b7522ddf5a794'}, 'ref-inv-18': {'approved': True, 'file': 'HO-40-INV-18.mp4', 'sha256': 'f16929b8f99f1dea74f7542b154b925fa05ed1469f046824ddcb0efec67eac84'}, 'ref-cx-10': {'approved': True, 'file': 'HO-62-CX-10.mp4', 'sha256': '2bd399554ff281423e8226ed784ded2360678e2c682babaa186f18ad22914333'}, 'ref-cx-13': {'approved': True, 'file': 'HO-65-CX-13.mp4', 'sha256': '79484b4bf29a517fb140f613aa01471eaaddb270bc961acbe0d02234e51d2248'}, 'ref-cx-18': {'approved': True, 'file': 'HO-69-CX-18.mp4', 'sha256': '56f449eb15cef85f41aca0930f3d4a08e6aa34cc241c7c8be1a02a6bf2c6f20e'}, 'ref-inv-request-practice': {'approved': True, 'file': 'HO-73-INV-REQUEST-PRACTICE.mp4', 'sha256': '72e339dc63239fbf3ac5b21bb1398cc36f72547b4a8eb2bf32a438b15ae72690'}}}, 'manager': {'graded': {'manager:5': {'file': 'HO-43-INV-16.mp4', 'sha256': '85a13796b26458a1a7dedcd60a5f80ab0c73f18ceacda64ef66b41a127c2f9ff', 'approved': True}, 'manager:3': {'file': 'HO-44-INV-05.mp4', 'sha256': '24300def1bb5597c36b8cee56e74dc2fd82f5a179fa7e62893b6ba03e6e09c3f', 'approved': True}, 'manager:2': {'file': 'HO-46-INV-04.mp4', 'sha256': '4600fa4a63b97703330daf1777700f47b37a6d680d23fd50a26c9bb089d21cb6', 'approved': True}, 'manager:4': {'file': 'HO-47-INV-14.mp4', 'sha256': 'a4dab271bae63a376511fdaa7e5f494012a0bbcd3320075597bd4d3c5b409667', 'approved': True}, 'lead:0': {'file': 'HO-64-CX-12.mp4', 'sha256': 'cf4bb31f6b339ed94fc03ed0a2fdeb3cc523b0c1872018829002e4759e6fd5ef', 'approved': True}}, 'companion': {'ref-inv-24': {'approved': True, 'file': 'HO-41-INV-24.mp4', 'sha256': 'a79c28e828a82c3af67d08da2f9f219efcab2e7664e32557e9869daf3f55432f'}, 'ref-inv-15': {'approved': True, 'file': 'HO-42-INV-15.mp4', 'sha256': '71252ccd8fe7a628e04fa07b95d8a43b57f1d518703cb4d7c027d17905517576'}, 'ref-inv-22': {'approved': True, 'file': 'HO-45-INV-22.mp4', 'sha256': '5e74c9816c20f08738013c3dfff12bd794162bbb01fe774a00bf5db66ca316a7'}, 'ref-inv-17': {'approved': True, 'file': 'HO-48-INV-17.mp4', 'sha256': 'b7b9920e737abfa2781719a481dbbcab04ee2f21e563d6817f6e161bec2ecb03'}, 'ref-inv-19': {'approved': True, 'file': 'HO-49-INV-19.mp4', 'sha256': '77d8ee95774e0ed97488560c07c41ae7abf5ce3b3478db753f6b5d2722f92936'}, 'ref-cx-14': {'approved': True, 'file': 'HO-66-CX-14.mp4', 'sha256': 'b9fd95f15e041ec0479c81c64ec807093a3acd26cf3b7b2f45e161f8a6203cef'}, 'ref-cx-19': {'approved': True, 'file': 'HO-70-CX-19.mp4', 'sha256': 'f8907fb8e6dae677280c15e081f36ccf05126f401bbe5e9fee9aeb5a60121556'}}}}
LAUNCHER = 'Operations Training/HiddenOasisTraining.exe'


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def linked(path):
    if not path.exists() and not path.is_symlink():
        return False
    attrs = getattr(path.lstat(), "st_file_attributes", 0)
    return path.is_symlink() or bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def verify_regular(path):
    if linked(path) or not path.is_file():
        raise ValueError("Missing or unsafe file: " + path.name)


def read_json(path):
    verify_regular(path)
    return json.loads(path.read_text(encoding="utf-8"))


def write_atomic(path, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        json.dump(value, stream, indent=2)
        temp = pathlib.Path(stream.name)
    try:
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def install(bundle, state, expected):
    if linked(bundle) or linked(state) or not bundle.is_dir():
        raise ValueError("Use regular training folders, not shortcuts.")
    group = read_json(bundle / "role-package.json")["group"]
    if group not in expected:
        raise ValueError("Unknown media role package.")
    wanted = expected[group]
    graded, extra = wanted["graded"], wanted["companion"]
    supplied = read_json(bundle / "manifest.json")
    refs = read_json(bundle / "companion-manifest.json")
    if supplied != graded or refs != {"group": group, "entries": extra}:
        raise ValueError("Wrong or changed role manifest.")
    all_entries = list(graded.values()) + list(extra.values())
    for entry in all_entries:
        f = bundle / entry["file"]
        verify_regular(f)
        if sha(f) != entry["sha256"]:
            raise ValueError("Changed video: " + f.name)

    folder = state / "approved-media"
    if linked(folder):
        raise ValueError("The existing local media folder is a shortcut.")
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / "role-package.json"
    if marker.exists() and read_json(marker) != {"group": group}:
        raise ValueError("Different role media already installed. Ask the supervisor; existing work is unchanged.")
    gm = folder / "manifest.json"
    cm = folder / "companion-manifest.json"
    prior = read_json(gm) if gm.exists() else {}
    oldrefs = read_json(cm) if cm.exists() else {"group": group, "entries": {}}
    if not isinstance(prior, dict) or oldrefs.get("group") != group or not isinstance(oldrefs.get("entries"), dict):
        raise ValueError("Existing media manifest is not safe to merge.")
    previous_extra = oldrefs["entries"]
    # Never overwrite older approved bytes or enable a different role. Pending
    # entries are preserved, but unmatched approved entries require trainer review.
    for old, new in [(prior, graded), (previous_extra, extra)]:
        for key, entry in old.items():
            if isinstance(entry, dict) and entry.get("approved") is True and new.get(key) != entry:
                raise ValueError("Existing approved media differs. Ask the supervisor. No records removed.")
    for entry in all_entries:
        target = folder / entry["file"]
        if linked(target) or (target.exists() and (not target.is_file() or sha(target) != entry["sha256"])):
            raise ValueError("Existing media file differs: " + target.name)
    # All checks above succeed before copying; copies are additive and individual
    # files/manifests replace atomically. A cancelled copy can be retried safely.
    for entry in all_entries:
        target = folder / entry["file"]
        if not target.exists():
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
                stage = pathlib.Path(stream.name)
            try:
                shutil.copyfile(bundle / entry["file"], stage)
                if sha(stage) != entry["sha256"]:
                    raise ValueError("Video changed during copy.")
                os.replace(stage, target)
            finally:
                if stage.exists():
                    stage.unlink()
    write_atomic(gm, {**prior, **graded})
    write_atomic(cm, {"group": group, "entries": {**previous_extra, **extra}})
    write_atomic(marker, {"group": group})
    return len({entry["file"] for entry in all_entries})


def self_test():
    with tempfile.TemporaryDirectory() as temp:
        base = pathlib.Path(temp)
        bundle, state = base / "bundle", base / "isolated-state"
        bundle.mkdir()
        state.mkdir()
        history = state / "DO-NOT-CHANGE.txt"
        history.write_text("fictional prior profile", encoding="utf-8")
        content = b"non-media integrity fixture; no real user data"
        clip = bundle / "fixture.mp4"
        clip.write_bytes(content)
        entry = {"approved": True, "file": clip.name, "sha256": hashlib.sha256(content).hexdigest()}
        rows = {"cashier:safe-lesson": entry}
        refs = {"ref-sample": entry}
        expected = {"staff": {"graded": rows, "companion": refs}, "manager": {"graded": {}, "companion": {}}}
        write_atomic(bundle / "role-package.json", {"group": "staff"})
        write_atomic(bundle / "manifest.json", rows)
        write_atomic(bundle / "companion-manifest.json", {"group": "staff", "entries": refs})
        assert install(bundle, state, expected) == 1
        assert install(bundle, state, expected) == 1
        assert history.read_text(encoding="utf-8") == "fictional prior profile"
        clip.write_bytes(b"tampered")
        try:
            install(bundle, state, expected)
            raise AssertionError("Tampered fixture accepted")
        except ValueError:
            pass
        clip.write_bytes(content)
        write_atomic(bundle / "role-package.json", {"group": "manager"})
        write_atomic(bundle / "manifest.json", {})
        write_atomic(bundle / "companion-manifest.json", {"group": "manager", "entries": {}})
        try:
            install(bundle, state, expected)
            raise AssertionError("Cross-role install accepted")
        except ValueError:
            pass
        assert history.read_text(encoding="utf-8") == "fictional prior profile"
        print("PASS: offline role-media install, repeat, hash denial, cross-role denial, history preservation")


def main():
    if sys.argv[1:] == ["--self-test"]:
        self_test()
        return
    if sys.platform != "win32":
        raise RuntimeError("This package is for Windows only.")
    base = pathlib.Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    launcher = base / LAUNCHER
    verify_regular(launcher)
    bundle = base / "training-media"
    local = pathlib.Path(os.environ["LOCALAPPDATA"]) / "HiddenOasis"
    state = local / ("pos-training" if APP == "POS" else "OperationsTraining")
    if linked(state):
        raise ValueError("The local Operations practice folder is a shortcut.")
    state.mkdir(parents=True, exist_ok=True)
    count = install(bundle, state, EXPECTED)
    print("Ready: " + str(count) + " verified training videos.")
    env = dict(os.environ, HO_TRAINING_ROLE_GROUP=read_json(bundle / "role-package.json")["group"])
    subprocess.Popen([str(launcher)], cwd=launcher.parent, env=env)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Training did not open. " + str(exc), file=sys.stderr)
        if sys.argv[1:] != ["--self-test"] and sys.platform == "win32":
            input("Press Enter and ask your supervisor.")
        raise SystemExit(1) from exc
