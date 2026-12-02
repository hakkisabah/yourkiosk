# agents kurulum runbook'u

## 1. Sihirbaz (önerilen)

Repo kökünde:

```bash
python3 agents/install/wizard.py
```

Sorular: instance adı, GitHub repo, ajan sayısı (1..N), her ajan için ad/makine/token adı.
Sihirbaz `agents/config/<instance>.toml` ve her makine için
`agents/install/agents-kur-<makine>.sh` üretir.

Üretilmiş betikleri elle düzenlemeyin; kaynak `agents/install/uret.sh`.

## 2. Token

Her ajan/makine için ayrı fine-grained token:

- Contents: Read and write
- Metadata: Read-only
- Pull requests: Read and write (developer/decision)
- Commit statuses: Read and write (reviewer/decision)
- Issues: Read-only

Dosya `0600`, dizin `0700`. Token yolu `${XDG_CONFIG_HOME:-~/.config}/<instance>/<token>`.

## 3. Her makinede

1. Repoyu klonla (`main`).
2. Token dosyasını yukarıdaki yola koy.
3. `bash agents/install/agents-kur-<makine>.sh`
   Betik: overlay'i kopyalar, config'i yazar, `doctor` çalıştırır,
   `install --enable` ile birimi kurar ve etkinleştirir.
4. Doğrula:

```bash
systemctl --user list-units 'agents@*' --no-pager
systemctl --user is-enabled "agents@<instance>-<rol>.service"
```

## 4. doctor: engel ve uyarı ayrımı

`doctor` iki seviye ayırır:

| Seviye | Örnek | Kurulumu engeller mi |
|---|---|---|
| ✗ engel | config hatası, Python < 3.11, git/node/bwrap yok, DSH checkout yok | Evet |
| ⚠ uyarı | token yok/izni yanlış, `DEEPSEEK_API_KEY` yok, `dsh_patch` yok, `test_command` yok, eksik kapı rolleri, systemctl yok | Hayır |

Çıkış kodu yalnız engelleyici eksikleri sayar. CI'da uyarıların da hata olması için
`doctor --strict` kullanın.

Bu ayrımın nedeni: kimlik bilgisi eksikken de birim dosyası kurulabilmeli. Önceden
tek bir ✗ (ör. `DEEPSEEK_API_KEY`) `set -e` ile betiği durduruyor, birim hiç
yazılmıyor ve `systemctl enable` "Unit does not exist" veriyordu.

## 5. install / uninstall

```bash
agents install                  # bu makinenin rollerini kur (çok makineli config'te süzer)
agents install --machine aceri5 # açık makine seçimi
agents install --hepsi          # süzgeci kaldır (tek host'ta tüm roller)
agents install --enable         # yazdıktan sonra systemctl --user enable --now
agents install --kuru           # yalnız birim metnini yazdır
agents uninstall                # durdur + devre dışı bırak + birimi ve wants bağını sil
```

Config'te birden çok makine varsa ve yerel hostname hiçbiriyle eşleşmiyorsa
`install` hata verir; bu, tek host'ta üç rolün birden ayağa kalkmasını engeller.

`uninstall` önce `systemctl --user disable --now` çalıştırır, `default.target.wants`
bağını siler, sonra `daemon-reload` yapar. Birim dosyasını silmek tek başına süreci
durdurmaz.

## 6. Görev

- GitHub issues: `agents/gorev` etiketi.
- veya yerel: `${XDG_STATE_HOME:-~/.local/state}/agents/<instance>/gorevler/*.md`.

Developer görevi alır, PR açar; reviewer inceler; decision merge eder.
