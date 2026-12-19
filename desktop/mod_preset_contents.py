"""Read only the exact local manifests already selected by a verified preset."""
import stat

from mods import profile
from mods.library_profiles import private_library


def describe_planned_mods(library, plan):
    """Return a public data summary, never game validation or activation."""
    library = private_library(library)
    rows = []
    records = [(item, True) for item in plan["ordered"]]
    records.extend((item, False) for item in plan.get("disabled_records", ()))
    for item, enabled in records:
        name, revision, digest = item["id"], item["version"], item["sha256"]
        profile.need(profile.identity(name) and profile.version(revision)
                     and isinstance(digest, str) and profile.DIGEST.fullmatch(digest),
                     "无法核对预设的精确条目")
        file = library / (digest + ".json")
        attrs = file.lstat()
        profile.need(stat.S_ISREG(attrs.st_mode)
                     and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                     "仅支持普通本地清单")
        data, actual = profile.read(file)
        profile.need(actual == digest and data.get("id") == name and data.get("version") == revision,
                     "预设记录已改变，请重新打开预览")
        content = []
        for key, label in (("plants", "植物"), ("recipes", "配方"), ("items", "物品"), ("buildings", "建筑")):
            if isinstance(data.get(key), list):
                content.append(f"{label} {len(data[key])} 项")
        if "assembly_selection" in data:
            content.append("声明了组装选项")
        if "work_time_factor" in data:
            content.append(f"工时倍率 ×{data['work_time_factor']}")
        dependencies = "、".join(f"{key} 版本 {version}" for key, version in sorted(data.get("requires", {}).items()))
        summary = f"{name} · 版本 {revision}\n"
        if not enabled:
            summary = f"已停用（不会加载） · {summary}清单 SHA-256：{digest}\n"
        rows.append(summary + f"声明内容：{'；'.join(content) or '没有可展示的内容分类'}\n"
                    f"声明依赖：{dependencies or '无'}")
    return rows
