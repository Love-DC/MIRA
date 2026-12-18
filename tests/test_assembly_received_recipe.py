"""Check local received-recipe diagnostics using the real Composer open entry point."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from experiments.assembly.tools import compose_demo, composer_ui, share_assembly
from experiments.assembly.tools.composer_ui import Composer


class ReceivedAssemblyRecipeTest(unittest.TestCase):
    def test_received_invalid_recipe_explains_repair_without_changing_draft(self):
        invalid = (
            (json.dumps({**compose_demo.new_selection(), "routes": "simple_fog"}).encode(),
             "所选组件不能作为寻路使用", "请作者为这个位置选择匹配的组件"),
            (b'{"schema":', "组合数据格式无效", "请作者从创作器重新导出"),
            (b'{"schema":' + b'[' * 2000, "组合数据格式无效", "请作者从创作器重新导出"),
        )
        raw = Path(self.enterContext(TemporaryDirectory())) / "received.json"
        package = raw.with_name("repair" + share_assembly.SUFFIX)
        draft = object()
        ui = SimpleNamespace(status=Mock(), parent_value=draft, _imports={})
        ui._load = lambda *args, **kwargs: Composer._load(ui, *args, **kwargs)
        ui._open_package = lambda *args, **kwargs: Composer._open_package(ui, *args, **kwargs)

        with patch.object(composer_ui.messagebox, "askokcancel") as confirm:
            for payload, error, hint in invalid:
                raw.write_bytes(payload)
                package.write_bytes(share_assembly._archive({share_assembly.RECIPE: payload}))
                for source, label in ((raw, "组合"), (package, "作品包")):
                    with self.subTest(payload=payload[:25], label=label):
                        before = source.read_bytes()
                        with patch.object(composer_ui.filedialog, "askopenfilename", return_value=str(source)):
                            Composer._open(ui)
                        message = ui.status.set.call_args.args[0]
                        self.assertIn(f"未打开{label}：{error}", message)
                        self.assertIn(hint, message)
                        self.assertIn("当前草稿未改动", message)
                        self.assertIs(ui.parent_value, draft)
                        self.assertEqual(ui._imports, {})
                        self.assertEqual(source.read_bytes(), before)
            confirm.assert_not_called()

