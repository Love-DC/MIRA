"""Edit only the enabled flags of a fully verified preset, in a separate local copy."""
from pathlib import Path

from desktop.mod_preset_draft_ui import choose_mod_preset_draft
from desktop.mod_preset_local_variant_ui import checked_local_json
from mods import profile
from mods.library_profiles import _validated_pins, plan_library_selection
from tools.mod_creator import canonical


def _reviewed_pins(plan):
    reviewed = {}
    for enabled, field in ((True, "ordered"), (False, "disabled_records")):
        for item in plan.get(field, ()):
            reviewed[item["id"]] = {"version": item["version"], "sha256": item["sha256"], "enabled": enabled}
    return reviewed


def _same_versions(before, after):
    def exact(pins):
        return {name: (pin["version"], pin["sha256"]) for name, pin in pins.items()}

    return exact(before) == exact(after)


def save_edited_preset(window, library, received, reviewed_plan):
    from tkinter import filedialog, messagebox

    try:
        source = checked_local_json(received, existing=True)
        original, original_sha = profile.read(source)
        pins = _validated_pins(original)
        profile.need(1 <= len(pins) <= 32 and pins == _reviewed_pins(reviewed_plan),
                     "原预设已变化")
        plan_library_selection(library, original)
        ordered = tuple(sorted(pins.items()))
        records = tuple((name, pin["version"], pin["sha256"]) for name, pin in ordered)
        initial = tuple(pin["enabled"] for _, pin in ordered)
        edited = choose_mod_preset_draft(window, library, records, initial_states=initial)
        if edited is None:
            return None
        edited_pins = _validated_pins(edited)
        profile.need(_same_versions(pins, edited_pins), "只能改启停")
        selected = filedialog.asksaveasfilename(
            parent=window, title="另存预设的启停副本（不启用）", defaultextension=".json",
            filetypes=[("MOD 预设 JSON", "*.json")], confirmoverwrite=False,
        )
        if not selected:
            return None
        target = checked_local_json(selected, existing=False)
        profile.need(not target.parent.resolve().is_relative_to(Path(library).resolve()), "请选择库外的新 JSON")
        _, current_sha = profile.read(checked_local_json(source, existing=True))
        profile.need(current_sha == original_sha, "源文件在确认期间变化")
        plan_library_selection(library, edited)
        with target.open("xb") as output:
            output.write(canonical(edited))
    except (OSError, ValueError, RecursionError):
        messagebox.showerror(
            "没有另存启停副本", "原预设或库记录已变化、依赖未通过校验，或目标不是新文件。未覆盖或启用任何内容。",
            parent=window,
        )
        return None
    return target
