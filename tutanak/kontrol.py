"""Kayıt denetimi: başlat, durum, durdur, duraklat/devam, işaret."""
from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
import time
import unicodedata

from .ayar import Ayar, oku_json, yaz_json
from .cikti import kisa_sure


def aktif_yolu(ayar: Ayar) -> str:
    return os.path.join(ayar.ev, "aktif.json")


def canli(pid: int) -> bool:
    """Süreç hâlâ çalışıyor mu (Windows'ta PID yeniden kullanımına karşı çıkış koduna bakar)."""
    if not pid:
        return False
    if os.name != "nt":
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False
    import ctypes
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
    if not h:
        return False
    kod = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(kod))
    ctypes.windll.kernel32.CloseHandle(h)
    return kod.value == 259  # STILL_ACTIVE


def surec_baslangici(pid: int) -> float | None:
    """Sürecin başladığı an (epoch sn); bilinemiyorsa None."""
    if os.name != "nt":
        return None
    import ctypes
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return None
    z = [ctypes.c_ulonglong() for _ in range(4)]
    tamam = ctypes.windll.kernel32.GetProcessTimes(h, *(ctypes.byref(x) for x in z))
    ctypes.windll.kernel32.CloseHandle(h)
    return z[0].value / 1e7 - 11644473600 if tamam else None


def ayni_surec(pid: int | None, an: float) -> bool:
    """`an`da yaşadığı bilinen süreç hâlâ çalışıyor mu?

    Yalnız PID'e bakmak yetmez: bilgisayar yeniden açılınca aynı numara başka bir programa verilebilir
    ve bitmiş kayıt sonsuza dek "sürüyor" görünür. O andan sonra başlamış süreç bizimki değildir.
    """
    if not pid or not canli(pid):
        return False
    bas = surec_baslangici(pid)
    return bas is None or bas <= an + 5


# ---- işleme kilidi ----
KILIT = "ISLENIYOR"


def islem(klasor: str) -> dict | None:
    """Bu kaydı şu an işleyen süreç: {"pid", "bas", "asama"} ya da None (ölü kilit yok sayılır)."""
    yol = os.path.join(klasor, KILIT)
    try:
        o = oku_json(yol)
        return o if ayni_surec(o.get("pid"), o.get("bas", 0)) else None
    except (OSError, ValueError):
        return None


class Kilit:
    """Aynı kaydın iki kez aynı anda işlenmesini önler ve aşamayı dışarıya (panel, durum) gösterir."""

    def __init__(self, klasor: str):
        self.yol = os.path.join(klasor, KILIT)
        self.klasor = klasor
        self.bas = time.time()
        self.son = ""

    def __enter__(self) -> "Kilit":
        with tek_basina(self.yol + ".kapi"):  # denetle + yaz bölünmesin
            o = islem(self.klasor)
            if o:
                raise SystemExit(f"Bu kayıt şu an zaten işleniyor ({o.get('asama') or 'başlıyor'}): "
                                 f"{os.path.basename(self.klasor)}")
            self.asama("başlıyor")
        return self

    def asama(self, metin: str) -> None:
        if metin != self.son:
            self.son = metin
            try:
                yaz_json(self.yol, {"pid": os.getpid(), "bas": self.bas, "asama": metin}, ensure_ascii=False)
            except OSError:
                pass  # gösterge yazılamadı diye işleme durmasın

    def oran(self, ad: str):
        """motor.dok için ilerleme bildirimi: 0–1 → "ad %40"."""
        return lambda o: self.asama(f"{ad} %{int(100 * max(0.0, min(1.0, o)))}")

    def __exit__(self, *_) -> None:
        try:
            os.remove(self.yol)
        except OSError:
            pass


