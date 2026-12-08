"""CLI doctor/install testleri."""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK.parents[1]))
from agents.driver import cli, config  # noqa: E402


class CliTesti(unittest.TestCase):
    def _cfg(self, t: Path) -> Path:
        tok = t / "a.token"
        tok.write_text("x" * 20, encoding="utf-8")
        tok.chmod(0o600)
        cfg = t / "i.toml"
        dsh = t / "dsh"
        (dsh / "apps" / "cli" / "lib").mkdir(parents=True)
        (dsh / "apps" / "cli" / "lib" / "bin.js").write_text("//", encoding="utf-8")
        cfg.write_text(f"""
instance = "test"
repo = "s/p"
base_branch = "main"
state_dir = "{t}/state"
workdir = "{t}/work"
skills_root = "{t}/skills"
dsh_checkout = "{dsh}"
[[agents]]
name = "dev"
role = "developer"
machine = "yerel"
token_file = "{tok}"
""", encoding="utf-8")
        return cfg

    def test_doctor_ve_install(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as d:
            t = Path(d)
            cfg = self._cfg(t)
            # Doctor ortama bağlı olmasın: araç yoklaması sahtelenir.
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(t / "cfg")}), \
                    mock.patch.object(cli.shutil, "which", return_value="/usr/bin/sahte"):
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(cli.doctor(str(cfg)), 0, out.getvalue())
                    self.assertEqual(cli.install(str(cfg), kuru=True), 0)
                metin = out.getvalue()
            self.assertIn("Restart=on-failure", metin)
            self.assertIn("StartLimitIntervalSec=0", metin)
            self.assertIn("OnFailure=agents-notify@test.service", metin)
            # Kapı kuralı README'de olduğu gibi doctor'da da görünür olmalı.
            self.assertIn("kapı rolleri eksik: reviewer, decision", metin)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class KurulumSuzgeciTesti(unittest.TestCase):
    """install makine süzgeci ve doctor uyarı semantiği."""

    def _cfg(self, t: Path, makineler: list[str]) -> Path:
        tok = t / "a.token"
        tok.write_text("x" * 20, encoding="utf-8")
        tok.chmod(0o600)
        dsh = t / "dsh"
        (dsh / "apps" / "cli" / "lib").mkdir(parents=True)
        (dsh / "apps" / "cli" / "lib" / "bin.js").write_text("//", encoding="utf-8")
        satirlar = [
            'instance = "test"',
            'repo = "s/p"',
            'base_branch = "main"',
            f'state_dir = "{t}/state"',
            f'workdir = "{t}/work"',
            f'skills_root = "{t}/skills"',
            f'dsh_checkout = "{dsh}"',
        ]
        roller = ["developer", "reviewer", "decision"]
        for i, makine in enumerate(makineler):
            satirlar += ["[[agents]]", f'name = "a{i}"', f'role = "{roller[i]}"',
                         f'machine = "{makine}"', f'token_file = "{tok}"']
        cfg = t / "i.toml"
        cfg.write_text(chr(10).join(satirlar) + chr(10), encoding="utf-8")
        return cfg

    def test_cok_makine_suzgeci(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as d, \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(Path(d) / "cfg")}), \
                mock.patch.object(cli.shutil, "which", return_value="/usr/bin/sahte"), \
                mock.patch.object(cli.socket, "gethostname", return_value="yerel"):
            t = Path(d)
            cfg = self._cfg(t, ["yerel", "uzak", "obur"])
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.install(str(cfg), kuru=True), 0)
            metin = out.getvalue()
            self.assertIn("Description=agents test developer", metin)
            self.assertNotIn("Description=agents test reviewer", metin)
            self.assertIn("atlandı (makine uzak): reviewer", metin)

    def test_bilinmeyen_makine_hata(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as d, \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(Path(d) / "cfg")}), \
                mock.patch.object(cli.shutil, "which", return_value="/usr/bin/sahte"), \
                mock.patch.object(cli.socket, "gethostname", return_value="baska"):
            cfg = self._cfg(Path(d), ["yerel", "uzak"])
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.install(str(cfg), kuru=True), 2)
            self.assertIn("--hepsi", out.getvalue())

    def test_uyari_kurulumu_engellemez(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as d, \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(Path(d) / "cfg")}), \
                mock.patch.object(cli.shutil, "which", return_value="/usr/bin/sahte"):
            t = Path(d)
            cfg = self._cfg(t, ["yerel"])
            icerik = cfg.read_text(encoding="utf-8").replace(
                "[[agents]]", f'dsh_patch = "{t}/yok.yml"' + chr(10) + "[[agents]]", 1)
            cfg.write_text(icerik, encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.doctor(str(cfg)), 0, out.getvalue())
            self.assertIn("dsh_patch yok", out.getvalue())
            self.assertIn("HAZIR", out.getvalue())
            out2 = io.StringIO()
            with redirect_stdout(out2):
                self.assertEqual(cli.doctor(str(cfg), katı=True), 1)
