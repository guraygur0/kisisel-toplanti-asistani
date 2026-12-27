"""Ayarlar: ~/.tutanak/ayar.toml (ya da TUTANAK_AYAR) + ortam değişkenleri.

Öncelik: ortam değişkeni > ayar.toml > varsayılan.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, fields

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    tomllib = None

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV = os.path.join(os.path.expanduser("~"), ".tutanak")
# Depodan çalışıyorsa veriler depo klasöründe; `pip install` ile kuruluysa site-packages'a kayıt yazılmaz.
VERI = KOK if os.path.exists(os.path.join(KOK, "pyproject.toml")) else EV


@dataclass
class Ayar:
    kayitlar: str = os.path.join(VERI, "kayitlar")
    modeller: str = os.path.join(VERI, "modeller")
    # faster-whisper model adı ("large-v3-turbo", "small"), HF repo kimliği ya da klasör yolu
    whisper_model: str = "large-v3-turbo"
    yedek_model: str = "small"
    dil: str = "tr"  # "" = otomatik algıla
    ben_adi: str = "Ben"  # mikrofon kanalının etiketi
    sozluk: list = field(default_factory=list)  # özel adlar, terimler: Whisper'a ipucu
    ekran_araligi: float = 4.0
    ekran: str = "tum"  # "tum" (bütün monitörler) | "birincil"
    parca_dakika: float = 10.0  # ses bu kadar dakikada bir yeni dosyaya geçer (çökme güvenliği)
    en_fazla_dakika: float = 240.0  # unutulan kayıt bu süre sonunda kendini durdurur
    ses_esigi: float = 0.62  # konuşmacı tanıma için kosinüs benzerlik eşiği
    kume_birlestir: float = 0.75  # aynı kişiye bölünmüş kümeleri birleştirme eşiği (1 = kapalı)
    obsidian_klasor: str = ""  # doluysa not buraya da kopyalanır
    not_motoru: str = "claude-cli"  # "claude-cli" | "api" | "yok"
    nota_kareler: bool = True  # False: ekran kareleri nota (Claude'a) gönderilmez, yalnız döküm
    claude_model: str = "claude-opus-5-6"
    claude_yolu: str = ""  # boşsa otomatik bulunur
    toplanti_uygulamalari: list = field(default_factory=lambda: [
        "zoom.exe", "ms-teams.exe", "msteams", "teams.exe", "discord.exe", "slack.exe",
        "webex", "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe",
    ])

    @property
    def ev(self) -> str:
        return EV

    @property
    def profil_dosyasi(self) -> str:
        return os.path.join(EV, "sesler.json")

    @property
    def duzeltme_dosyasi(self) -> str:
        return os.path.join(EV, "duzeltmeler.json")


_ORTAM = {
    "kayitlar": "TUTANAK_KAYITLAR",
    "modeller": "TUTANAK_MODELLER",
    "whisper_model": "TUTANAK_WHISPER",
    "dil": "TUTANAK_DIL",
    "obsidian_klasor": "TUTANAK_OBSIDIAN",
    "not_motoru": "TUTANAK_NOT_MOTORU",
    "claude_model": "TUTANAK_CLAUDE_MODEL",
}


def ayar_yolu() -> str:
    return os.environ.get("TUTANAK_AYAR", os.path.join(EV, "ayar.toml"))


def yukle(yol: str | None = None) -> Ayar:
    a = Ayar()
    yol = yol or ayar_yolu()
    if tomllib and os.path.exists(yol):
        with open(yol, "rb") as f:
            veri = tomllib.load(f)
        bilinen = {f.name for f in fields(Ayar)}
        for k, v in veri.items():
            if k in bilinen:
                setattr(a, k, v)
            else:
                print(f"uyarı: ayar.toml'da bilinmeyen anahtar: {k}", file=sys.stderr)
    for k, env in _ORTAM.items():
        if os.environ.get(env) is not None:
            setattr(a, k, os.environ[env])
    yol_duzelt = lambda y: os.path.normpath(os.path.expandvars(os.path.expanduser(y)))
    a.kayitlar = yol_duzelt(a.kayitlar)
    a.modeller = yol_duzelt(a.modeller)
    if a.obsidian_klasor:
        a.obsidian_klasor = yol_duzelt(a.obsidian_klasor)
    return a


ORNEK = """# Tutanak ayarları — bütün anahtarlar isteğe bağlı.
# kayitlar = "D:/Toplantilar"
# modeller = "D:/Modeller/tutanak"
# whisper_model = "large-v3-turbo"     # ya da "small", HF repo kimliği, klasör yolu
# dil = "tr"                           # "" = otomatik
# ben_adi = "Ben"                      # mikrofon kanalında senin adın
# sozluk = ["Kubernetes", "Ayşe", "HSD"]  # özel adlar/terimler, döküm doğruluğunu artırır
# ekran = "tum"                        # "tum" | "birincil"
# ekran_araligi = 4.0
# obsidian_klasor = "C:/Kasa/Toplantılar"
# not_motoru = "claude-cli"            # "claude-cli" | "api" | "yok"
# nota_kareler = true                  # false: ekran kareleri Claude'a gönderilmez
# claude_model = "claude-opus-5-6"
# claude_yolu = ""                     # Claude Code CLI yolu; boşsa PATH ve bilinen yerler denenir
"""


def oku_json(yol: str):
    import json
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


def oku_jsonl(yol: str) -> list[dict]:
    """Satır satır JSON; bilgisayar kapanırken yarım kalan satır atlanır, kaydın kalanı kurtulur."""
    import json
    sonuc = []
    if os.path.exists(yol):
        with open(yol, encoding="utf-8", errors="replace") as f:
            for satir in f:
                try:
                    o = json.loads(satir)
                except ValueError:
                    continue
                if isinstance(o, dict):
                    sonuc.append(o)
    return sonuc


def yaz_json(yol: str, veri, **kw) -> None:
    """Atomik yazım: yarım dosya kalmaz."""
    import json
    gecici = yol + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(veri, f, **kw)
    tasi(gecici, yol)


def tasi(gecici: str, yol: str) -> None:
    """os.replace; Windows'ta hedefi o an başkası okuyorsa (panel, `tutanak durum`) kısa süre yeniden dener."""
    import time
    for kalan in range(20, -1, -1):
        try:
            os.replace(gecici, yol)
            return
        except PermissionError:
            if not kalan:
                raise
            time.sleep(0.02)


def log(m: str) -> None:
    """Konsol kodlaması Türkçeyi taşımasa da (cp1252, cp437) çökmeden yazar."""
    import sys
    try:
        print(m, flush=True)
    except UnicodeEncodeError:
        kod = getattr(sys.stdout, "encoding", None) or "ascii"
        print(m.encode(kod, "replace").decode(kod), flush=True)
