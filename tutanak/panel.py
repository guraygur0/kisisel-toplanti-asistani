"""Küçük kontrol penceresi: komut ezberlemeden kaydet, işaretle, bitir. `tutanak panel` ya da masaüstü kısayolu.

Pencere kaydın sahibi değildir: kaydedici ve işleme ayrı süreçlerdir. Pencere kapansa da sürerler;
yeniden açılınca kaldığı yeri diskten okur. Ekran karelerinde görünmez (WDA_EXCLUDEFROMCAPTURE).
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

from . import kontrol
from .ayar import Ayar, oku_json, yukle
from .surec import sistem
from .cikti import kisa_sure

GUNLUK = "islem.log"


# ---------------- durum (pencereden bağımsız, test edilebilir) ----------------

def durum_oku(ayar: Ayar, is_: "Isleme | None" = None, secili: str | None = None) -> dict:
    """Pencerenin göstereceği her şey: {"hal": "kayit" | "isleniyor" | "bos", ...}."""
    a = kontrol.aktif(ayar)
    # Bitirilmekte olan kayıt da bir süre "aktif"tir; başka bir kayıt işlenirken süren kayıt ise öne geçer.
    if a and not (is_ and is_.suruyor() and os.path.normcase(is_.klasor) == os.path.normcase(a["klasor"])):
        k = a["klasor"]
        try:
            d = oku_json(os.path.join(k, "durum.json"))
            yas = time.time() - os.path.getmtime(os.path.join(k, "durum.json"))
        except (OSError, ValueError):
            return {"hal": "kayit", "klasor": k, "ad": _ad(k), "sure": "başlıyor…", "uyarilar": [], "seviye": {}, "durakli": False,
                    "yuz_yuze": _yuz_yuze(k)}
        return {"hal": "kayit", "klasor": k, "ad": _ad(k), "sure": kisa_sure(d["t"]),
                "durakli": bool(d.get("duraklatildi")), "uyarilar": uyarilar(d, yas),
                "yuz_yuze": _yuz_yuze(k),
                "seviye": {c: v["seviye_db"] for c, v in d["kanallar"].items()}}
    if is_ and is_.suruyor():
        o = kontrol.islem(is_.klasor)
        return {"hal": "isleniyor", "klasor": is_.klasor, "ad": _ad(is_.klasor),
                "asama": o["asama"] if o else is_.ilk_asama}
    hepsi = kontrol.kayitlar(ayar)
    for k in hepsi[:20]:
        o = kontrol.islem(k)
        if o:
            return {"hal": "isleniyor", "klasor": k, "ad": _ad(k), "asama": o.get("asama", "")}
    son = secili if secili in hepsi else hepsi[0] if hepsi else None
    return {"hal": "bos", "klasor": son, "ad": _ad(son) if son else "",
            "dokum": bool(son and os.path.exists(os.path.join(son, "dokum.json"))),
            "not": bool(son and os.path.exists(os.path.join(son, "not.md"))),
            "surum": _zaman(son),
            "hata": is_.hata() if is_ else son_hata(son) if son else None}


def son_hata(klasor: str) -> str | None:
    """Pencere kapatılıp açılsa da yarım kalan işin sebebi görünsün: son işlemin günlüğünden."""
    dokum = os.path.exists(os.path.join(klasor, "dokum.json"))
    if dokum and os.path.exists(os.path.join(klasor, "not.md")):
        return None
    satirlar = _gunluk(os.path.join(klasor, GUNLUK))
    if dokum:
        satirlar = [s for s in satirlar if s.startswith("⚠ Döküm hazır ama")]
    return "Son deneme tamamlanmadı: " + _onemli(satirlar) if satirlar else None


def _gunluk(yol: str) -> list[str]:
    try:
        with open(yol, encoding="utf-8", errors="replace") as f:
            return [s.strip() for s in f if s.strip()]
    except OSError:
        return []


def _onemli(satirlar: list[str]) -> str:
    return ([s for s in satirlar if s.startswith("⚠")] or satirlar)[-1][:220]


def _zaman(klasor: str | None) -> float:
    try:
        return os.path.getmtime(os.path.join(klasor or "", "dokum.json"))
    except OSError:
        return 0.0


def konusmacilar(klasor: str) -> list[dict]:
    """Karşı taraftaki sesler, çok konuşandan aza: {"ham": "K0", "ad", "sure", "ornek": [(t, metin)…]}."""
    sesler: dict[str, dict] = {}
    for o in oku_json(os.path.join(klasor, "dokum.json"))["olaylar"]:
        ham = o.get("ham", o.get("kim"))
        if o["tur"] != "soz" or o.get("kanal") != "diger" or ham == "K?":
            continue
        s = sesler.setdefault(ham, {"ham": ham, "ad": o["kim"], "sure": 0.0, "ornek": []})
        s["sure"] += o["son"] - o["bas"]
        s["ornek"].append((o["t"], o["metin"]))
    for s in sesler.values():  # tanımaya yarayan, uzun cümleler
        s["ornek"] = sorted(sorted(s["ornek"], key=lambda x: -len(x[1]))[:2])
    return sorted(sesler.values(), key=lambda s: -s["sure"])


def _ad(klasor: str) -> str:
    try:
        return oku_json(os.path.join(klasor, "kayit.json")).get("ad") or os.path.basename(klasor)
    except (OSError, ValueError):
        return os.path.basename(klasor)


def _yuz_yuze(klasor: str) -> bool:
    try:
        return bool(oku_json(os.path.join(klasor, "kayit.json")).get("yuz_yuze"))
    except (OSError, ValueError):
        return False


def uyarilar(d: dict, yas: float) -> list[str]:
    if yas > 10:
        return [f"Kaydedici {yas:.0f} sn'dir yanıt vermiyor"]
    if d.get("duraklatildi"):
        return []
    sonuc = []
    for kanal, ad in (("diger", "Karşı taraf"), ("ben", "Mikrofon")):
        c = d["kanallar"].get(kanal)
        if kanal not in d.get("beklenen", [kanal]):
            continue
        if not c:
            sonuc.append(f"{ad} KAYDEDİLMİYOR")
            continue
        sessiz = d["t"] - (c["son_ses"] if c.get("son_ses") is not None else 0)
        if sessiz > 120:
            sonuc.append(f"{ad}: {kisa_sure(sessiz)} süredir ses yok" + (
                f" (toplantının sesi {d['iletisim']} aygıtına gidiyor olabilir)"
                if kanal == "diger" and d.get("iletisim") else ""))
    return sonuc


class Isleme:
    """`tutanak durdur` / `tutanak isle --not` komutunu pencereden bağımsız süreçte koşturur."""

    def __init__(self, klasor: str, *arg: str, ilk_asama: str = "bitiriliyor"):
        self.klasor, self.ilk_asama = klasor, ilk_asama
        self.gunluk = os.path.join(klasor, GUNLUK)
        kok = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ortam = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1",
                     PYTHONPATH=kok + os.pathsep + os.environ.get("PYTHONPATH", ""))
        with open(self.gunluk, "w", encoding="utf-8") as f:
            self.p = subprocess.Popen([konsol_python(), "-m", "tutanak", *arg], stdin=subprocess.DEVNULL,
                                      stdout=f, stderr=subprocess.STDOUT, cwd=kok, env=ortam,
                                      creationflags=0x08000200 if os.name == "nt" else 0)  # NO_WINDOW|NEW_GROUP

    def suruyor(self) -> bool:
        return self.p.poll() is None

    def hata(self) -> str | None:
        if self.p.poll() in (None, 0):
            return None
        return _onemli(_gunluk(self.gunluk) or [f"bilinmeyen hata (kod {self.p.returncode})"])


def konsol_python() -> str:
    """pythonw yerine python: gizli konsolu alt süreçler (ffmpeg, claude) devralır, siyah pencere çıkmaz."""
    d, f = os.path.split(sys.executable)
    aday = os.path.join(d, "python.exe")
    return aday if f.lower() == "pythonw.exe" and os.path.exists(aday) else sys.executable


def kirp(ad: str, n: int = 40) -> str:
    return ad if len(ad) <= n else ad[:n - 1].rstrip() + "…"


# ---------------- pencere ----------------

R = {"z": "#16171a", "k": "#212328", "y": "#eeeeea", "s": "#9a9c9f", "kirmizi": "#e5484d", "mavi": "#4c82f7",
     "yesil": "#3fb46b", "sari": "#f0b429"}


class Panel:
    def __init__(self, ayar: Ayar):
        import tkinter as tk
        self.tk, self.ayar, self.is_, self.mesgul, self.mesaj = tk, ayar, None, "", ""
        self.hal = self.hal_adi = None
        self.taslak = ["", ""]  # yazılmış konu ve katılanlar: pencere hâl değiştirince silinmesin
        self.secili = None  # "Öncekiler"den seçilen kayıt; None = en yeni
        w = self.w = tk.Tk()
        self.yuz_yuze, self.ders = tk.BooleanVar(w, False), tk.BooleanVar(w, False)
        self.en = round(345 * w.winfo_fpixels("1i") / 96)  # ekran ölçeği %150 iken yazı da 1,5 kat
        w.title("Toplantı Asistanı")
        w.configure(bg=R["z"], padx=16, pady=14)
        w.resizable(False, False)
        w.attributes("-topmost", True)
        self.ust = tk.Label(w, bg=R["z"], fg=R["y"], font=("Segoe UI Semibold", 18), anchor="w")
        self.ust.pack(fill="x")
        self.alt = tk.Label(w, bg=R["z"], fg=R["s"], font=("Segoe UI", 10), anchor="w", justify="left",
                            wraplength=self.en)
        self.alt.pack(fill="x", pady=(0, 8))
        self.govde = tk.Frame(w, bg=R["z"], width=self.en)
        self.govde.pack(fill="x")
        tk.Frame(w, bg=R["z"], width=self.en).pack()  # genişlik her hâlde aynı
        self.uyari = tk.Label(w, bg=R["z"], fg=R["sari"], font=("Segoe UI", 9), anchor="w", justify="left",
                              wraplength=self.en)
        self.uyari.pack(fill="x", pady=(8, 0))
        w.update_idletasks()
        gizle(w)
        self.tik()

    # ---- parçalar ----
    def dugme(self, ust, yazi, is_, renk="k", **paket):
        b = self.tk.Button(ust, text=yazi, command=is_, bg=R[renk], fg=R["y"], activebackground=R[renk],
                           activeforeground=R["y"], relief="flat", bd=0, padx=12, pady=8, cursor="hand2",
                           font=("Segoe UI Semibold", 10))
        b.pack(**{"side": "left", "padx": (0, 6), **paket})
        return b

    def kutu(self, ust, etiket):
        self.tk.Label(ust, text=etiket, bg=R["z"], fg=R["s"], font=("Segoe UI", 9), anchor="w").pack(fill="x")
        e = self.tk.Entry(ust, bg=R["k"], fg=R["y"], insertbackground=R["y"], relief="flat", width=40,
                          font=("Segoe UI", 11))
        e.pack(fill="x", ipady=5, pady=(0, 8))
        return e

    def satir(self):
        f = self.tk.Frame(self.govde, bg=R["z"])
        f.pack(fill="x", pady=(4, 0))
        return f

    def kur(self, hal: str, d: dict) -> None:
        """Yalnız hâl değişince pencerenin gövdesi yeniden kurulur (yazılan metin silinmesin)."""
        if hal == "kayit":
            self.taslak = ["", ""]
        elif self.hal_adi in ("bos", "isleniyor"):
            self.taslak = [self.konu.get(), self.kisiler.get()]
        self.hal_adi = hal
        for c in self.govde.winfo_children():
            c.destroy()
        self.tk.Frame(self.govde, bg=R["z"], height=1).pack()  # boş çerçeve eski yüksekliğinde kalır
        if hal in ("bos", "isleniyor"):  # işleme sürerken de sıradaki toplantı kaydedilebilir
            self.konu = self.kutu(self.govde, "Toplantının konusu")
            self.kisiler = self.kutu(self.govde, "Katılanlar (isteğe bağlı, virgülle)")
            self.konu.insert(0, self.taslak[0])
            self.kisiler.insert(0, self.taslak[1])
            self.konu.bind("<Return>", lambda _: self.baslat())
            s = self.satir()
            for yazi, deger in (("Yüz yüze (yalnız mikrofon)", self.yuz_yuze), ("Ders", self.ders)):
                self.tk.Checkbutton(s, text=yazi, variable=deger, bg=R["z"], fg=R["y"], selectcolor=R["k"],
                                    activebackground=R["z"], activeforeground=R["y"],
                                    font=("Segoe UI", 9)).pack(side="left", padx=(0, 10))
            self.dugme(self.satir(), "●  Kaydı başlat", self.baslat, "kirmizi", fill="x", expand=True, padx=0)
            if hal == "bos" and d["klasor"]:
                self.tk.Label(self.govde, text=("Seçilen: " if self.secili else "Son: ") + kirp(d["ad"]), bg=R["z"], fg=R["s"], anchor="w",
                              font=("Segoe UI", 9)).pack(fill="x", pady=(12, 0))
                s = self.satir()
                if d["dokum"]:
                    self.dugme(s, "Dinle / oku", lambda: self.ac(d["klasor"], "izle.html"))
                if d["not"]:
                    self.dugme(s, "Notu aç", lambda: self.not_ac(d["klasor"]))
                elif d["dokum"] and self.ayar.not_motoru == "yok":
                    pass
                elif d["dokum"]:
                    self.dugme(s, "Not yaz", lambda: self.isle("not", d["klasor"]))
                else:
                    self.dugme(s, "Döküm + not çıkar", lambda: self.isle("isle", d["klasor"], "--not"))
                self.oncekiler(s)
                if d["dokum"]:
                    try:
                        sesler = konusmacilar(d["klasor"])
                    except (OSError, ValueError, KeyError):
                        sesler = []
                    if sesler:
                        adsiz = sum(x["ad"] == x["ham"] for x in sesler)
                        self.dugme(self.satir(), f"Konuşanları adlandır ({adsiz} adsız)" if adsiz else "Adları düzelt",
                                   lambda: self.adlandir(d["klasor"], sesler))
        elif hal == "kayit":
            self.cubuk = {}
            for kanal, ad in (("diger", "Karşı taraf"), ("ben", "Mikrofon"))[bool(d.get("yuz_yuze")):]:
                f = self.satir()
                self.tk.Label(f, text=ad, width=11, anchor="w", bg=R["z"], fg=R["s"],
                              font=("Segoe UI", 9)).pack(side="left")
                c = self.tk.Canvas(f, height=8, width=self.en * 2 // 3, bg=R["k"], highlightthickness=0)
                c.pack(side="left")
                self.cubuk[kanal] = (c, c.create_rectangle(0, 0, 0, 8, fill=R["yesil"], width=0))
            self.tk.Frame(self.govde, bg=R["z"], height=8).pack()
            self.metin = self.kutu(self.govde, "Şu anı işaretle (yazıp Enter'a bas, boş da olur)")
            self.metin.bind("<Return>", lambda _: self.isaretle())
            s = self.satir()
            self.dugme(s, "⭐ İşaretle", self.isaretle)
            self.durak = self.dugme(s, "Duraklat", self.duraklat)
            self.dugme(s, "■ Bitir ve not çıkar", self.bitir, "mavi", padx=0)

    def oncekiler(self, ust):
        hepsi = kontrol.kayitlar(self.ayar)[:15]
        if len(hepsi) < 2:
            return
        m = self.tk.Menu(self.w, tearoff=0)
        for k in hepsi:
            m.add_command(label=f"{os.path.basename(k)[:10]}  {kirp(_ad(k))}", command=lambda k=k: self.sec(k))
        b = self.dugme(ust, "Öncekiler ▾", None)
        b.config(command=lambda: m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height()))

    # ---- eylemler ----
    def sec(self, klasor):
        self.secili, self.is_, self.mesaj = klasor, None, ""

    def arkada(self, ad: str, is_) -> None:
        """Pencere donmadan koştur; SystemExit dahil hatayı göster."""
        if self.mesgul:
            return
        self.mesgul, self.mesaj = ad, ""

        def kos():
            try:
                is_()
            except (SystemExit, Exception) as e:
                self.mesaj = str(e).strip()[:300]
            finally:
                self.mesgul = ""
        threading.Thread(target=kos, daemon=True).start()

    def baslat(self):
        konu = self.konu.get().strip() or "toplanti"
        kisiler = [x.strip() for x in self.kisiler.get().split(",") if x.strip()]
        self.is_ = self.secili = None
        yuz, tur = self.yuz_yuze.get(), "ders" if self.ders.get() else ""
        self.arkada("Kayıt başlatılıyor…", lambda: kontrol.baslat(self.ayar, konu, kisiler, None, yuz, tur))

    def isaretle(self):
        try:  # tek satırlık dosya eki; beklemeden sonucu doğru söyler
            kontrol.isaret(self.ayar, self.metin.get().strip())
        except (SystemExit, OSError, ValueError) as e:
            self.mesaj = f"İşaretlenemedi: {e}"
            return
        self.metin.delete(0, "end")
        self.mesaj = "⭐ işaretlendi"
        self.w.after(2000, lambda: setattr(self, "mesaj", "" if self.mesaj.startswith("⭐") else self.mesaj))

    def duraklat(self):
        a = kontrol.aktif(self.ayar)
        if a:
            kontrol.duraklat(self.ayar, os.path.exists(os.path.join(a["klasor"], "DURAKLAT")))

    def bitir(self):
        a = kontrol.aktif(self.ayar)
        if a:
            self.mesaj, self.secili = "", None
            self.is_ = Isleme(a["klasor"], "durdur")

    def isle(self, komut, klasor, *ek):
        self.mesaj = ""
        self.is_ = Isleme(klasor, komut, klasor, *ek, ilk_asama="başlıyor")

    def adlandir(self, klasor, sesler):
        """K0, K1… kim? Söyledikleri cümlelerden tanı, adını yaz."""
        tk = self.tk
        p = tk.Toplevel(self.w, bg=R["z"], padx=16, pady=14)
        p.title("Konuşanları adlandır")
        p.resizable(False, False)
        p.transient(self.w)
        p.attributes("-topmost", True)
        kutular = []
        for x in sesler[:8]:
            ornek = "\n".join(f"{kisa_sure(t)}  “{kirp(m, 95)}”" for t, m in x["ornek"])
            e = self.kutu(p, f"{x['ham']} · {kisa_sure(x['sure'])} konuştu\n{ornek}")
            e.insert(0, "" if x["ad"] == x["ham"] else x["ad"])
            kutular.append((x, e))
        for c in p.winfo_children():
            if isinstance(c, tk.Label):
                c.config(justify="left", wraplength=self.en)
        ogret = tk.BooleanVar(p, False)
        tk.Checkbutton(p, text="Seslerini de tanı: sonraki toplantılarda adıyla gelsinler", variable=ogret, bg=R["z"],
                       fg=R["y"], selectcolor=R["k"], activebackground=R["z"], activeforeground=R["y"],
                       font=("Segoe UI", 9), wraplength=self.en, justify="left").pack(anchor="w", pady=(0, 8))

        def kaydet(_=None):
            yeni = [f"{x['ham']}={ad}" for x, e in kutular if (ad := e.get().strip()) and (ad != x["ad"] or ogret.get())]
            p.destroy()
            if yeni:
                self.is_ = Isleme(klasor, "adlandir", *yeni, "--klasor", klasor, *(["--ogret"] if ogret.get() else []),
                                  ilk_asama="adlar yazılıyor")
                self.mesaj = ("Adlar döküme yazılıyor. Toplantı notu eski adlarla kalır."
                              if os.path.exists(os.path.join(klasor, "not.md")) else "")
        self.dugme(p, "Kaydet", kaydet, "mavi")
        self.dugme(p, "Vazgeç", p.destroy)
        p.bind("<Return>", kaydet)
        p.bind("<Escape>", lambda _: p.destroy())
        kutular[0][1].focus_set()
        p.update_idletasks()
        gizle(p)
        return p, kutular, ogret, kaydet

    def ac(self, klasor, ad):
        try:
            os.startfile(os.path.join(klasor, ad))  # noqa: S606 — kullanıcının kendi dosyası
        except OSError as e:
            self.mesaj = f"Açılamadı: {e}"

    def not_ac(self, klasor):
        from .gorevler import not_dosyasi
        yol = not_dosyasi(klasor, self.ayar)
        if yol:
            self.ac(*os.path.split(yol))

    # ---- döngü ----
    def tik(self):
        try:
            self.ciz(durum_oku(self.ayar, self.is_, self.secili))
        except Exception as e:  # tek okuma hatası pencereyi durdurmasın
            self.uyari.config(text=f"durum okunamadı: {e}")
        self.w.after(700, self.tik)

    def ciz(self, d: dict):
        anahtar = (d["hal"], d["klasor"], d.get("dokum"), d.get("not"), d.get("surum")) if d["hal"] == "bos" else d["hal"]
        if anahtar != self.hal:
            self.hal = anahtar
            self.kur(d["hal"], d)
        uyarilar_ = list(d.get("uyarilar", []))
        if d["hal"] == "kayit":
            self.ust.config(text=("⏸ " if d["durakli"] else "● ") + d["sure"], fg=R["s" if d["durakli"] else "kirmizi"])
            self.alt.config(text=d.get("ad", ""))
            self.durak.config(text="Sürdür" if d["durakli"] else "Duraklat")
            for kanal, (c, r) in self.cubuk.items():
                db = d["seviye"].get(kanal, -90) if not d["durakli"] else -90
                c.coords(r, 0, 0, int(self.en * 2 // 3 * max(0.0, min(1.0, (db + 60) / 50))), 8)
        elif d["hal"] == "isleniyor":
            self.ust.config(text="Döküm hazırlanıyor", fg=R["y"])
            self.alt.config(text=self.mesgul or f"{kirp(d['ad'])} · {d['asama']}\nPencereyi kapatabilir ya da yeni kayda başlayabilirsin.")
        else:
            self.ust.config(text="Hazır", fg=R["y"])
            self.alt.config(text=self.mesgul or "Kayda başlamadan önce katılımcılara haber ver (KVKK).")
            if d.get("hata"):
                uyarilar_.append(d["hata"])
        if self.mesaj:
            uyarilar_.append(self.mesaj)
        self.uyari.config(text="\n".join(uyarilar_))


def gizle(w) -> None:
    """Pencere, kaydedicinin aldığı ekran karelerinde görünmesin (Windows 10 2004+; olmazsa sorun değil)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        u.GetParent.restype = ctypes.c_void_p
        u.GetParent.argtypes = [ctypes.c_void_p]
        u.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        u.SetWindowDisplayAffinity(u.GetParent(w.winfo_id()), 0x11)
    except Exception:
        pass


