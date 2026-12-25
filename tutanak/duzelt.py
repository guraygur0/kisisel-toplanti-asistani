"""Düzeltme sözlüğü: Whisper'ın hep yanlış duyduğu terimler bir kez öğretilir, her dökümde düzelir.

`~/.tutanak/duzeltmeler.json`: {"hacı katon": "hackathon"}. Yalnız tam kelime(ler) değişir; Türkçe
büyük/küçük harf ayrımı yapılmaz, kesme işaretli ek korunur ("Hacı Katon'a" → "hackathon'a").
"""
from __future__ import annotations

import os
import re

from .ayar import oku_json, yaz_json

_HARF = {"i": "[iİ]", "ı": "[ıI]"}


def oku(yol: str) -> dict[str, str]:
    return oku_json(yol) if os.path.exists(yol) else {}


def _kucuk(t: str) -> str:
    return t.replace("İ", "i").replace("I", "ı").lower()


def _desen(yanlis: str) -> re.Pattern:
    parca = [r"\s+" if h.isspace() else _HARF.get(h) or
             (f"[{re.escape(h)}{re.escape(h.upper())}]" if h.upper() != h and len(h.upper()) == 1 else re.escape(h))
             for h in re.sub(r"\s+", " ", _kucuk(yanlis.strip()))]
    return re.compile(r"(?<!\w)" + "".join(parca) + r"(?!\w)")


def ekle(yol: str, ciftler: dict[str, str]) -> dict[str, str]:
    veri = oku(yol)
    for y, d in ciftler.items():
        veri[re.sub(r"\s+", " ", _kucuk(y.strip()))] = d.strip()
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    yaz_json(yol, veri, ensure_ascii=False, indent=1)
    return veri


def sil(yol: str, yanlis: str) -> bool:
    veri = oku(yol)
    if veri.pop(re.sub(r"\s+", " ", _kucuk(yanlis.strip())), None) is None:
        return False
    yaz_json(yol, veri, ensure_ascii=False, indent=1)
    return True


def metin_duzelt(metin: str, sozluk: dict[str, str]) -> tuple[str, int]:
    """Tek geçiş: bir düzeltmenin sonucu başka bir düzeltmeye girmez; uzun kalıp önce denenir."""
    kaliplar = [(_desen(y), d) for y, d in sorted(sozluk.items(), key=lambda c: -len(c[0])) if y.strip()]
    if not kaliplar:
        return metin, 0
    birlesik = re.compile("|".join(f"(?P<g{i}>{k.pattern})" for i, (k, _) in enumerate(kaliplar)))
    return birlesik.subn(lambda m: kaliplar[int(m.lastgroup[1:])][1], metin)


def uygula(ifadeler: list, sozluk: dict[str, str]) -> int:
    toplam = 0
    for i in ifadeler if sozluk else ():
        i.metin, n = metin_duzelt(i.metin, sozluk)
        toplam += n
    return toplam
