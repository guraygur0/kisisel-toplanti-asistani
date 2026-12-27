"""Bütün toplantılarda tam metin arama (SQLite FTS5, Türkçe büyük/küçük harf duyarsız)."""
from __future__ import annotations

import datetime as dt
import os
import re
import sqlite3
import unicodedata

from .temizle import normal
from .ayar import oku_json


def sade(ad: str) -> str:
    """Ad karşılaştırması: "İrem", "irem" ve "IREM" aynı (SQLite'ın lower'ı yalnız ASCII bilir)."""
    t = unicodedata.normalize("NFKD", normal(ad or "").replace("ı", "i"))
    return "".join(c for c in t if not unicodedata.combining(c))


_EK = """larin lerin lari leri larda lerde lardan lerden lara lere lar ler nin nun in un i u a e yi yu ya ye yla yle
la le da de ta te dan den tan ten daki deki taki teki im um imiz umuz miz muz si su sina sine sini sunu sinin sunun
ni nu na ne nda nde ndan nden dir dur tir tur ki""".split()


def govdeler(kelime: str) -> set[str]:
    """Sözcüğün olası kökleri, karşılaştırma biçiminde: kitabı/kitap, rengi/renk, şehri/şehir, logları/log ortak kök verir."""
    bekleyen, ham = [sade(kelime)], set()
    while bekleyen:
        k = bekleyen.pop()
        if k in ham:
            continue
        ham.add(k)
        for ek in _EK:
            kok = k[:-len(ek)]
            if k.endswith(ek) and (len(kok) >= 3 or len(kok) == 2 and (kok[-1] in "aeiou") == (ek[0] == "y")
                                   and re.search("[aeiou]", kok)):
                bekleyen.append(kok)
    return {re.sub(r"(?<=[^aeiou])[iu](?=[^aeiou]$)", "", k[:-1] + {"b": "p", "d": "t", "g": "k"}.get(k[-1], k[-1]))
            for k in ham if k}


class Dizin:
    def __init__(self, kayitlar: str):
        os.makedirs(kayitlar, exist_ok=True)
        self.db = sqlite3.connect(os.path.join(kayitlar, "dizin.sqlite"))
        self.db.create_function("sade", 1, sade, deterministic=True)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS kayit(klasor TEXT PRIMARY KEY, ad TEXT, baslangic REAL, degisim REAL);
            CREATE VIRTUAL TABLE IF NOT EXISTS soz USING fts5(
                arama, metin UNINDEXED, kim UNINDEXED, t UNINDEXED, klasor UNINDEXED,
                tokenize='unicode61 remove_diacritics 2');
            CREATE VIRTUAL TABLE IF NOT EXISTS sozcuk USING fts5vocab(soz, row);
        """)

    def guncelle(self, klasor: str) -> int:
        yol = os.path.join(klasor, "dokum.json")
        if not os.path.exists(yol):
            return 0
        degisim = os.path.getmtime(yol)
        eski = self.db.execute("SELECT degisim FROM kayit WHERE klasor=?", (klasor,)).fetchone()
        if eski and eski[0] == degisim:
            return 0
        veri = oku_json(yol)
        with self.db:
            self.db.execute("DELETE FROM soz WHERE klasor=?", (klasor,))
            satirlar = []
            for o in veri["olaylar"]:
                if o["tur"] not in ("soz", "isaret"):
                    continue
                kim = o.get("kim", "⭐")
                satirlar.append((normal(o["metin"]) + " " + normal(kim), o["metin"], kim, o["t"], klasor))
            self.db.executemany("INSERT INTO soz VALUES (?,?,?,?,?)", satirlar)
            self.db.execute("INSERT OR REPLACE INTO kayit VALUES (?,?,?,?)",
                            (klasor, veri.get("ad", ""), veri.get("baslangic", 0), degisim))
        return len(satirlar)

    def hepsini_guncelle(self, kayitlar: list[str]) -> int:
        n = sum(self.guncelle(k) for k in kayitlar)
        canli = set(kayitlar)
        for (k,) in self.db.execute("SELECT klasor FROM kayit").fetchall():
            if k not in canli:
                with self.db:
                    self.db.execute("DELETE FROM soz WHERE klasor=?", (k,))
                    self.db.execute("DELETE FROM kayit WHERE klasor=?", (k,))
        return n

    def ilgili(self, kokler: list[str], sinir: int = 80) -> list[dict]:
        """Sözcüklerden herhangi birini (hangi ekle olursa olsun) içeren satırlar, en ilgiliden (bm25) başlayarak."""
        if not kokler:
            return []
        aranan = set().union(*map(govdeler, kokler))
        fts = " OR ".join(f'"{t}"' for (t,) in self.db.execute("SELECT term FROM sozcuk") if govdeler(t) & aranan)
        if not fts:
            return []
        return [{"t": t, "klasor": k} for t, k in self.db.execute(
            "SELECT t, klasor FROM soz WHERE soz MATCH ? ORDER BY bm25(soz) LIMIT ?", (fts, sinir))]

    def ara(self, sorgu: str, kim: str | None = None, sinir: int = 30) -> list[dict]:
        terimler = [t for t in normal(sorgu).split() if t]
        if not terimler:
            return []
        fts = " ".join(f'"{t}"*' for t in terimler)
        sql = ("SELECT s.metin, s.kim, s.t, s.klasor, k.ad, k.baslangic FROM soz s JOIN kayit k ON k.klasor=s.klasor "
               "WHERE soz MATCH ?")
        param: list = [fts]
        if kim:
            sql += " AND instr(sade(s.kim), ?) > 0"
            param.append(sade(kim))
        sql += " ORDER BY k.baslangic DESC, s.t LIMIT ?"
        param.append(sinir)
        return [{"metin": m, "kim": w, "t": t, "klasor": k, "ad": a,
                 "tarih": dt.datetime.fromtimestamp(b + t).strftime("%d.%m.%Y %H:%M")}
                for m, w, t, k, a, b in self.db.execute(sql, param)]
