"""Bütün toplantılardan çıkan görevler tek listede.

Doğruluk kaynağı notun kendisidir: Obsidian'da kutuyu işaretlersen burada da bitmiş görünür; ayrı bir
görev veritabanı yoktur, dolayısıyla ikisi ayrışmaz.
"""
from __future__ import annotations

import datetime as dt
import difflib
import os
import re

from .arama import sade
from .ayar import Ayar, oku_json, tasi

_SATIR = re.compile(r"^(\s*[-*] \[)([ xX])(\]\s*)(.+)$")


def not_dosyasi(klasor: str, ayar: Ayar, dizin: dict[str, str] | None = None) -> str | None:
    """Kaydın notu: Obsidian'daki kopya varsa o (kullanıcı orada düzenler), yoksa not.md."""
    dizin = obsidian_dizini(ayar) if dizin is None else dizin
    yol = dizin.get(_anahtar(klasor)) or os.path.join(klasor, "not.md")
    return yol if os.path.exists(yol) else None


def _anahtar(klasor: str) -> str:
    return os.path.basename(os.path.normpath(klasor)).lower()


def obsidian_dizini(ayar: Ayar) -> dict[str, str]:
    """{kayıt klasörü adı: not yolu}; notun adı değiştirilmiş olsa da `kayit:` alanından bulunur."""
    if not ayar.obsidian_klasor or not os.path.isdir(ayar.obsidian_klasor):
        return {}
    sonuc: dict[str, tuple[float, str]] = {}
    for f in os.listdir(ayar.obsidian_klasor):
        if not f.endswith(".md"):
            continue
        yol = os.path.join(ayar.obsidian_klasor, f)
        try:
            with open(yol, encoding="utf-8") as d:
                m = re.search(r'^kayit:\s*"?([^"\n]+?)"?\s*$', d.read(4000), re.M)
            if m:
                a, z = _anahtar(m.group(1).replace("\\\\", "/")), os.path.getmtime(yol)
                if a not in sonuc or z > sonuc[a][0]:
                    sonuc[a] = (z, yol)
        except (OSError, UnicodeDecodeError):
            continue
    return {a: y for a, (_, y) in sonuc.items()}


def coz(metin: str) -> list[dict]:
    """Nottaki görev satırları: {"satir", "kim", "ne", "tarih", "bitti"}."""
    sonuc = []
    for n, satir in enumerate(metin.split("\n")):
        satir = satir.rstrip("\r")
        m = _SATIR.match(satir)
        if not m:
            continue
        govde = m.group(4).strip()
        tarih = re.search(r"📅\s*(\d{4}-\d{2}-\d{2})", govde)
        ne = re.sub(r"\s*[📅✅]\s*\d{4}-\d{2}-\d{2}", "", govde).strip()
        m2 = re.match(r"([^:]{1,60}?):(?![\d/])\s*(.+)", re.sub(r"^\[[\d:]+\]\s*", "", ne))
        kim, kalan = m2.groups() if m2 else ("", ne)
        sonuc.append({"satir": n, "kim": kim.strip(" *"), "ne": kalan.strip(" *"),
                      "tarih": tarih.group(1) if tarih else None, "bitti": m.group(2) != " ", "ham": satir})
    return sonuc


def _bitenler(metin: str) -> list[dict]:
    """"Geçen toplantıdan" bölümünde bittiği söylenen görevler (`- Kim: iş → bitti`)."""
    bolum = re.search(r"^## Geçen toplantıdan\s*\n(.*?)(?=^## |\Z)", metin, re.S | re.M)
    return [{"kim": k.strip(" *"), "ne": n.strip(" *")} for k, n in re.findall(
        r"^[-*]\s+(?:([^:\n→]{1,60}):\s*)?([^→\n]+?)\s*→\s*\**bitti", bolum.group(1), re.M | re.I)] if bolum else []


