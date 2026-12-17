"""Bounded presentation-only scout names, beside a local composition."""

import errno
import json
import os
from pathlib import Path
import stat
import unicodedata

MAX_BYTES = 256
SUFFIX = ".names.json"


def attachment_for(composition):
    composition = Path(composition)
    return composition.with_name(composition.name + SUFFIX)


def validate(values):
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        raise ValueError("姓名附件需要两条姓名。")
    for name in values:
        if not isinstance(name, str) or not 1 <= len(name) <= 16 or name != name.strip():
            raise ValueError("每条姓名需要 1 到 16 个可读字符。")
        if unicodedata.category(name[0])[0] not in "LN" or any(
            unicodedata.category(c)[0] not in "LMN" and c not in " .·'–-" for c in name
        ):
            raise ValueError("姓名只允许字母、汉字、数字和少量常用分隔符。")
    return tuple(values)


def read_optional(composition):
    path = attachment_for(composition)
    try:
        attributes = path.lstat()
    except FileNotFoundError:
        return ()
    if (not stat.S_ISREG(attributes.st_mode)
            or getattr(attributes, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("姓名附件必须是普通文件，不能是链接。")
    if attributes.st_size > MAX_BYTES:
        raise ValueError("姓名附件过大。")
    with path.open("rb") as stream:
        payload = stream.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("姓名附件过大。")
    value = json.loads(payload.decode("utf-8"))
    if not isinstance(value, dict) or set(value) != {"scout_names"}:
        raise ValueError("姓名附件只能包含 scout_names。")
    return validate(value["scout_names"])


def _create(path, payload, owned):
    with path.open("xb") as stream:
        owned.append((path, os.fstat(stream.fileno())))
        stream.write(payload)


def _must_not_exist(path):
    if os.path.lexists(path):
        raise FileExistsError(errno.EEXIST, "output already exists", str(path))


def write_pair(composition, value, names=()):
    """Never overwrite a recipe or attachment. Remove only our creation on failure."""
    composition = Path(composition)
    attachment = attachment_for(composition)
    values = validate(names) if names else ()
    recipe = (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _must_not_exist(composition)
    _must_not_exist(attachment)
    owned = []
    try:
        if values:
            payload = (json.dumps({"scout_names": values}, ensure_ascii=False) + "\n").encode("utf-8")
            _create(attachment, payload, owned)
        _create(composition, recipe, owned)
        if not values:
            _must_not_exist(attachment)
    except OSError as error:
        cleanup_failed = []
        for path, created in reversed(owned):
            try:
                if os.path.samestat(created, path.lstat()):
                    path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                cleanup_failed.append(path.name)
        if cleanup_failed:
            raise OSError("保存未完成，无法清理本次文件：" + "、".join(cleanup_failed)) from error
        raise
