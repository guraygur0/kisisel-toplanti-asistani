"""Arka plan kaydedici. `tutanak baslat` bunu ayrı (pencere açmayan) bir süreç olarak çalıştırır.

    python -m tutanak.kaydedici <klasör>

Klasöre yazdıkları:
  ses/diger-000.wav …  sistem sesi (WASAPI loopback): karşı taraf
  ses/ben-000.wav …    varsayılan mikrofon: kaydı alan kişi
  parcalar.jsonl       her ses parçasının zaman çizgisindeki yeri, cihazı, örnekleme hızı
  kareler/             ekran anlamlı değiştikçe JPEG (aynı slayda dönüş tekrar kaydedilmez)
  durum.json           2 sn'de bir: ses seviyeleri, son duyulan ses, kare sayısı
  kayit.log            olaylar

Cengiz'in tek dosyalı kaydedicisine göre farklar:
  * Ses `parca_dakika`da bir yeni dosyaya geçer: süreç çökerse en fazla son parça başlıksız kalır
    (işleme sırasında wavfix onarır), kayıt kaybolmaz.
  * Varsayılan ses cihazı değişirse (kulaklık takıldı/çıktı) yeni cihaza geçer; zaman çizgisi korunur.
  * Duraklat/devam: duraklatılan süre sessizlikle doldurulur, işaretlenir.
  * Unutulan kayıt `en_fazla_dakika` sonunda kendini durdurur; disk dolmak üzereyse kareleri bırakır.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
import wave

import numpy as np

from . import cihaz
from .ayar import yukle, oku_json, yaz_json
from .gorsel import DegisimAlgilayici

KANALLAR = ("diger", "ben")


class Kayit:
    def __init__(self, klasor: str):
        self.klasor = klasor
        self.ayar = yukle()
        os.makedirs(os.path.join(klasor, "ses"), exist_ok=True)
        os.makedirs(os.path.join(klasor, "kareler"), exist_ok=True)
        self._log = open(os.path.join(klasor, "kayit.log"), "a", encoding="utf-8")
        self._log_kilit = threading.Lock()
        self.t0 = time.time()
        self._sayac0 = time.perf_counter()
        self.dur = threading.Event()
        self.kare_sayisi = 0
        self.izler: dict[str, Iz] = {}
        self.siralar = {k: 0 for k in KANALLAR}  # kullanılmış parça numarası bir daha verilmez
        self.son_hata: dict[str, str] = {}
        self.kimlik: dict[str, str | None] = {}  # akışlar açıldığındaki varsayılan aygıtlar
        self.son_kurulum = 0.0
        self.iletisim: str | None = None
        self.kanallar = KANALLAR

    # ---- yardımcılar ----
    def yaz(self, m: str) -> None:
        with self._log_kilit:
            try:
                self._log.write(time.strftime("%H:%M:%S ") + m + "\n")
                self._log.flush()
            except (OSError, ValueError):  # disk dolu: günlük yazılamadı diye kayıt ölmesin
                pass

    def sn(self) -> float:
        # Sayaç, duvar saati değil: kayıt sırasında Windows saati eşitlerse zaman çizgisi kaymasın.
        return time.perf_counter() - self._sayac0

    def duraklatildi(self) -> bool:
        return os.path.exists(os.path.join(self.klasor, "DURAKLAT"))

    def jsonl(self, ad: str, kayit: dict) -> None:
        with open(os.path.join(self.klasor, ad), "a", encoding="utf-8") as f:
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")

    def duraklama_yaz(self, bas: float) -> None:
        try:
            self.jsonl("duraklamalar.jsonl", {"bas": bas, "son": self.sn()})
        except OSError as e:  # disk dolu
            self.yaz(f"duraklama yazılamadı: {e}")

    # ---- ses ----
    def _cihaz_bul(self, pa_mod, ornek, kanal: str) -> dict:
        if kanal == "diger":
            return ornek.get_default_wasapi_loopback()
        return ornek.get_default_input_device_info()

    def ses_ac(self, kanal: str) -> None:
        import pyaudiowpatch as pa
        ornek = pa.PyAudio()
        iz = None
        try:
            aygit = self._cihaz_bul(pa, ornek, kanal)
            sira = self.siralar[kanal]
            self.siralar[kanal] += 1
            iz = Iz(self, kanal, aygit, sira, ornek)
            iz.ac()
        except Exception as e:
            # Eski iz (varsa) sürüyor; cihaz izleyici 3 sn'de bir yeniden dener. Aynı hata bir kez yazılır.
            if self.son_hata.get(kanal) != str(e):
                self.son_hata[kanal] = str(e)
                self.yaz(f"{kanal}: açılamadı: {e}")
            if iz:
                iz.vazgec()
            else:
                ornek.terminate()
            return
        self.son_hata.pop(kanal, None)
        # Önce yenisi açılır, sonra eskisi kapanır: parça geçişinde ses kaybı olmaz.
        eski = self.izler.get(kanal)
        self.izler[kanal] = iz
        if eski:
            eski.kapat(iz.bas)
        self.yaz(f"{kanal}: {aygit['name']} · {iz.oran} Hz · {iz.kanal_sayisi} kanal · parça {sira:03d}")

    def kimlikler(self) -> dict:
        """Windows'un şu anki varsayılan aygıtları; sorulamayan kanal son bilinen değerinde kalır."""
        return {k: (cihaz.varsayilan(k) or (self.kimlik.get(k), ""))[0] for k in self.kanallar}

    def yeniden_kur(self) -> None:
        """Bütün akışları kapatıp açar. PortAudio aygıt listesini ancak hiçbir akış açık değilken yeniler;
        tek kanalı açıp kapatmak yeni takılan kulaklığı göstermez. Bedeli iki kanalda ~1 sn."""
        self.kimlik = self.kimlikler()
        self.son_kurulum = self.sn()
        for iz in self.izler.values():
            iz.kapat()
        self.izler.clear()
        for kanal in self.kanallar:
            self.ses_ac(kanal)

    def cihaz_izleyici(self) -> None:
        """Varsayılan aygıt değişince ya da akış kopunca yeniden kur; parça süresi dolunca yeni dosyaya geç."""
        while not self.dur.wait(3.0):
            try:
                yeni = self.kimlikler()
                degisen = [k for k in self.kanallar if yeni[k] != self.kimlik.get(k)]
                kopan = [k for k, iz in self.izler.items() if iz.olu()]
                if degisen:
                    self.yaz("varsayılan ses aygıtı değişti (" + ", ".join(degisen) + "), geçiliyor")
                    self.yeniden_kur()
                elif kopan and self.sn() - self.son_kurulum >= 15:  # bozuk aygıt sağlam kanalı bölüp durmasın
                    self.yaz(", ".join(kopan) + ": akış durdu, yeniden açılıyor")
                    self.yeniden_kur()
                else:
                    for kanal in self.kanallar:
                        iz = self.izler.get(kanal)
                        if iz is None or (kanal not in kopan and iz.sure() >= self.ayar.parca_dakika * 60):
                            self.ses_ac(kanal)
            except Exception as e:
                self.yaz(f"cihaz izleyici hatası: {e}")

    # ---- ekran ----
    def ekran_dongusu(self) -> None:
        from PIL import Image, ImageGrab
        alg = DegisimAlgilayici()
        tum = self.ayar.ekran == "tum"
        while not self.dur.is_set():
            if not self.duraklatildi() and shutil.disk_usage(self.klasor).free > 1_000_000_000:
                try:
                    g = ImageGrab.grab(all_screens=tum)
                    onz = np.asarray(g.convert("L").resize((160, 90), Image.BOX), dtype=np.float32)
                    kaydet, _ = alg.bak(onz)
                    if kaydet:
                        sn = int(self.sn())
                        en = min(g.width, 2560)
                        if g.width > en:
                            g = g.resize((en, int(g.height * en / g.width)), Image.LANCZOS)
                        g.convert("RGB").save(os.path.join(self.klasor, "kareler", f"kare-{sn:05d}.jpg"),
                                              quality=82, optimize=True)
                        self.kare_sayisi += 1
                except Exception as e:  # kilit ekranı, UAC masaüstü vb.
                    self.yaz(f"ekran: {e}")
            self.dur.wait(self.ayar.ekran_araligi)

    # ---- durum ----
    def durum_yaz(self) -> None:
        d = {"t": round(self.sn(), 1), "kare": self.kare_sayisi, "duraklatildi": self.duraklatildi(),
             "iletisim": self.iletisim, "beklenen": list(self.kanallar),
             "kanallar": {k: iz.durum() for k, iz in list(self.izler.items())}}
        yaz_json(os.path.join(self.klasor, "durum.json"), d, ensure_ascii=False)

    # ---- ana döngü ----
    def calistir(self) -> None:
        bilgi_yolu = os.path.join(self.klasor, "kayit.json")
        bilgi = oku_json(bilgi_yolu) if os.path.exists(bilgi_yolu) else {}
        bilgi.update({"baslangic": self.t0, "pid": os.getpid(), "surum": 2,
                      "ekran_araligi": self.ayar.ekran_araligi})
        if bilgi.get("yuz_yuze"):  # herkes aynı odada: bilgisayarın kendi sesi kaydedilmez
            self.kanallar = ("ben",)
        self.yeniden_kur()
        self.iletisim = None if bilgi.get("yuz_yuze") else cihaz.ayri_iletisim_cikisi()
        if self.iletisim:
            self.yaz(f"⚠ Windows'ta görüşmeler için ayrı bir çıkış seçili: {self.iletisim}. Toplantının sesi oradan "
                     "geliyorsa kaydedilmez; toplantı uygulamasında hoparlörü yukarıdaki aygıta getir.")
        yaz_json(bilgi_yolu, bilgi, ensure_ascii=False)
        uyku_engelle(True)
        threading.Thread(target=self.ekran_dongusu, daemon=True).start()
        izleyici = threading.Thread(target=self.cihaz_izleyici, daemon=True)
        izleyici.start()
        self.yaz("kayıt başladı")

        dur_dosyasi = os.path.join(self.klasor, "DUR")
        duraklama_bas = None
        sinir = self.ayar.en_fazla_dakika * 60
        while not os.path.exists(dur_dosyasi):
            d = self.duraklatildi()
            if d and duraklama_bas is None:
                duraklama_bas = self.sn(); self.yaz("duraklatıldı")
            elif not d and duraklama_bas is not None:
                self.duraklama_yaz(duraklama_bas)
                duraklama_bas = None; self.yaz("devam")
            if self.sn() > sinir:
                self.yaz(f"en fazla süre ({self.ayar.en_fazla_dakika:.0f} dk) doldu, kendiliğinden duruyor")
                break
            try:
                self.durum_yaz()
            except Exception as e:
                self.yaz(f"durum: {e}")
            time.sleep(1.0)

        if duraklama_bas is not None:
            self.duraklama_yaz(duraklama_bas)
        self.dur.set()
        izleyici.join(10)  # tam o sırada yeni akış açıyorsa açık kalmasın
        for iz in list(self.izler.values()):
            iz.kapat()
        uyku_engelle(False)
        for f in ("DUR", "DURAKLAT"):
            try:
                os.remove(os.path.join(self.klasor, f))
            except FileNotFoundError:
                pass
        try:
            self.durum_yaz()
        except Exception as e:
            self.yaz(f"durum: {e}")
        self.yaz(f"kayıt bitti, süre {self.sn():.0f} sn, {self.kare_sayisi} kare")
        open(os.path.join(self.klasor, "BITTI"), "w").close()