def _sonrakinde_var(g: dict, hepsi: list[tuple]) -> bool:
    """Bitmeyen görev, aynı adlı sonraki toplantının notuna taşınır; listede iki kez görünmesin. Orada kutusu
    işaretlendiyse ya da bittiği söylendiyse eskisi de bitmiş sayılır."""
    ad, ne = sade(g["toplanti"]), sade(g["ne"])
    return ad not in ("", "toplanti") and any(
        a == ad and b > g["baslangic"] and sade(o["kim"]) == sade(g["kim"])
        and difflib.SequenceMatcher(None, ne, sade(o["ne"]), autojunk=False).ratio() >= 0.75 for a, b, o in hepsi)


def topla(ayar: Ayar, kayitlar: list[str], kim: str | None = None, hepsi: bool = False) -> list[dict]:
    """Görevler; tarihi yakın olan önce, tarihsizler sonda (yeni toplantı önce)."""
    dizin, sonuc = obsidian_dizini(ayar), []
    hepsi_: list[tuple] = []  # (toplantının adı, zamanı, görev)
    for k in kayitlar:
        yol = not_dosyasi(k, ayar, dizin)
        if not yol:
            continue
        bilgi = oku_json(os.path.join(k, "kayit.json"))
        with open(yol, encoding="utf-8") as f:
            metin = f.read()
        gorevler = coz(metin)
        hepsi_ += [(sade(bilgi.get("ad") or ""), bilgi.get("baslangic", 0), g) for g in gorevler + _bitenler(metin)]
        for g in gorevler:
            if (g["bitti"] and not hepsi) or (kim and sade(kim) not in sade(g["kim"])):
                continue
            sonuc.append({**g, "klasor": k, "dosya": yol, "toplanti": bilgi.get("ad") or os.path.basename(k),
                          "baslangic": bilgi.get("baslangic", 0)})
    if not hepsi:
        sonuc = [g for g in sonuc if not _sonrakinde_var(g, hepsi_)]
    return sorted(sonuc, key=lambda g: (g["bitti"], g["tarih"] or "9999", -g["baslangic"], g["satir"]))


def bitir(gorev: dict, bugun: dt.date | None = None) -> None:
    """Görevin notundaki kutuyu işaretler; dosyanın kalanına dokunmaz."""
    with open(gorev["dosya"], encoding="utf-8", newline="") as f:
        satirlar = re.findall(r"[^\n]*\n|[^\n]+", f.read())
    ham = satirlar[gorev["satir"]]
    govde = ham.rstrip("\r\n")
    m = _SATIR.match(govde)
    if not m or govde != gorev["ham"]:
        raise RuntimeError("Not bu arada değişmiş; yeniden dene.")
    satirlar[gorev["satir"]] = (f"{m.group(1)}x{m.group(3)}{m.group(4).rstrip()} "
                                f"✅ {(bugun or dt.date.today()):%Y-%m-%d}" + ham[len(govde):])
    gecici = gorev["dosya"] + ".tmp"
    with open(gecici, "w", encoding="utf-8", newline="") as f:
        f.write("".join(satirlar))
    tasi(gecici, gorev["dosya"])


def onceki_toplanti(klasor: str, ayar: Ayar, kayitlar: list[str]) -> tuple[str, list[dict]] | None:
    """Aynı adlı bir önceki toplantı ve ondan açık kalan görevler (süreklilik için)."""
    bilgi = oku_json(os.path.join(klasor, "kayit.json"))
    ad = sade(bilgi.get("ad") or "")
    if ad in ("", "toplanti"):  # adsız kayıtlar birbirinin devamı sayılmaz
        return None
    adaylar = []
    for k in kayitlar:
        b = oku_json(os.path.join(k, "kayit.json"))
        if _anahtar(k) != _anahtar(klasor) and sade(b.get("ad") or "") == ad \
                and b.get("baslangic", 0) < bilgi["baslangic"]:
            adaylar.append((b["baslangic"], k))
    for bas, k in sorted(adaylar, reverse=True):
        if not_dosyasi(k, ayar):
            return f"{dt.datetime.fromtimestamp(bas):%Y-%m-%d}", topla(ayar, [k])
    return None
