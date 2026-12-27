"""Ekran karesi değişim algısı: küçük gri önizleme farkı + dHash ile tekrar ayıklama.

Aynı slayda geri dönülünce (ya da sekme arasında gidip gelince) kare yeniden kaydedilmez.
"""
from __future__ import annotations

import numpy as np


def onizleme(gri: np.ndarray, en: int = 160, boy: int = 90) -> np.ndarray:
    """Herhangi boyuttaki gri diziyi blok ortalamasıyla en×boy'a indirir (PIL'siz)."""
    h, w = gri.shape
    ys = (np.arange(boy + 1) * h // boy)
    xs = (np.arange(en + 1) * w // en)
    cikti = np.empty((boy, en), dtype=np.float32)
    for i in range(boy):
        satir = gri[ys[i]:max(ys[i + 1], ys[i] + 1)]
        for j in range(en):
            cikti[i, j] = satir[:, xs[j]:max(xs[j + 1], xs[j] + 1)].mean()
    return cikti


def dhash(onz: np.ndarray, boyut: int = 16) -> int:
    """Fark karması: komşu pikselden parlak mı? boyut×boyut bit."""
    h, w = onz.shape
    ys = np.linspace(0, h - 1, boyut).astype(int)
    xs = np.linspace(0, w - 1, boyut + 1).astype(int)
    kucuk = onz[np.ix_(ys, xs)]
    bitler = (kucuk[:, 1:] > kucuk[:, :-1]).flatten()
    deger = 0
    for b in bitler:
        deger = (deger << 1) | int(b)
    return deger


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def blok_farki(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """160×90 iki önizlemenin 9×10 blokluk ortalama farkı (0–255). Yazısı değişen blokta >5, duran blokta <1."""
    return np.abs(a - b).reshape(9, 10, 10, 16).mean((1, 3))


class DegisimAlgilayici:
    """Ekran 'anlamlı' değişti mi? İki ölçüt:

    1. Ekranın geneli değişti ve benzeri yakında kaydedilmedi → hemen kaydet.
    2. Genel görünüş aynı ama yazılar başka (aynı şablondaki sıradaki slayt: ortalama fark ~1,3, karma farkı 0–5)
       → ekran durulduysa ve duran blokların en az 4'ü kaydedilenlerin hepsinden farklıysa kaydet. Köşedeki küçük
       kamera görüntüsü (en çok 12 blok) durulmaya engel sayılmaz.

    Yalnız hep oynayan yerler (kameralar, video) değişiyorsa dakikada en çok bir kare: yüzlerin kıpırtısı diski
    doldurmasın. Yanında kamera açıkken slayt değişirse o yine hemen alınır.
    """

    def __init__(self, fark_esigi: float = 3.0, hash_esigi: int = 10, hafiza: int = 40):
        self.fark_esigi = fark_esigi
        self.hash_esigi = hash_esigi
        self.hafiza = hafiza
        self.onceki: np.ndarray | None = None
        self.karmalar: list[int] = []
        self.son: np.ndarray | None = None
        self.kayitli: list[np.ndarray] = []
        self.hareket = np.zeros((9, 10))  # blok son karelerde ne sıklıkta oynadı (0–1)
        self.kayittan_beri = 0

    def bak(self, onz: np.ndarray) -> tuple[bool, str]:
        """(kaydet_mi, sebep)"""
        oynayan = np.zeros((9, 10), bool) if self.son is None else blok_farki(onz, self.son) > 1
        ilk, self.son = self.son is None, onz
        self.hareket = .8 * self.hareket + .2 * oynayan
        self.kayittan_beri += 1
        genel = self.onceki is None or float(np.abs(onz - self.onceki).mean()) > self.fark_esigi
        duruldu = not ilk and oynayan.sum() <= 12
        if genel and not duruldu and self.onceki is not None and self.kayittan_beri < 15:
            sakin = self.hareket < .5
            if ((blok_farki(onz, self.onceki) > 5) & sakin).sum() < 4:  # değişen yalnız hep oynayan yerler
                return False, "sürekli hareket"
        h = dhash(onz)
        if genel:
            self.onceki = onz
        if not (genel and all(hamming(h, k) > self.hash_esigi for k in self.karmalar)) and not (
                duruldu and all(((blok_farki(onz, k) > 5) & ~oynayan).sum() >= 4 for k in self.kayitli)):
            return False, "daha önce görüldü" if genel else "aynı"
        self.onceki, self.kayittan_beri = onz, 0
        self.karmalar = [*self.karmalar, h][-self.hafiza:]
        self.kayitli = [*self.kayitli, onz][-self.hafiza:]
        return True, "yeni"
