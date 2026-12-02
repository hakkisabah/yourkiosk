"""agents CLI — doctor, status, install, run."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from . import config, roles, systemd, worker
from .github import Github, GithubHatasi
from .roles import KARAR_BEKLE, beklenen_rol
from .state import Durum


def _ajan(cfg: dict, rol: str) -> dict:
    for a in cfg["agents"]:
        if a["role"] == rol:
            return a
    raise SystemExit(f"rol yok: {rol}")


def doctor(cfg_yolu: str | None, katı: bool = False) -> int:
    """Ortamı denetler. Dönen kod yalnızca *engelleyici* eksikleri sayar.

    Kimlik bilgisi, isteğe bağlı yama ve test komutu gibi kalemler uyarıdır:
    bunlar kurulumu engellemez, çünkü birim dosyası yine de yazılabilir.
    ``katı=True`` (CI) uyarıları da hata sayar.
    """
    sorun = 0
    uyari = 0
    try:
        cfg = config.yukle(Path(cfg_yolu) if cfg_yolu else None)
    except config.ConfigHatasi as h:
        print(f"✗ config: {h}")
        return 2
    print(f"✓ config: {cfg['instance']} · {cfg['repo']}")
    print("= roller: " + ", ".join(f"{a['name']}({a['role']}@{a.get('machine')})"
                                   for a in cfg["agents"]))
    eksik = config.kapi_eksikleri(cfg)
    if eksik:
        print(f"⚠ kapı rolleri eksik: {', '.join(eksik)} — bu makinede yalnız kendi "
              "rolü çalışır; eksik rol başka makinede koşmalı, yoksa PR'lar karar bekler")
        uyari += 1

    if cfg.get("test_command"):
        print(f"✓ test_command: {cfg['test_command']}")
    else:
        print("⚠ test_command yok — PR doğrulaması `python3 -m compileall -q .` ile yapılır; "
              "instance'a uygun komutu yaz (gövde kapısı kanıt ister)")
        uyari += 1

    if sys.version_info < (3, 11):
        print(f"✗ Python 3.11+ gerekli (mevcut {sys.version.split()[0]})")
        sorun += 1
    else:
        print(f"✓ python: {sys.version.split()[0]}")

    for arac in ("git", "node", "bwrap"):
        if shutil.which(arac) is None:
            print(f"✗ araç yok: {arac}")
            sorun += 1
        else:
            print(f"✓ {arac}: {shutil.which(arac)}")
    if shutil.which("systemctl") is None:
        print("⚠ systemctl yok — birimler yazılır ama etkinleştirilemez (konteyner olabilir)")
        uyari += 1
    else:
        print(f"✓ systemctl: {shutil.which('systemctl')}")

    node = shutil.which("node")
    if node:
        try:
            surum = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
            major = int(surum.lstrip("v").split(".")[0])
            if major < 20:
                print(f"✗ node sürümü çok eski: {surum} (>=20)")
                sorun += 1
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    dsh = Path(cfg.get("dsh_checkout") or os.environ.get("DSH_CHECKOUT")
               or str(Path.home() / "deepseek-harness"))
    if (dsh / "apps" / "cli" / "lib" / "bin.js").is_file():
        print(f"✓ DSH: {dsh}")
    else:
        print(f"✗ DSH checkout yok: {dsh} (git clone + pnpm install gerekir)")
        sorun += 1

    if cfg.get("dsh_home"):
        dh = Path(cfg["dsh_home"])
        if not dh.is_dir():
            print(f"✗ dsh_home yok: {dh}")
            sorun += 1
        else:
            env = dh / ".env"
            anahtar = False
            if env.is_file():
                try:
                    anahtar = any(s.startswith("DEEPSEEK_API_KEY=") and s.split("=", 1)[1].strip()
                                  for s in env.read_text(encoding="utf-8").splitlines())
                except OSError:
                    anahtar = False
            if not anahtar:
                # DSH anahtarı .env yerine kimlik deposunda tutabilir (credentials.yaml).
                cred = dh / ".credentials.yaml"
                if cred.is_file():
                    try:
                        anahtar = "DEEPSEEK_API_KEY" in cred.read_text(encoding="utf-8")
                    except OSError:
                        anahtar = False
                if anahtar:
                    print(f"✓ DEEPSEEK_API_KEY: {cred}")
            if not anahtar:
                print(f"⚠ {env} ve credentials.yaml içinde DEEPSEEK_API_KEY yok — "
                      "ajan çalışırken model çağrısı başarısız olur; kurulum yine de yapılabilir")
                uyari += 1
            else:
                print(f"✓ DEEPSEEK_API_KEY: {env}")
    if cfg.get("dsh_patch"):
        if Path(cfg["dsh_patch"]).is_file():
            print(f"✓ dsh_patch: {cfg['dsh_patch']}")
        else:
            print(f"⚠ dsh_patch yok: {cfg['dsh_patch']} — ajan yamasız çalışır; "
                  "köprü/MCP ayarları uygulanmaz")
            uyari += 1
    for a in cfg["agents"]:
        t = Path(a["token_file"])
        if not t.is_file():
            print(f"⚠ token yok: {t} — ajan GitHub'a erişemez; kurulum yine de yapılabilir")
            uyari += 1
        elif (t.stat().st_mode & 0o777) != 0o600:
            print(f"⚠ token izni {(t.stat().st_mode & 0o777):o} (0600 olmalı): {t}")
            uyari += 1
        else:
            print(f"✓ token: {t}")
    Path(cfg["state_dir"]).mkdir(parents=True, exist_ok=True)
    print(f"✓ durum: {cfg['state_dir']}")
    if sorun:
        print(f"= sonuç: {sorun} engelleyici eksik" + (f", {uyari} uyarı" if uyari else ""))
    elif uyari:
        print(f"= sonuç: HAZIR ({uyari} uyarı) — kurulum yapılabilir")
    else:
        print("= sonuç: HAZIR")
    if sorun:
        return 1
    return 1 if (katı and uyari) else 0


def status(cfg_yolu: str | None) -> int:
    cfg = config.yukle(Path(cfg_yolu) if cfg_yolu else None)
    for a in cfg["agents"]:
        with Durum(Path(cfg["state_dir"]), a["name"]) as d:
            print(f"{a['name']:15s} {a['role']:10s} {json.dumps(d.oku(), ensure_ascii=False)}")
    return 0


def uninstall(cfg_yolu: str | None, rol: str | None = None) -> int:
    cfg = config.yukle(Path(cfg_yolu) if cfg_yolu else None)
    sysd = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "systemd" / "user"
    secili = [a for a in cfg["agents"] if rol is None or a["role"] == rol]
    if rol is not None and not secili:
        print(f"✗ rol yok: {rol}")
        return 2
    for a in secili:
        ad = systemd.birim_adi(cfg["instance"], a["role"])
        # Önce durdur: yoksa birim dosyası silinip süreç çalışmaya devam eder.
        if shutil.which("systemctl"):
            subprocess.run(["systemctl", "--user", "disable", "--now", ad],
                           capture_output=True, text=True)
        for iptal in (systemd.wants_yolu(ad, sysd),):
            try:
                iptal.unlink()
            except FileNotFoundError:
                pass
        try:
            (sysd / ad).unlink()
            print(f"silindi: {sysd / ad}")
        except FileNotFoundError:
            print(f"zaten yok: {sysd / ad}")
    try:
        (sysd / "agents-notify@.service").unlink()
    except FileNotFoundError:
        pass
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, text=True)
        print("systemctl --user daemon-reload çalıştırıldı")
    else:
        print("systemctl yok — daemon-reload atlandı")
    return 0


def install(cfg_yolu: str | None, kuru: bool, rol: str | None = None,
            makine: str | None = None, hepsi: bool = False,
            etkinlestir: bool = False) -> int:
    """Birim dosyalarını yazar.

    Config'te birden çok makine varsa yalnız bu makinenin rolleri kurulur;
    aksi halde tek host'ta üç rol birden ayağa kalkar. ``hepsi=True`` süzgeci
    kaldırır, ``makine`` açık seçim yapar.
    """
    cfg = config.yukle(Path(cfg_yolu) if cfg_yolu else None)
    sysd = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "systemd" / "user"
    secili = [a for a in cfg["agents"] if rol is None or a["role"] == rol]
    if rol is not None and not secili:
        print(f"✗ rol yok: {rol}")
        return 2
    makineler = {str(a.get("machine")) for a in secili}
    yerel = socket.gethostname()
    if not hepsi and makine is None and len(makineler) > 1:
        if yerel in makineler:
            makine = yerel
        else:
            print(f"✗ config'te {len(makineler)} makine var ({', '.join(sorted(makineler))}); "
                  f"bu makine ({yerel}) hiçbiriyle eşleşmiyor. --machine AD veya --hepsi ver.")
            return 2
    if makine and not hepsi:
        atlanan = [a for a in secili if str(a.get("machine")) != makine]
        secili = [a for a in secili if str(a.get("machine")) == makine]
        for a in atlanan:
            print(f"atlandı (makine {a.get('machine')}): {a['role']}")
        if not secili:
            print(f"✗ bu makine için rol yok: {makine}")
            return 2
    Path(cfg["state_dir"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["workdir"]).mkdir(parents=True, exist_ok=True)
    for a in secili:
        ad = systemd.birim_adi(cfg["instance"], a["role"])
        kok = Path(__file__).resolve().parents[2]
        metin = systemd.servis_metni(
            cfg["instance"], a["role"],
            f"{sys.executable} -m agents.driver.cli run --role {a['role']}",
            Path(cfg["state_dir"]),
            {"AGENTS_CONFIG": str(Path(cfg_yolu).resolve()) if cfg_yolu else str(config.yapilandirma_yolu()),
             "PYTHONPATH": str(kok)},
            int(cfg.get("systemd", {}).get("restart_sec", 30)),
        )
        if kuru:
            print(f"--- {ad} ---")
            print(metin)
        else:
            sysd.mkdir(parents=True, exist_ok=True)
            hedef = sysd / ad
            hedef.write_text(metin, encoding="utf-8")
            hedef.chmod(0o644)
            if not hedef.is_file():          # sessiz başarısızlık olmasın
                print(f"✗ birim yazılamadı: {hedef}")
                return 1
            print(f"yazıldı: {hedef}")
    if not kuru:
        notify = sysd / "agents-notify@.service"
        notify.write_text(systemd.notify_metni(), encoding="utf-8")
        print(f"yazıldı: {notify}")
        if etkinlestir:
            if not shutil.which("systemctl"):
                print("⚠ systemctl yok — etkinleştirme atlandı")
                return 0
            subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, text=True)
            for a in secili:
                ad = systemd.birim_adi(cfg["instance"], a["role"])
                s = subprocess.run(["systemctl", "--user", "enable", "--now", ad],
                                   capture_output=True, text=True)
                if s.returncode != 0:
                    print(f"✗ etkinleştirilemedi: {ad}\n  {(s.stderr or '').strip()}")
                    return 1
                print(f"etkin: {ad}")
            subprocess.run(["loginctl", "enable-linger", os.environ.get("USER", "")],
                           capture_output=True, text=True)
    return 0


def run(cfg_yolu: str | None, rol: str, kuru: bool, gorev: str | None = None) -> int:
    cfg = config.yukle(Path(cfg_yolu) if cfg_yolu else None)
    a = _ajan(cfg, rol)
    kimlik_yolu = str(cfg.get("makine_kimligi") or os.environ.get("MAKINE_KIMLIK_DOSYASI") or "")
    kimlik = Path(kimlik_yolu).expanduser() if kimlik_yolu else None
    if kimlik is not None and kimlik.is_file():
        yazan = kimlik.read_text(encoding="utf-8").strip()
        if yazan and yazan != str(a.get("machine")):
            raise IsciHatasi(
                f"makine kimliği uyuşmuyor: dosya={yazan!r} config={a.get('machine')!r}")
    with Durum(Path(cfg["state_dir"]), a["name"]) as d:
        veri = d.oku()
        durum = veri.get("durum") or beklenen_rol(rol)
        if kuru:
            print(json.dumps({"ajan": a["name"], "rol": rol, "durum": durum,
                              "gorev": gorev}, ensure_ascii=False))
            return 0
        if rol == "developer":
            onceki = d.oku()
            if onceki.get("pr") and not onceki.get("merged"):
                g0 = Github(cfg["repo"], a["token_file"])
                p0 = g0.pr(int(onceki["pr"]))
                if p0.get("merged"):
                    if onceki.get("dosya"):
                        try:
                            Path(onceki["dosya"]).unlink()
                        except OSError:
                            pass
                    d.yaz({"durum": "GELISTIR", "rol": rol})
                else:
                    print(f"{a['name']}: PR #{onceki['pr']} karar bekliyor")
                    return 0
            gorev_no = None
            is_ = {}
            if not gorev:
                is_ = worker.gorev_al(cfg, a)
                if not is_:
                    print(f"{a['name']}: iş yok")
                    return 0
                gorev_no = is_["no"]
                if gorev_no:
                    gorev = f"#{gorev_no} {is_['baslik']}"
                else:
                    gorev = is_["baslik"]
                if is_.get("govde"):
                    gorev += chr(10) + is_["govde"]
            sonuc = worker.gorev_baslat(cfg, a, gorev)
            if is_.get("dosya") and sonuc.get("merged"):
                try:
                    Path(is_["dosya"]).unlink()
                except OSError:
                    pass
            d.yaz({"durum": "BIRLESTI" if sonuc.get("merged") else KARAR_BEKLE,
                   "rol": rol, "pr": sonuc["pr"], "sha": sonuc["sha"], "dal": sonuc["dal"],
                   "dosya": is_.get("dosya")})
            ek = " · birleştirildi" if sonuc.get("merged") else ""
            if gorev_no:
                g2 = Github(cfg["repo"], a["token_file"])
                g2.yorum_yaz(gorev_no, f"PR #{sonuc['pr']} açıldı: {sonuc['sha'][:10]}{ek}")
                if sonuc.get("merged"):
                    g2.issue_kapat(gorev_no)
            print(f"{a['name']}: PR #{sonuc['pr']} açıldı ({sonuc['sha'][:10]}){ek}")
            return 1
        if rol in {"reviewer", "decision"}:
            g = Github(cfg["repo"], a["token_file"])
            prlar = g.acik_prlar()
            durumlar = {int(p["number"]): g.durumlar(str(p["head"]["sha"])) for p in prlar}
            hedef = (roles.inceleme_plani(prlar, durumlar) if rol == "reviewer"
                     else roles.karar_plani(prlar, durumlar))
            if not hedef:
                print(f"{a['name']}: iş yok")
                return 0
            pr = hedef[0]
            sonuc = (worker.incele(cfg, a, pr) if rol == "reviewer"
                     else worker.karar_ver(cfg, a, pr))
            d.yaz({"durum": durum, "rol": rol, "sonuc": sonuc})
            print(f"{a['name']}: #{pr['number']} {sonuc}")
            return 1
        d.yaz({"durum": durum, "rol": rol})
        print(f"{a['name']}: {durum}")
    return 0


def govde_denetle(config_yolu: str | None, pr_no: int) -> int:
    """Bir PR'ın gövdesini kapıdan geçirir — makineyle doğrulanan kontrol noktası."""
    from . import config as cfg_mod, github, govde

    cfg = cfg_mod.yukle(config_yolu)
    ajan = (cfg.get("agents") or [{}])[0]
    g = github.Github(cfg["repo"], ajan.get("token_file") or cfg.get("token_file"))
    pr = g.pr(pr_no)
    eksik = govde.eksikler(str(pr.get("body") or ""))
    if eksik:
        print(f"✗ #{pr_no} gövde kapıdan geçmedi:")
        for e in eksik:
            print("  - " + e)
        return 1
    print(f"✓ #{pr_no} gövde kapıdan geçti")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="agents")
    p.add_argument("--config")
    alt = p.add_subparsers(dest="komut", required=True)
    for ad in ("doctor", "status", "install", "uninstall"):
        sp = alt.add_parser(ad)
        sp.add_argument("--kuru", action="store_true")
    alt.choices["doctor"].add_argument("--strict", action="store_true",
                                        help="uyarıları da hata say (CI)")
    alt.choices["install"].add_argument("--role")
    alt.choices["install"].add_argument("--machine", help="yalnız bu makinenin rollerini kur")
    alt.choices["install"].add_argument("--hepsi", action="store_true", help="makine süzgecini kaldır")
    alt.choices["install"].add_argument("--enable", action="store_true",
                                        help="yazdıktan sonra systemctl --user enable --now")
    alt.choices["uninstall"].add_argument("--role")
    gv = alt.add_parser("govde")
    gv.add_argument("--pr", type=int, required=True)
    r = alt.add_parser("run")
    r.add_argument("--role", required=True)
    r.add_argument("--gorev")
    r.add_argument("--tek-tur", action="store_true")
    r.add_argument("--kuru", action="store_true")
    s = p.parse_args(argv)
    if s.komut == "doctor":
        return doctor(s.config, getattr(s, "strict", False))
    if s.komut == "status":
        return status(s.config)
    if s.komut == "install":
        return install(s.config, s.kuru, getattr(s, "role", None),
                       getattr(s, "machine", None), getattr(s, "hepsi", False),
                       getattr(s, "enable", False))
    if s.komut == "uninstall":
        return uninstall(s.config, getattr(s, "role", None))
    if s.komut == "govde":
        return govde_denetle(s.config, s.pr)
    if s.komut == "run":
        gorev = getattr(s, "gorev", None)
        if gorev or getattr(s, "tek_tur", False):
            run(s.config, s.role, s.kuru, gorev)
            return 0
        while True:
            if not run(s.config, s.role, s.kuru, None):
                time.sleep(30)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
