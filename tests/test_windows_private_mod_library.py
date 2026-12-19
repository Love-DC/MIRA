import os
from pathlib import Path
import subprocess
import tempfile
from time import monotonic
import unittest
from base64 import b64encode
from unittest.mock import patch

from desktop.app import make_window
from desktop.windows_private_mod_library import _READ_OR_CREATE, _system_powershell


@unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_TEST_TK") == "1", "native Windows preview proof")
class WindowsPrivateModPreviewTest(unittest.TestCase):
    def test_opt_in_is_explicit_and_does_not_expose_a_nonprivate_folder(self):
        with tempfile.TemporaryDirectory(prefix="mira-mod-acl-fixture-") as scratch:
            root_path = Path(scratch).resolve()
            parent = root_path / "MIRA-Local-MOD-Preview"
            real = "$localData = [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)"
            self.assertIn(real, _READ_OR_CREATE)
            isolated = _READ_OR_CREATE.replace(real, "$localData = $env:MIRA_MOD_VAULT_TEST_ROOT")

            def run_script(text):
                args = [str(_system_powershell()), "-NoProfile", "-NonInteractive",
                        "-EncodedCommand", b64encode(text.encode("utf-16-le")).decode("ascii")]
                return subprocess.run(args, capture_output=True, check=True, timeout=16, env={
                    **os.environ, "MIRA_MOD_VAULT_TEST_ROOT": str(root_path),
                })

            # Reuse exact production policy against a disposable root instead of the account's real vault.
            from desktop import windows_private_mod_library as vault
            root, *_ = make_window([], prepare_private_mod_parent=vault.open_private_parent)
            self.addCleanup(root.destroy)
            root.update()
            button = next(widget for widget in root.winfo_children()[0].winfo_children()
                          if widget.winfo_name() == "open_installed_mod_library")
            self.assertTrue(button.winfo_viewable())
            self.assertFalse(parent.exists())
            with (patch("tkinter.messagebox.askokcancel", return_value=False),
                  patch("desktop.mod_import_ui.show_library") as show):
                button.invoke()
                show.assert_not_called()
                self.assertFalse(parent.exists())

            # Inject only the Known Folder location of the subprocess; keep its ACL logic native.
            with (patch.object(vault, "_READ_OR_CREATE", isolated),
                  patch.dict(os.environ, {"MIRA_MOD_VAULT_TEST_ROOT": str(root_path)}),
                  patch("tkinter.messagebox.askokcancel", return_value=True),
                  patch("tkinter.messagebox.showerror") as rejected,
                  patch("desktop.mod_import_ui.show_library") as show):
                # Observe the same real subprocess once. Never print its args, output,
                # exception text or fixture path; the production error stays generic.
                real_run = subprocess.run
                result = "not-started"
                elapsed = 0.0

                def observe_run(*args, **kwargs):
                    nonlocal result, elapsed
                    started = monotonic()
                    try:
                        response = real_run(*args, **kwargs)
                    except subprocess.TimeoutExpired:
                        result = "timeout"
                        raise
                    except PermissionError:
                        result = "permission"
                        raise
                    except OSError as error:
                        result = "permission" if getattr(error, "winerror", None) in (5, 1314) else "other"
                        raise
                    except subprocess.SubprocessError:
                        result = "other"
                        raise
                    else:
                        result = "completed"
                        return response
                    finally:
                        elapsed = monotonic() - started

                with patch.object(vault.subprocess, "run", side_effect=observe_run):
                    button.invoke()
                self.assertTrue(parent.is_dir(), f"Private MOD setup: {result} ({elapsed:.3f}s)")
                self.assertEqual(list(parent.iterdir()), [])
                show.assert_called_once_with(root, parent)
                rejected.assert_not_called()
                with patch("desktop.mod_import_ui.show_library") as repeat:
                    button.invoke()
                    repeat.assert_called_once_with(root, parent)
                run_script(r"""
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:MIRA_MOD_VAULT_TEST_ROOT 'MIRA-Local-MOD-Preview'
$acl = [IO.Directory]::GetAccessControl($dir)
$other = [System.Security.Principal.SecurityIdentifier]::new('S-1-5-11')
$rule = [System.Security.AccessControl.FileSystemAccessRule]::new($other, 'Read', 'Allow')
$acl.AddAccessRule($rule)
[IO.Directory]::SetAccessControl($dir, $acl)
""")
                show.reset_mock()
                button.invoke()
                rejected.assert_called_once()
                show.assert_not_called()
                self.assertTrue(parent.is_dir())


if __name__ == "__main__":
    unittest.main()
