"""Build a local Frontier Hub preview package containing data declarations only."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import zipfile

from mods import profile

# This preview recognizes the same content sections as the documented examples.
# Section contents remain game-owned; this is not a runtime validator.
_FIELDS = {"schema", "id", "version", "default_enabled", "provider", "requires",
           "plants", "animals", "items", "buildings", "recipes", "work_time_factor", "assembly_selection"}


def canonical(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False) + "\n").encode("utf-8")


def _catalog_bytes(entry):
    catalog = canonical({"schema": 1, "modules": [entry]})
    profile.need(len(catalog) <= profile.MAX, "catalog.json 超出大小限制，请缩减依赖声明")
    return catalog


def validate(path: Path):
    manifest, _ = profile.read(path)
    profile.need(not set(manifest) - _FIELDS, "模板预览不支持未知字段")
    name = manifest.get("id")
    profile.need(profile.identity(name), "MOD ID 必须是非保留的 author.name")
    profile.need(type(manifest.get("schema")) is int and manifest["schema"] == 1, "仅支持 schema 1")
    profile.need(profile.version(manifest.get("version")), "版本须为正整数")
    profile.need(manifest.get("default_enabled") is False, "default_enabled 必须为 false")
    profile.need(manifest.get("provider") == "content", "模板只支持 content 类型")
    requires = manifest.get("requires", {})
    profile.need(isinstance(requires, dict) and all(profile.identity(k) and k != name and profile.version(v)
                                                    for k, v in requires.items()),
                 "依赖须指定其他 MOD 的 ID 和精确整数版本")
    for key in ("plants", "animals", "items", "buildings", "recipes"):
        if key in manifest:
            profile.need(isinstance(manifest[key], list) and all(isinstance(row, dict) for row in manifest[key]),
                         f"{key} 必须是对象列表")
    # The Assembly experiment owns this declaration's interpretation. Packaging
    # only checks that it is a data object, not that a game will accept it.
    if "assembly_selection" in manifest:
        profile.need(isinstance(manifest["assembly_selection"], dict), "assembly_selection 必须是数据对象")
    if "work_time_factor" in manifest:
        value = manifest["work_time_factor"]
        profile.need(type(value) in (int, float) and 0 < value < float("inf"),
                     "work_time_factor 必须是有限正数")
    payload = canonical(manifest)
    profile.need(len(payload) <= profile.MAX, "规范化清单超出大小限制")
    entry = {"id": name, "version": manifest["version"], "requires": requires, "conflicts": [],
             "sha256": hashlib.sha256(payload).hexdigest()}
    _catalog_bytes(entry)  # The importer limits each ZIP member independently.
    return payload, entry


def archive(payload, entry):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as package:
        for name, data in (("catalog.json", _catalog_bytes(entry)),
                           (entry["id"] + ".json", payload)):
            metadata = zipfile.ZipInfo(name)
            metadata.create_system = 3
            metadata.external_attr = 0o100644 << 16
            package.writestr(metadata, data)
    return stream.getvalue()


def template_payload(mod_id, kind=None):
    """Build the same editable, inactive template for CLI and desktop use."""
    profile.need(profile.identity(mod_id), "MOD ID 必须是非保留的 author.name")
    profile.need(kind in (None, "animals", "items", "buildings"), "不支持该数据模板类型")
    data = {"schema": 1, "id": mod_id, "version": 1, "default_enabled": False, "provider": "content"}
    if kind is None:
        data["requires"] = {}
    else:
        data[kind] = []
    return canonical(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    template = subs.add_parser("template", help="输出可编辑模板 JSON")
    template.add_argument("id")
    content_kind = template.add_mutually_exclusive_group()
    content_kind.add_argument("--animals", action="store_true", help="输出不声明依赖的动物数据模板")
    content_kind.add_argument("--items", action="store_true", help="输出不声明依赖的物品数据模板")
    content_kind.add_argument("--buildings", action="store_true", help="输出不声明依赖的建筑数据模板")
    for command in ("validate", "pack"):
        task = subs.add_parser(command)
        task.add_argument("manifest", type=Path)
        if command == "pack":
            task.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "template":
            kind = next((key for key in ("animals", "items", "buildings") if getattr(args, key)), None)
            print(template_payload(args.id, kind).decode("utf-8"), end="")
            return
        payload, entry = validate(args.manifest)
        if args.action == "pack":
            profile.need(args.output.suffix.lower() == ".zip", "输出文件须使用 .zip")
            packed = archive(payload, entry)
            with args.output.open("xb") as file:
                file.write(packed)
        else:
            print(canonical(entry).decode("utf-8"), end="")
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(1, f"无法完成 MOD 操作：{error}\n")


if __name__ == "__main__":
    main()