def aktif(ayar: Ayar) -> dict | None:
    yol = aktif_yolu(ayar)
    try:
        an = os.path.getmtime(yol)
        a = oku_json(yol)
        k = a["klasor"]
    except FileNotFoundError:  # yok ya da başka süreç (panel, durdur) az önce kaldırdı
        return None
    except (ValueError, KeyError, TypeError):  # elektrik kesintisinde bozulmuş: her komutu kilitlemesin
        _unut(ayar)
        return None
    if os.path.exists(os.path.join(k, "BITTI")) or not os.path.isdir(k):  # kendi durmuş ya da klasör silinmiş
        _unut(ayar)
        return None
    if not ayni_surec(a.get("pid"), an):
        # Kaydedici çökmüş ya da bilgisayar kapanmış: ses parçaları diskte, kayıt kurtarılabilir.
        with open(os.path.join(k, "kayit.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + "kaydedici beklenmedik biçimde durdu (süreç yok)\n")
        open(os.path.join(k, "BITTI"), "w").close()
        _unut(ayar)
        print(f"⚠ Önceki kayıt yarıda kesilmiş (kaydedici çalışmıyor): {os.path.basename(k)}\n"
              f"  Kaydedilen kısım korunuyor; işlemek için: tutanak isle \"{os.path.basename(k)}\"")
        return None
    return a


def _unut(ayar: Ayar) -> None:
    try:
        os.remove(aktif_yolu(ayar))
    except FileNotFoundError:
        pass


def slug(ad: str) -> str:
    t = unicodedata.normalize("NFKD", ad.strip().lower())
    t = "".join(c for c in t if not unicodedata.combining(c)).replace("ı", "i")
    t = re.sub(r"[^a-z0-9_-]+", "-", t).strip("-")
    return t[:60] or "toplanti"


def yeni_klasor(kok: str, ad: str) -> str:
    """Her kayda ayrı klasör: aynı dakikada aynı adla başlayan ikinci kayıt ilkinin sesini ezmesin."""
    n = 1
    while True:
        k = os.path.join(kok, ad if n == 1 else f"{ad}-{n}")
        try:
            os.makedirs(k)
            return k
        except FileExistsError:
            n += 1


@contextlib.contextmanager
def tek_basina(yol: str):
    """Süreçler arası kilit; süreç ölürse işletim sistemi bırakır, bayat kilit kalmaz."""
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol, "a+b") as f:
        if os.name == "nt":
            import msvcrt
            for kalan in range(100, -1, -1):
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if not kalan:
                        raise SystemExit("Başka bir tutanak komutu sürüyor; birazdan yeniden dene.") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
            yield


def baslat(ayar: Ayar, ad: str, kisiler: list[str], kisi: int | None, yuz_yuze: bool = False, tur: str = "") -> str:
    ek = {**({"yuz_yuze": True} if yuz_yuze else {}), **({"tur": tur} if tur else {})}
    with tek_basina(aktif_yolu(ayar) + ".kilit"):
        klasor = _surec_ac(ayar, {"ad": ad, "katilimcilar": kisiler, "kisi": kisi, **ek})
    return _acilisi_bekle(ayar, klasor)


def _surec_ac(ayar: Ayar, bilgi: dict) -> str:
    a = aktif(ayar)
    if a:
        raise SystemExit(f"Süren kayıt var: {a['klasor']}\nÖnce: tutanak durdur")
    klasor = yeni_klasor(ayar.kayitlar, time.strftime("%Y-%m-%d-%H%M-") + slug(bilgi["ad"]))
    os.makedirs(ayar.ev, exist_ok=True)
    yaz_json(os.path.join(klasor, "kayit.json"), bilgi, ensure_ascii=False)
    py = sys.executable
    pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
    if os.name == "nt" and os.path.exists(pyw):
        py = pyw
    bayrak = (0x00000008 | 0x00000200 | 0x08000000) if os.name == "nt" else 0  # DETACHED|NEW_GROUP|NO_WINDOW
    kok = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ortam = dict(os.environ, PYTHONPATH=kok + os.pathsep + os.environ.get("PYTHONPATH", ""))
    p = subprocess.Popen([py, "-m", "tutanak.kaydedici", klasor], creationflags=bayrak, cwd=kok, env=ortam,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # Hemen kaydet: bu pencere açılışı beklerken kapanırsa kayıt sahipsiz ve görünmez sürmesin.
    yaz_json(aktif_yolu(ayar), {"klasor": klasor, "pid": p.pid}, ensure_ascii=False)
    return klasor


def _acilisi_bekle(ayar: Ayar, klasor: str) -> str:
    for _ in range(40):
        if os.path.exists(os.path.join(klasor, "durum.json")):
            break
        if os.path.exists(os.path.join(klasor, "BITTI")):
            _unut(ayar)
            raise SystemExit("Kaydedici başlarken öldü:\n" + _log(klasor))
        time.sleep(0.5)
    else:
        open(os.path.join(klasor, "DUR"), "w").close()  # geç açılırsa sahipsiz kayıt sürmesin
        raise SystemExit("Kaydedici 20 sn'de başlamadı; kayit.log: " + klasor)
    print("Kayıt başladı:", klasor)
    print(_log(klasor).strip())
    d = oku_json(os.path.join(klasor, "durum.json"))
    beklenen = d.get("beklenen", ["diger", "ben"])
    for kanal, kim in (("diger", "Karşı tarafın sesi"), ("ben", "Mikrofonun")):
        if kanal in beklenen and kanal not in d["kanallar"]:
            print(f"\n⚠ {kim} KAYDEDİLMİYOR (cihaz açılamadı). Araç 3 sn'de bir yeniden dener; "
                  "kontrol: tutanak durum")
    print("\nHatırlatma: katılımcılara kayıt alındığını söyle (KVKK)." + (
        " Kulaklık takılı değilse mikrofon karşı tarafı da duyar." if "diger" in beklenen else
        " Yalnız mikrofon kaydediliyor; bilgisayarı konuşanlara yakın tut."))
    return klasor


def _log(klasor: str) -> str:
    yol = os.path.join(klasor, "kayit.log")
    return open(yol, encoding="utf-8").read() if os.path.exists(yol) else ""


def durum(ayar: Ayar) -> None:
    a = aktif(ayar)
    for k in kayitlar(ayar)[:20]:
        o = islem(k)
        if o:
            print(f"İşleniyor: {os.path.basename(k)} · {o.get('asama')}")
    if not a:
        print("Süren kayıt yok.")
        return
    k = a["klasor"]
    if not os.path.exists(os.path.join(k, "durum.json")):
        print(f"Kayıt başlatılıyor: {os.path.basename(k)}")
        return
    d = oku_json(os.path.join(k, "durum.json"))
    bayat = time.time() - os.path.getmtime(os.path.join(k, "durum.json"))
    print(f"Kayıt sürüyor: {os.path.basename(k)}" + (f"  ⚠ kaydedici {bayat:.0f} sn'dir durum yazmıyor" if bayat > 10 else ""))
    print(f"Süre: {kisa_sure(d['t'])} · kare: {d['kare']}" + (" · ⏸ DURAKLATILDI" if d.get("duraklatildi") else ""))
    for kanal, ad in (("diger", "karşı taraf"), ("ben", "mikrofon")):
        c = d["kanallar"].get(kanal)
        if kanal not in d.get("beklenen", [kanal]):
            continue
        if not c:
            print(f"  {ad:<12} ⚠ AÇIK DEĞİL")
            continue
        son = c.get("son_ses")
        sessiz = d["t"] - son if son is not None else d["t"]
        uyari = f"  ⚠ {kisa_sure(sessiz)}'dir ses yok" if sessiz > 120 else ""
        cubuk = "█" * max(0, min(20, int((c["seviye_db"] + 60) / 3)))
        print(f"  {ad:<12} {c['cihaz'][:40]:<40} {c['seviye_db']:6.1f} dB {cubuk}{uyari}")


def durdur(ayar: Ayar) -> str:
    a = aktif(ayar)
    if not a:
        raise SystemExit("Süren kayıt yok.")
    k = a["klasor"]
    open(os.path.join(k, "DUR"), "w").close()
    for _ in range(80):
        if os.path.exists(os.path.join(k, "BITTI")):
            break
        time.sleep(0.5)
    else:
        raise SystemExit("Kaydedici 40 sn içinde durmadı; kayit.log: " + k)
    _unut(ayar)
    print("Kayıt bitti:", k)
    print("\n".join(_log(k).strip().splitlines()[-4:]))
    return k


def duraklat(ayar: Ayar, devam: bool) -> None:
    a = aktif(ayar)
    if not a:
        raise SystemExit("Süren kayıt yok.")
    yol = os.path.join(a["klasor"], "DURAKLAT")
    if devam:
        if os.path.exists(yol):
            os.remove(yol)
        print("Kayıt devam ediyor.")
    else:
        open(yol, "w").close()
        print("Kayıt duraklatıldı (ses ve ekran alınmıyor). Sürdürmek için: tutanak devam")


def isaret(ayar: Ayar, metin: str) -> None:
    a = aktif(ayar)
    if not a:
        raise SystemExit("Süren kayıt yok.")
    k = a["klasor"]
    # Kaydedicinin kendi süresi + o yazımdan bu yana geçen: saat değişse de işaret doğru ana düşer.
    dj = os.path.join(k, "durum.json")
    if not os.path.exists(dj):
        raise SystemExit("Kayıt henüz başlıyor; birkaç saniye sonra yeniden dene.")
    t = oku_json(dj)["t"] + min(5.0, max(0.0, time.time() - os.path.getmtime(dj)))
    with open(os.path.join(k, "isaretler.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": round(t, 1), "metin": metin or "önemli"}, ensure_ascii=False) + "\n")
    print(f"⭐ işaret {kisa_sure(t)}: {metin or 'önemli'}")


def kayitlar(ayar: Ayar) -> list[str]:
    if not os.path.isdir(ayar.kayitlar):
        return []
    return sorted((os.path.join(ayar.kayitlar, d) for d in os.listdir(ayar.kayitlar)
                   if os.path.exists(os.path.join(ayar.kayitlar, d, "kayit.json"))), reverse=True)


def islenmemisler(ayar: Ayar) -> list[str]:
    """Bitmiş ama dökümü çıkmamış kayıtlar, eskiden yeniye."""
    a = aktif(ayar)
    suren = a["klasor"] if a else None
    return [k for k in reversed(kayitlar(ayar))
            if k != suren and not os.path.exists(os.path.join(k, "dokum.md")) and not islem(k)
            and (os.path.isdir(os.path.join(k, "ses")) or any(
                f.endswith((".wav", ".flac")) for f in os.listdir(k)))]


def sec(ayar: Ayar, klasor: str | None) -> str:
    """Klasör verilmezse en yeni kayıt; kısmi ad verilirse eşleşen en yeni kayıt."""
    if klasor and os.path.isdir(klasor):
        return os.path.abspath(klasor)
    hepsi = kayitlar(ayar)
    if klasor:
        hepsi = [k for k in hepsi if klasor.lower() in os.path.basename(k).lower()
                 or slug(klasor) in os.path.basename(k)]  # "HSD haftalık" → hsd-haftalik
    if not hepsi:
        raise SystemExit("Kayıt bulunamadı" + (f": {klasor}" if klasor else f" ({ayar.kayitlar})"))
    return hepsi[0]
