"""Validate offline catalog and artifact integrity; never authorize execution."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

TARGETS = {
    ("windows", "x86_64", "zip"), ("android", "arm64", "apk"),
    ("linux", "x86_64", "tar.gz"), ("linux", "arm64", "tar.gz"),
}
METADATA_MAX = 256 * 1024
ARTIFACT_MAX = 8 * 1024**3


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact(obj, *keys):
    require(type(obj) is dict and set(obj) == set(keys), "字段不符合协议：" + ", ".join(keys))


def matches(value, pattern):
    return type(value) is str and re.fullmatch(pattern, value) is not None


def schema(obj):
    require(type(obj["schema"]) is int and obj["schema"] == 1, "不支持的协议版本")


def identity(app_id, channel):
    require(matches(app_id, r"[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*") and len(app_id) <= 64, "无效的应用 ID")
    require(type(channel) is str and channel in {"stable", "preview"}, "无效的发行渠道")


def validate_catalog(obj):
    exact(obj, "schema", "apps")
    schema(obj)
    apps = obj["apps"]
    require(type(apps) is list and len(apps) <= 256, "无效的目录大小")
    seen = set()
    for app in apps:
        exact(app, "app_id", "channel", "manifest")
        a, c = app["app_id"], app["channel"]
        identity(a, c)
        require((a, c) not in seen, "重复应用及渠道")
        require(app["manifest"] == f"releases/{a}/{c}.json", "无效的发行清单路径")
        seen.add((a, c))
    return apps


def validate_release(obj, app):
    exact(obj, "schema", "app_id", "channel", "sequence", "version", "artifacts")
    schema(obj)
    a, c, seq = obj["app_id"], obj["channel"], obj["sequence"]
    identity(a, c)
    require((a, c) == (app["app_id"], app["channel"]), "发行身份与目录不一致")
    require(type(seq) is int and 1 <= seq <= 2**53 - 1, "无效的发行序号")
    require(matches(obj["version"], r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}"), "无效的显示版本")
    artifacts = obj["artifacts"]
    require(type(artifacts) is list and 1 <= len(artifacts) <= len(TARGETS), "无效的制品列表")
    prefix, selectors, targets = f"artifacts/{a}/{c}/{seq}/", set(), set()
    for item in artifacts:
        exact(item, "target", "platform", "arch", "kind", "size", "sha256")
        name, p, arch, kind, size, digest = (item[k] for k in ("target", "platform", "arch", "kind", "size", "sha256"))
        require(all(type(v) is str for v in (p, arch, kind)) and (p, arch, kind) in TARGETS, "不支持的平台制品")
        require((p, arch) not in selectors, "重复平台制品")
        require(matches(name, re.escape(prefix) + r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}") and name.endswith("." + kind), "制品必须在自己的应用、渠道和序号目录")
        require(name.casefold() not in targets, "重复制品路径")
        require(type(size) is int and 1 <= size <= ARTIFACT_MAX, "无效的制品大小")
        require(matches(digest, r"[0-9a-f]{64}"), "无效的 SHA-256")
        selectors.add((p, arch))
        targets.add(name.casefold())
    return artifacts


def _unique(pairs):
    obj = {}
    for key, val in pairs:
        require(key not in obj, "重复 JSON 字段")
        obj[key] = val
    return obj


def read_json(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(METADATA_MAX + 1)
    require(len(raw) <= METADATA_MAX, "元数据过大")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)


def local_file(root, name):
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), "目录必须是真实目录")
    current = root
    for part in name.split("/"):
        require(part not in {"", ".", ".."} and "\\" not in part and ":" not in part, "无效的本地路径")
        current /= part
        require(not current.is_symlink(), "不接受制品树中的符号链接")
    require(current.is_file(), "缺少文件：" + name)
    return current


def check_stream(stream, size, sha):
    digest, remaining = hashlib.sha256(), size
    while remaining:
        data = stream.read(min(remaining, 1024 * 1024))
        require(bool(data), "制品短于声明大小")
        digest.update(data)
        remaining -= len(data)
    require(not stream.read(1), "制品长于声明大小")
    require(digest.hexdigest() == sha, "制品 SHA-256 不匹配")


def verify_local(directory):
    """Read a private, stable local folder; hashes do not establish trust."""
    root = Path(directory)
    require(root.is_dir() and not root.is_symlink(), "目录必须是真实目录")
    root = root.resolve(strict=True)
    apps = validate_catalog(read_json(local_file(root, "catalog.json")))
    count = 0
    for app in apps:
        release = read_json(local_file(root, app["manifest"]))
        for artifact in validate_release(release, app):
            with local_file(root, artifact["target"]).open("rb") as stream:
                check_stream(stream, artifact["size"], artifact["sha256"])
            count += 1
    return len(apps), count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory")
    args = parser.parse_args()
    try:
        apps, artifacts = verify_local(args.directory)
    except (OSError, ValueError, RecursionError) as error:
        print(f"验证失败：{error}", file=sys.stderr)
        return 1
    print(f"本地一致性：{apps} 个目录项，{artifacts} 个制品；尚未验证发布者或启动。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