def calistir(ayar: Ayar | None = None) -> None:
    if os.name == "nt":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    Panel(ayar or yukle()).w.mainloop()


def kisayol() -> str:
    """Masaüstüne "Toplantı Asistanı" kısayolu; konsol penceresi açmadan paneli başlatır."""
    if os.name != "nt":
        raise SystemExit("Kısayol yalnız Windows'ta.")
    kok = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    ps = ("$m=[Environment]::GetFolderPath('Desktop'); $y=Join-Path $m ($env:TUTANAK_AD + '.lnk');"
          "$k=(New-Object -ComObject WScript.Shell).CreateShortcut($y); $k.TargetPath=$env:TUTANAK_PY;"
          "$k.Arguments='-m tutanak panel'; $k.WorkingDirectory=$env:TUTANAK_KOK;"
          "$k.IconLocation='%SystemRoot%\\System32\\mmres.dll,4'; $k.Save();"
          "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Write-Output $y")
    p = subprocess.run([sistem("powershell"), "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=0x08000000,
                       env=dict(os.environ, TUTANAK_AD="Toplantı Asistanı", TUTANAK_KOK=kok,
                                TUTANAK_PY=pyw if os.path.exists(pyw) else sys.executable))
    if p.returncode != 0 or not p.stdout.strip():
        raise SystemExit("Kısayol oluşturulamadı: " + p.stderr.strip()[-300:])
    return p.stdout.strip()