def uyku_engelle(ac: bool) -> None:
    """Kayıt sürerken bilgisayar kendiliğinden uyumasın (ekran kapanabilir). Çağıran iş parçacığına bağlıdır."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if ac else 0))


class Iz:
    """Bir giriş akışını parça WAV'a yazar; kesintileri duvar saatine göre sessizlikle doldurur."""

    def __init__(self, kayit: Kayit, kanal: str, cihaz: dict, sira: int, ornek=None):
        self.k = kayit
        self.ornek = ornek
        self.kanal = kanal
        self.cihaz = cihaz
        self.sira = sira
        self.oran = int(cihaz["defaultSampleRate"])
        # WASAPI paylaşımlı kipte kanal sayısı aygıtınkiyle aynı olmalı (5.1/7.1 çıkışta 2 istemek açılmaz);
        # dosyaya yine en çok iki kanal yazılır.
        self.giris_kanal = max(1, int(cihaz["maxInputChannels"]))
        self.kanal_sayisi = min(2, self.giris_kanal)
        self.bas = kayit.sn()  # zaman çizgisindeki başlangıç; akış gerçekten başlayınca kesinleşir
        self.basladi = False
        self.yazilan = 0
        self.kilit = threading.Lock()
        self.dosya = f"ses/{kanal}-{sira:03d}.wav"
        self.w = wave.open(os.path.join(kayit.klasor, self.dosya), "wb")
        self.w.setnchannels(self.kanal_sayisi)
        self.w.setsampwidth(2)
        self.w.setframerate(self.oran)
        self.s = None
        self.kapali = False
        self.son_veri = time.time()
        self.seviye = -90.0
        self.son_ses = None  # konuşma eşiğini geçen son an (sn)

    def sure(self) -> float:
        return self.k.sn() - self.bas

    def olu(self) -> bool:
        if self.kapali or self.s is None:
            return True
        try:
            if not self.s.is_active():  # sürücü akışı kesti (cihaz çıktı, geri çağırma hatası)
                return True
        except Exception:
            return True
        # Loopback sessizlikte veri göndermez; bu yüzden yalnız mikrofonun susması arıza sayılır.
        return self.kanal == "ben" and time.time() - self.son_veri > 10

    def _doldur(self, gelecek: int = 0, son: float | None = None) -> None:
        beklenen = int(((self.k.sn() if son is None else son) - self.bas) * self.oran) - gelecek
        eksik = beklenen - self.yazilan
        if eksik > (self.k.ayar.parca_dakika * 60 + 60) * self.oran:
            # Bir parça bu kadar uzayamaz: bilgisayar uyudu. Doldurmak GB'larca sıfır yazar ve WAV'ın 4 GB
            # sınırını aşar; parça burada biter, boşluğu zaman çizgisi zaten sessiz bırakır.
            raise RuntimeError("uzun boşluk (uyku), yeni parçaya geçiliyor")
        if eksik > self.oran // 5:  # 200 ms'den büyük boşluk
            self.yazilan += eksik
            while eksik > 0:  # saniye saniye: uzun boşluk (uyku, duraklatma) belleği şişirmesin
                n = min(eksik, self.oran)
                self.w.writeframes(b"\x00" * (n * self.kanal_sayisi * 2))
                eksik -= n

    def cb(self, veri, n, zaman, durum):
        """Buradan istisna sızmamalı: PyAudio onu akışı açan iş parçacığına fırlatır ve ana döngüyü öldürür."""
        try:
            return self._cb(veri, n)
        except Exception as e:
            self.k.yaz(f"{self.kanal}: ses yazılamadı: {e}")
            return (None, 1)  # paComplete: akış biter, izleyici yenisini açar

    def _cb(self, veri, n):
        import pyaudiowpatch as pa
        self.son_veri = time.time()
        if self.giris_kanal > 2:  # sol, sağ + konuşmanın çoğu kez geldiği orta hoparlör
            c = np.frombuffer(veri, dtype=np.int16).reshape(-1, self.giris_kanal).astype(np.int32)
            veri = np.clip(c[:, :2] + c[:, 2:3], -32768, 32767).astype(np.int16).tobytes()
        if self.k.duraklatildi():
            return (None, pa.paContinue)
        with self.kilit:
            if self.kapali:
                return (None, pa.paComplete)
            if not self.basladi:
                self.basladi, self.bas = True, max(0.0, self.k.sn() - n / self.oran)
            self._doldur(n)
            self.w.writeframes(veri)
            self.yazilan += n
        x = np.frombuffer(veri, dtype=np.int16).astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(x * x))) if x.size else 0.0
        self.seviye = 20 * np.log10(max(rms, 1e-5))
        if self.seviye > -45:
            self.son_ses = self.k.sn()
        return (None, pa.paContinue)

    def ac(self) -> None:
        import pyaudiowpatch as pa
        self.s = self.ornek.open(format=pa.paInt16, channels=self.giris_kanal, rate=self.oran, input=True,
                            input_device_index=self.cihaz["index"], frames_per_buffer=2048,
                            stream_callback=self.cb)
        self.s.start_stream()
        # Akışı açmak ~1 sn sürebilir. O süre bu parçaya sayılırsa sessizlikle dolar ve parça geçişinde
        # eski akışın o sırada kaydettiği gerçek sesi ezer; başlangıç bu yüzden burada kesinleşir.
        with self.kilit:
            if not self.basladi:
                self.basladi, self.bas = True, self.k.sn()
        # Yalnız gerçekten açılan parça listeye girer.
        self.k.jsonl("parcalar.jsonl", {"kanal": self.kanal, "dosya": self.dosya, "bas": round(self.bas, 3),
                                        "oran": self.oran, "kanal_sayisi": self.kanal_sayisi,
                                        "cihaz": self.cihaz.get("name", "")})

    def _akisi_kapat(self) -> None:
        for is_ in ((self.s.stop_stream, self.s.close) if self.s is not None else ()):
            try:
                is_()
            except Exception:
                pass
        if self.ornek is not None:
            try:
                self.ornek.terminate()
            except Exception:
                pass

    def vazgec(self) -> None:
        """Açılamayan parçanın boş dosyasını bırakma."""
        self._akisi_kapat()
        with self.kilit:
            self.kapali = True
            try:
                self.w.close()
            except Exception:  # disk dolu
                pass
        try:
            os.remove(os.path.join(self.k.klasor, self.dosya))
        except OSError:
            pass

    def kapat(self, son: float | None = None) -> None:
        """`son`: yerine geçen parçanın başlangıcı; sessizlik dolgusu o ana kadar yapılır."""
        if self.kapali:
            return
        self._akisi_kapat()
        with self.kilit:
            self.kapali = True
            try:
                if not self.k.duraklatildi():
                    self._doldur(son=son)
            except Exception as e:
                self.k.yaz(f"{self.kanal}: parça sonu doldurulamadı: {e}")
            try:
                self.w.close()
            except Exception as e:  # bir kanalın hatası ötekinin kapanışını engellemesin
                self.k.yaz(f"{self.kanal}: parça kapatılamadı: {e}")

    def durum(self) -> dict:
        return {"cihaz": self.cihaz.get("name", ""), "seviye_db": round(self.seviye, 1),
                "son_ses": None if self.son_ses is None else round(self.son_ses, 1), "parca": self.sira}


if __name__ == "__main__":
    k = Kayit(sys.argv[1])
    try:
        k.calistir()
    except Exception as e:  # sessiz ölmesin: sebebi log'a
        import traceback
        k.yaz("ÖLÜMCÜL: " + "".join(traceback.format_exception(e)))
        open(os.path.join(sys.argv[1], "BITTI"), "w").close()
        raise
