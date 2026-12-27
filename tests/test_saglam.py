"""1.5 denetiminde bulunan hatalar ve yeni özellikler: her test, düzeltmeden önce başarısız olan bir durumdur."""
import contextlib
import datetime as dt
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import wave
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_kayit import Kaydedici as _Kaydedici  # noqa: E402
from tutanak import (aktar, arama, cli, gorevler, gorsel, isle, kisiler, kontrol, modeller, motor, notyaz,  # noqa: E402
                     panel, ses, sor, surec, wavfix)
from tutanak.ayar import Ayar, oku_json, yaz_json  # noqa: E402
from tutanak.birlestir import Ifade, Kelime  # noqa: E402
from tutanak.cikti import hepsini_yaz, json_oku  # noqa: E402

SESSIZ = contextlib.redirect_stdout


class Ortam(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = t.name
        self.ayar = Ayar(kayitlar=os.path.join(self.d, "kayitlar"), modeller=os.path.join(self.d, "m"))
        y = mock.patch.object(Ayar, "ev", self.d, create=True) if not isinstance(getattr(Ayar, "ev", None), property) \
            else mock.patch.object(Ayar, "ev", property(lambda s: self.d))
        y.start()
        self.addCleanup(y.stop)
        os.makedirs(self.ayar.kayitlar)

    def kayit(self, ad, konu, bas, notu=None, sozler=(), **ek):
        k = os.path.join(self.ayar.kayitlar, ad)
        os.makedirs(k)
        bilgi = {"ad": konu, "baslangic": bas, "katilimcilar": [], **ek}
        yaz_json(os.path.join(k, "kayit.json"), bilgi, ensure_ascii=False)
        hepsini_yaz(k, [Ifade(i * 10., i * 10. + 5, kim, m, "diger", .9, [], kim) for i, (kim, m) in enumerate(sozler)],
                    [], [], bilgi)
        if notu is not None:
            with open(os.path.join(k, "not.md"), "w", encoding="utf-8") as f:
                f.write(notu)
        return k


class KaydediciDayanikli(_Kaydedici):
    """Üst sınıfın bütün testleri burada yeniden koşmasın diye yalnız kurulum kullanılır."""

    def test_yazma_hatasi_surucuye_sizmaz(self):
        # PyAudio, geri çağırmadan sızan istisnayı akışı açan iş parçacığına fırlatır: kayıt sessizce ölürdü.
        self.k.yeniden_kur()
        self.k.izler["diger"].w = mock.Mock(writeframes=mock.Mock(side_effect=OSError("disk dolu")))
        self.assertEqual(self.k.izler["diger"].s.geri(b"\0\0" * 100, 100, None, 0), (None, self.surucu.paComplete))

    def test_gunluk_yazilamazsa_kayit_olmez(self):
        eski = self.k._log
        self.k._log = mock.Mock(write=mock.Mock(side_effect=OSError(28, "disk dolu")))
        self.k.yaz("x")
        self.k._log = eski

    def test_uzun_uyku_dosyayi_sisirmez(self):
        self.k.yeniden_kur()
        self.ses_ver("diger", 1)
        self.an += 8 * 3600  # 4 GB'lık WAV sınırını aşardı
        self.assertEqual(self.k.izler["diger"].s.geri(b"\0\0" * 1600, 1600, None, 0)[1], self.surucu.paComplete)
        self.k.izler["diger"].kapat()
        self.assertLess(os.path.getsize(os.path.join(self.d, "ses", "diger-000.wav")), 100_000)

    def test_cok_kanalli_cikis(self):
        self.k.yeniden_kur()
        iz = self.k.izler["diger"]
        iz.giris_kanal, iz.kanal_sayisi = 6, 2
        iz.w.close()
        iz.w = wave.open(os.path.join(self.d, iz.dosya), "wb")
        iz.w.setparams((2, 2, 16000, 0, "NONE", ""))
        self.an = 100 / 16000
        iz.s.geri(np.tile(np.array([100, 200, 1000, 7, 7, 7], "<i2"), (100, 1)).tobytes(), 100, None, 0)
        iz.kapat()
        with wave.open(os.path.join(self.d, iz.dosya)) as w:
            self.assertEqual((w.getnframes(), np.frombuffer(w.readframes(1), "<i2").tolist()), (100, [1100, 1200]))

    def test_yuz_yuze_yalniz_mikrofon(self):
        self.k.kanallar = ("ben",)
        self.k.yeniden_kur()
        self.assertEqual(list(self.k.izler), ["ben"])
        self.k.durum_yaz()
        d = oku_json(os.path.join(self.d, "durum.json"))
        self.assertEqual(panel.uyarilar(d, 0), [])
        self.izle()  # izleyici öteki kanalı açmaya kalkmasın
        self.assertEqual(list(self.k.izler), ["ben"])


for _ad in dir(_Kaydedici):
    if _ad.startswith("test_") and _ad not in vars(KaydediciDayanikli):
        setattr(KaydediciDayanikli, _ad, None)
del _Kaydedici


class Wav(unittest.TestCase):
    def test_4gb_ustu_baslik(self):
        with tempfile.TemporaryDirectory() as d:
            y = os.path.join(d, "a.wav")
            with wave.open(y, "wb") as w:
                w.setparams((2, 2, 48000, 0, "NONE", ""))
                w.writeframes(b"\0" * 4000)
            with mock.patch.object(wavfix.os.path, "getsize", lambda _: 5 << 30):
                self.assertTrue(wavfix.onar(y))
                self.assertFalse(wavfix.onar(y))


class Denetim(Ortam):
    def test_bozuk_ya_da_silinmis_aktif_kilitlemez(self):
        for icerik in (b"\0" * 40, b"{}", json.dumps({"klasor": os.path.join(self.d, "yok"), "pid": os.getpid()}).encode()):
            with open(kontrol.aktif_yolu(self.ayar), "wb") as f:
                f.write(icerik)
            self.assertIsNone(kontrol.aktif(self.ayar))
            self.assertFalse(os.path.exists(kontrol.aktif_yolu(self.ayar)))

    def test_ayni_anda_iki_baslat_tek_kayit(self):
        acilan, sonuc = [], []

        def popen(komut, **_):
            time.sleep(.2)
            acilan.append(komut[-1])
            yaz_json(os.path.join(komut[-1], "durum.json"), {"t": 0, "kanallar": {}, "beklenen": []})
            return mock.Mock(pid=os.getpid())

        def kos():
            try:
                kontrol.baslat(self.ayar, "x", [], None)
                sonuc.append("tamam")
            except SystemExit:
                sonuc.append("red")
        with mock.patch.object(kontrol.subprocess, "Popen", popen), SESSIZ(io.StringIO()), \
                mock.patch.object(kontrol, "ayni_surec", lambda *a: True):
            isler = [threading.Thread(target=kos) for _ in range(3)]
            [i.start() for i in isler]
            [i.join() for i in isler]
        self.assertEqual((len(acilan), sorted(sonuc)), (1, ["red", "red", "tamam"]))

    def test_yarim_kilit_dosyasi_ikinciyi_iceri_almaz(self):
        k = self.kayit("a", "a", 1)
        with kontrol.Kilit(k):
            with self.assertRaises(SystemExit):
                kontrol.Kilit(k).__enter__()
        with kontrol.Kilit(k):
            pass


class Surec(Ortam):
    def test_calisilan_klasordeki_program_secilmez(self):
        ad = "sahte.cmd" if os.name == "nt" else "sahte"
        for k in ("cwd", "yol"):
            os.makedirs(os.path.join(self.d, k))
            with open(os.path.join(self.d, k, ad), "w") as f:
                f.write("")
            os.chmod(os.path.join(self.d, k, ad), 0o755)
        once = os.getcwd()
        self.addCleanup(os.chdir, once)
        os.chdir(os.path.join(self.d, "cwd"))
        with mock.patch.dict(os.environ, PATH="." + os.pathsep + os.path.join(self.d, "yol")):
            self.assertEqual(os.path.dirname(surec.bul("sahte")), os.path.join(self.d, "yol"))
            self.assertIsNone(surec.bul("olmayan"))
        os.chdir(once)

    def test_zaman_asimi_torunu_da_kapatir(self):
        pid = os.path.join(self.d, "pid")
        torun = f"import os,time;open({pid!r},'w').write(str(os.getpid()));time.sleep(60)"
        cocuk = f"import subprocess,sys;subprocess.run([sys.executable,'-c',{torun!r}])"
        t = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            surec.kostur([sys.executable, "-c", cocuk], "", 4, self.d)
        self.assertLess(time.monotonic() - t, 12)
        with open(pid) as f:
            n = int(f.read())
        for _ in range(50):
            if not kontrol.canli(n):
                break
            time.sleep(.1)
        if os.name == "nt":  # Linux'ta sahipsiz torun kısa süre zombi kalabilir
            self.assertFalse(kontrol.canli(n))


class NotGuvenligi(Ortam):
    def test_etkisiz(self):
        for s in ("```dataviewjs\nx\n```", "<% tp.x %>", "<img src=http://x>", "![](http://x)", "![[Not]]", "`$= dv.x`"):
            self.assertNotEqual(notyaz.etkisiz(s), s, s)
        for s in ("```python\na = 1\n```", "- [ ] Ali: x < 5, [00:05] `kod` 📅 2026-01-01", "[[Ali]] **k**"):
            self.assertEqual(notyaz.etkisiz(s), s)
        self.assertNotIn("dataviewjs", notyaz.etkisiz("> - ~~~ dataviewjs\n> x"))

    def test_uzun_adli_ikinci_not(self):
        self.ayar.obsidian_klasor = os.path.join(self.d, "obs")
        for n in range(3):
            with SESSIZ(io.StringIO()):
                notyaz.yaz(self.kayit(f"k{n}", "uzun " * 60, 1), self.ayar, govde="## Özet\nx")
        self.assertEqual(len(os.listdir(self.ayar.obsidian_klasor)), 3)

    def test_silinen_kisinin_sesi_kayitlarda_da_kalmaz(self):
        k = self.kayit("a", "a", 1)
        yaz_json(os.path.join(k, "konusmacilar.json"), {"merkezler": {"K0": [1], "K1": [2], "K2": [3]},
                                                        "eslesme": {"K0": "Mert", "K2": "Mert"}, "elle": {"K1": "Mert", "K2": "Ali"}})
        self.assertEqual(kisiler.Profiller.kayitlardan_sil("Mert", [k]), 1)
        self.assertEqual(list(oku_json(os.path.join(k, "konusmacilar.json"))["merkezler"]), ["K2"])


class Gorevler(Ortam):
    def test_coz(self):
        g = {s: gorevler.coz(s)[0] for s in ("- [ ] **Mert:** iş", "- [ ] https://x.com/a düzelt", "- [ ] Toplantı 14:00'te",
                                             "- [ ] [05:12] Mert: iş", "- [ ] Mert: iş 📅 2026-12-09 (çıkarım)")}
        self.assertEqual([x["kim"] for x in g.values()], ["Mert", "", "", "Mert", "Mert"])
        self.assertEqual([x["ne"] for x in g.values()][:2], ["iş", "https://x.com/a düzelt"])
        self.assertEqual(g["- [ ] Mert: iş 📅 2026-12-09 (çıkarım)"]["tarih"], "2026-12-09")

    def test_bitir_tarihten_sonra_metin_ve_yildiz(self):
        for s in ("- [ ] Mert: iş 📅 2026-12-09 (çıkarım)", "- [ ] Mert: a*b çarp", "- [ ] Mert: iş\u2028devam"):
            y = os.path.join(self.d, "n.md")
            with open(y, "w", encoding="utf-8", newline="") as f:
                f.write("başlık\r\n" + s + "\r\nson")
            with open(y, encoding="utf-8", newline="") as f:
                g = gorevler.coz(f.read())[0]
            gorevler.bitir({**g, "dosya": y}, dt.date(2026, 12, 27))
            with open(y, encoding="utf-8", newline="") as f:
                self.assertEqual(f.read(), "başlık\r\n" + s.replace("[ ]", "[x]") + " ✅ 2026-12-27\r\nson")

    def test_sonraki_toplantiya_tasinan_iki_kez_gorunmez(self):
        self.kayit("a", "Haftalık", 1, "- [ ] Selin: CSV dışa aktarma 📅 2026-12-15\n- [ ] Burak: göçü yapmak\n- [ ] Ali: yedek")
        self.kayit("b", "Haftalık", 2, "## Geçen toplantıdan\n- Burak: göçü yapmak → **bitti** (pazartesi)\n"
                   "- Selin: CSV dışa aktarma → sürüyor\n\n## Görevler\n- [ ] Selin: CSV dışa aktarma 📅 2026-12-18")
        self.kayit("c", "Başka", 3, "- [ ] Selin: CSV dışa aktarma")
        g = [(x["toplanti"], x["ne"], x["tarih"]) for x in gorevler.topla(self.ayar, kontrol.kayitlar(self.ayar))]
        self.assertEqual(sorted(g, key=str), sorted([("Haftalık", "CSV dışa aktarma", "2026-12-18"), ("Haftalık", "yedek", None),
                                                     ("Başka", "CSV dışa aktarma", None)], key=str))


class Arama(Ortam):
    def test_turkce_ekler(self):
        d = arama.Dizin(self.ayar.kayitlar)
        self.addCleanup(d.db.close)
        for cift in ("kitap/kitabı", "kitabı/kitap", "renk/rengi", "şehir/şehre", "resim/resmi", "ekibi/ekip", "etkinlik/etkinliği",
                     "su/suyu", "bütçeyi/bütçe", "demo/demonun", "ödülleri/ödül", "log/logları", "müşteriye/müşteri"):
            s, m = cift.split("/")
            d.db.execute("DELETE FROM soz")
            d.db.execute("INSERT INTO soz VALUES(?,?,?,?,?)", (arama.normal(m), m, "x", 0, "k"))
            self.assertTrue(d.ilgili(sor.kokler(s)), cift)
            self.assertFalse(d.ilgili(["pencere"]), cift)


class Slayt(unittest.TestCase):
    def test_ayni_sablondaki_slaytlar(self):
        rng = np.random.default_rng(0)
        alg, n = gorsel.DegisimAlgilayici(), 0
        slaytlar = []
        for _ in range(5):
            s = np.full((90, 160), 250, np.float32)
            for y in range(20, 60, 10):  # yalnız yazı satırları değişir
                s[y:y + 4, 12:12 + int(rng.integers(20, 90))] -= rng.uniform(20, 60)
            slaytlar.append(s)
        for s in [*slaytlar, *slaytlar]:  # ikinci tur: geri dönüşte yeni kare yok
            n += sum(alg.bak(s)[0] for _ in range(3))
        self.assertEqual(n, 5)

    def test_kipirdayan_yuzler_kare_yagdirmaz(self):
        rng = np.random.default_rng(1)
        alg, taban = gorsel.DegisimAlgilayici(), np.full((90, 160), 90, np.float32)
        n = 0
        for _ in range(200):
            x = taban.copy()
            x[20:70, 30:130] += rng.uniform(-14, 14, (5, 10)).repeat(10, 0).repeat(10, 1)
            n += alg.bak(x)[0]
        self.assertLessEqual(n, 200 // 15 + 6)
        x[:20] = 0  # kameralar oynarken ekranın duran yerindeki değişiklik beklemez
        self.assertTrue(alg.bak(x)[0])
        slayt = np.full((90, 160), 250, np.float32)
        self.assertTrue(any(alg.bak(slayt)[0] for _ in range(2)))  # hareket bitince slayt hemen alınır


class Modeller(Ortam):
    def test_ag_yoksa_anlasilir_hata(self):
        with mock.patch.object(modeller.urllib.request, "urlopen", side_effect=urllib.error.URLError("getaddrinfo failed")), \
                SESSIZ(io.StringIO()):
            with self.assertRaisesRegex(SystemExit, "İnternet"):
                modeller.indir("https://x/y", os.path.join(self.d, "y"))
        self.assertFalse(os.path.exists(os.path.join(self.d, "y")))


class PanelSaf(Ortam):
    def test_kapatilip_acilinca_hata_gorunur(self):
        k = self.kayit("a", "a", 1)
        os.remove(os.path.join(k, "dokum.json"))
        with open(os.path.join(k, panel.GUNLUK), "w", encoding="utf-8") as f:
            f.write("kayıt: x\nffmpeg bulunamadı\n")
        self.assertIn("ffmpeg bulunamadı", panel.durum_oku(self.ayar)["hata"])

    def test_konusmacilar(self):
        k = self.kayit("a", "a", 1, None, [("K0", "Merhaba arkadaşlar nasılsınız"), ("K1", "İyiyim"), ("K0", "Güzel o zaman")])
        self.assertEqual([x["ham"] for x in panel.konusmacilar(k)], ["K0", "K1"])


class TekKanal(Ortam):
    def test_yuz_yuze_mikrofondan_konusmaci_ayirir(self):
        k = self.kayit("a", "a", 1, yuz_yuze=True)
        kel = [Kelime(0, 1, " Selam.", .9), Kelime(5, 6, " Merhaba.", .9)]
        with mock.patch.dict(os.environ, TUTANAK_AYRIM_ISPARCACIGI="1"), mock.patch.object(ses, "ffmpeg_var", lambda: True), \
                mock.patch.object(ses, "arsivle"), mock.patch.object(ses, "karisim"), \
                mock.patch.object(ses, "parcalar", lambda k: {"ben": [1], "diger": []}), \
                mock.patch.object(ses, "zaman_cizgisi", lambda k, c, l: np.full(160000, .1, "f4") if l else None), \
                mock.patch.object(motor, "whisper_yukle", lambda *a: "m"), mock.patch.object(motor, "dok", lambda *a: kel), \
                mock.patch.object(motor, "ayir", lambda *a: [isle.Parca(0, 3, 0), isle.Parca(4, 8, 1)]), \
                mock.patch.object(motor, "bosluklari_doldur", lambda m, s, b, kel, *a: (kel, 0)), \
                mock.patch.object(motor, "Gommeci", side_effect=RuntimeError), mock.patch.object(arama, "Dizin"), SESSIZ(io.StringIO()):
            isle.isle(k, self.ayar)
        self.assertEqual([i.kim for i in json_oku(k)[1]], ["K0", "K1"])

    def test_ders_notu(self):
        k = self.kayit("a", "Fizik", 1, None, [("K0", "Enerji korunur")], tur="ders", kaynak="ders.mp4")
        istem = notyaz._baglam(k, self.ayar)[0]
        self.assertIn("## Kavramlar", istem)
        self.assertIn("tek kanaldan", istem)
        with SESSIZ(io.StringIO()):
            notyaz.yaz(k, self.ayar, govde="## Özet\nx")
        with open(os.path.join(k, "not.md"), encoding="utf-8") as f:
            self.assertIn("type: ders", f.read())

    def test_toplanti_istemi_degismedi(self):
        istem = notyaz._baglam(self.kayit("a", "x", 1, None, [("K0", "a")]), self.ayar)[0]
        self.assertIn('"Ben" = kaydı alan kişi (mikrofon). K0,', istem)
        self.assertIn("## Kararlar", istem)


@unittest.skipUnless(ses.ffmpeg_var(), "ffmpeg yok")
class Aktar(Ortam):
    def uret(self, ad, *arg):
        y = os.path.join(self.d, ad)
        subprocess.run([ses.FFMPEG, "-v", "error", "-y", *arg, y], check=True)
        return y

    def test_ses_dosyasi(self):
        y = self.uret("Ses kaydı 'a' & b.wav", "-f", "lavfi", "-i", "sine=duration=3")
        with open(y, "rb") as f:
            once = f.read()
        with SESSIZ(io.StringIO()):
            k = aktar.aktar(self.ayar, y, tarih="2026-12-20 14:00", tur="ders")
            cli.k_liste(mock.Mock(sinir=5), self.ayar)
        self.assertTrue(os.path.basename(k).startswith("2026-12-20-1400-ses-kaydi"))
        self.assertEqual(oku_json(os.path.join(k, "kayit.json"))["tur"], "ders")
        self.assertEqual(len(ses.zaman_cizgisi(k, "diger", ses.parcalar(k)["diger"])), 3 * ses.SR)
        self.assertEqual(kontrol.islenmemisler(self.ayar), [k])
        with open(y, "rb") as f:
            self.assertEqual(f.read(), once)

    def test_videodan_kare(self):
        y = self.uret("v.mp4", "-f", "lavfi", "-i", "color=white:s=320x180:d=9:r=5", "-f", "lavfi", "-i",
                      "testsrc=s=320x180:d=9:r=1", "-f", "lavfi", "-i", "sine=duration=18", "-filter_complex",
                      "[1]fps=5,trim=end=0.2,loop=-1:1,trim=end=9,setsar=1[b];[0]setsar=1[a];[a][b]concat=n=2:v=1[v]",
                      "-map", "[v]", "-map", "2:a", "-pix_fmt", "yuv420p")
        with SESSIZ(io.StringIO()):
            k = aktar.aktar(self.ayar, y)
        self.assertEqual(sorted(os.listdir(os.path.join(k, "kareler"))), ["kare-00000.jpg", "kare-00012.jpg"])

    def test_ses_olmayan_dosya(self):
        y = os.path.join(self.d, "x.txt")
        with open(y, "w") as f:
            f.write("merhaba")
        with self.assertRaises(SystemExit):
            aktar.aktar(self.ayar, y)
        self.assertEqual(os.listdir(self.ayar.kayitlar), [])


if __name__ == "__main__":
    unittest.main()
