"""Keep a verified handoff's exact chosen versions as a new local preset."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from desktop.mod_preset_local_variant_ui import checked_local_json
from mods import profile
from mods.library_profiles import _validated_pins, plan_library_selection
from mods.preset_handoff import _small_file


def save_received_preset(window, folder, library, reviewed_pins, reviewed_preset_digest, *, verify_source=None):
    from tkinter import filedialog, messagebox

    destination = filedialog.asksaveasfilename(parent=window, title="另存收到的 MOD 预设（不启用）",
                                              defaultextension=".json", filetypes=[("MOD 预设 JSON", "*.json")],
                                              confirmoverwrite=False)
    if not destination:
        return None
    try:
        if verify_source is not None:
            verify_source()
        target = checked_local_json(destination, existing=False)
        source = checked_local_json(Path(folder) / "preset.json", existing=True)
        parent = target.parent.resolve()
        profile.need(not parent.is_relative_to(source.parent.resolve())
                     and not parent.is_relative_to(Path(library).resolve()), "请选择交接文件夹和 MOD 库以外的位置")
        payload = _small_file(source, profile.MAX)
        with TemporaryDirectory(prefix="mira-verify-handoff-preset-") as directory:
            snapshot = Path(directory) / "preset.json"
            snapshot.write_bytes(payload)
            selected, digest = profile.read(snapshot)
            profile.need(digest == reviewed_preset_digest and _validated_pins(selected) == reviewed_pins,
                         "交接预设字节已改变，请重新打开交接")
            plan_library_selection(library, selected)
        with target.open("xb") as output:
            output.write(payload)
    except (BadZipFile, OSError, ValueError, RuntimeError):
        messagebox.showerror("未另存交接预设", "交接或本地库已变化，或目标不是新文件。没有覆盖或启用任何内容。", parent=window)
        return None
    return target
