"""Kaydedici, arşiv ve komut satırı testleri: ses sürücüsü sahte, donanım gerekmez."""
import argparse
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
import wave
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tutanak import cli, kaydedici, kontrol, nobet, notyaz, ses  # noqa: E402
from tutanak.ayar import Ayar  # noqa: E402


class SahteAkis:
    def __init__(self, geri):
        self.geri, self.acik = geri, False

    def start_stream(self):
        self.acik = True

    def stop_stream(self):
        self.acik = False

    def close(self):
        self.acik = False

    def is_active(self):
        return self.acik


class SahteSurucu:
    """pyaudiowpatch yerine geçer; `cihaz` o anki varsayılanlar, `bozuk` açılamayan cihazlar."""
    paInt16, paContinue, paComplete = 8, 0, 1

    def __init__(self):
        self.cihaz = {"diger": "Hoparlör", "ben": "Mikrofon"}
        self.bozuk = set()
        self.acik_ornek = 0
        surucu = self

        class PyAudio:
            def __init__(self):
                if not surucu.acik_ornek:  # gerçek PortAudio gibi: liste yalnız hiçbir örnek açık değilken yenilenir
                    surucu.liste = dict(surucu.cihaz)
                surucu.acik_ornek += 1

            def _bilgi(self, kanal):
                if not surucu.liste[kanal]:
                    raise OSError("cihaz yok")
                return {"name": surucu.liste[kanal], "index": surucu.liste[kanal], "defaultSampleRate": 16000.0, "maxInputChannels": 1}

            def get_default_wasapi_loopback(self):
                return self._bilgi("diger")

            def get_default_input_device_info(self):
                return self._bilgi("ben")

            def open(self, stream_callback=None, input_device_index=None, **_):
                if input_device_index in surucu.bozuk:
                    raise OSError("açılamıyor")
                return SahteAkis(stream_callback)

            def terminate(self):
                surucu.acik_ornek -= 1

        self.PyAudio = PyAudio


class Kaydedici(unittest.TestCase):
    def setUp(self):
        self.surucu = SahteSurucu()
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        for y in (mock.patch.dict(sys.modules, {"pyaudiowpatch": self.surucu}),
                  mock.patch.object(kaydedici, "yukle", lambda: Ayar()),
                  mock.patch.object(kaydedici.cihaz, "varsayilan", lambda k: (self.surucu.cihaz[k],) * 2)):
            y.start()
            self.addCleanup(y.stop)
        self.k = kaydedici.Kayit(self.d)
        self.addCleanup(self.k._log.close)
        self.an = 0.0
        self.k.sn = lambda: self.an

    def izle(self):
        """Cihaz izleyicinin tek turu."""
        self.k.dur = mock.Mock()
        self.k.dur.wait.side_effect = [False, True]
        self.k.cihaz_izleyici()

    def ses_ver(self, kanal, sn):
        n = int(sn * 16000)
        self.an += sn
        self.k.izler[kanal].s.geri(np.full(n, 1000, "<i2").tobytes(), n, None, 0)

    def parcalar(self):
        with open(os.path.join(self.d, "parcalar.jsonl"), encoding="utf-8") as f:
            return [json.loads(s) for s in f]

    def test_kulaklik_takilinca_gecer(self):
        self.k.yeniden_kur()
        self.ses_ver("diger", 5)
        self.surucu.cihaz["diger"] = "Kulaklık"
        self.izle()
        self.ses_ver("diger", 5)
        for iz in self.k.izler.values():
            iz.kapat()
        p = [x for x in self.parcalar() if x["kanal"] == "diger"]
        self.assertEqual([x["cihaz"] for x in p], ["Hoparlör", "Kulaklık"])
        self.assertEqual([x["bas"] for x in p], [0, 5])
        self.assertEqual(ses.ham_uzunluk(self.d, p), 10 * 16000)
        self.assertEqual(self.surucu.acik_ornek, 0)  # sürücü örneği sızmaz

    def test_acilamayan_cihaz_digerini_bolmez_ve_yeniden_denenir(self):
        self.k.yeniden_kur()
        self.ses_ver("diger", 2)
        self.surucu.cihaz["diger"] = "Bozuk"
        self.surucu.bozuk = {"Bozuk"}
        self.izle()
        self.assertNotIn("diger", self.k.izler)
        ben = self.k.izler["ben"]
        self.izle()
        self.assertIs(self.k.izler["ben"], ben)  # her denemede sağlam kanal kapatılıp açılmıyor
        self.surucu.bozuk = set()
        self.izle()
        self.assertEqual(self.k.izler["diger"].cihaz["name"], "Bozuk")
        for iz in self.k.izler.values():
            iz.kapat()
        self.assertEqual(self.surucu.acik_ornek, 0)
        self.assertEqual(sorted(os.listdir(os.path.join(self.d, "ses"))),
                         sorted(os.path.basename(x["dosya"]) for x in self.parcalar()))

    def test_kulaklik_cikarilinca_iki_kanal_da_geri_gelir(self):
        self.surucu.cihaz = {"diger": "Kulaklık", "ben": "Kulaklık mikrofonu"}
        self.k.yeniden_kur()
        for iz in self.k.izler.values():
            iz.s.acik = False
        self.surucu.cihaz = {"diger": "Hoparlör", "ben": "Mikrofon"}
        self.izle()
        self.assertEqual({k: iz.cihaz["name"] for k, iz in self.k.izler.items()}, self.surucu.cihaz)
        self.assertTrue(all(iz.s.is_active() for iz in self.k.izler.values()))
        for iz in self.k.izler.values():
            iz.kapat()

    def test_surekli_kopan_aygit_saglam_kanali_surekli_bolmez(self):
        self.k.yeniden_kur()
        ben = self.k.izler["ben"]
        self.an = 5
        self.k.izler["diger"].s.acik = False
        self.izle()
        self.assertIs(self.k.izler["ben"], ben)

    def test_kopan_loopback_yeniden_acilir(self):
        self.k.yeniden_kur()
        self.an = 20
        self.k.izler["diger"].s.acik = False
        self.izle()
        self.assertTrue(self.k.izler["diger"].s.is_active())
        self.assertEqual(self.k.izler["diger"].sira, 1)
        for iz in self.k.izler.values():
            iz.kapat()

    def test_yavas_acilan_akis_eski_sesi_ezmez(self):
        self.k.ses_ac("ben")
        self.ses_ver("ben", 5)
        eski, ilk_ac = self.k.izler["ben"], kaydedici.Iz.ac

        def yavas_ac(iz):  # yeni akış açılırken 1 sn geçer; eskisi kaydetmeyi sürdürür
            n = 16000
            self.an += 1
            eski.s.geri(np.full(n, 1000, "<i2").tobytes(), n, None, 0)
            ilk_ac(iz)

        with mock.patch.object(kaydedici.Iz, "ac", yavas_ac):
            self.k.ses_ac("ben")
        self.ses_ver("ben", 4)
        self.k.izler["ben"].kapat()
        tam = np.zeros(10 * 16000, "<i2")
        for p in self.parcalar():
            with wave.open(os.path.join(self.d, p["dosya"])) as w:
                x = np.frombuffer(w.readframes(w.getnframes()), "<i2")
            b = int(round(p["bas"] * 16000))
            tam[b:b + len(x)] = x
        self.assertEqual(int((tam == 0).sum()), 0)

    def test_uzun_bosluk_parca_parca_dolar(self):
        self.k.ses_ac("diger")
        iz = self.k.izler["diger"]
        gercek, boylar = iz.w.writeframes, []
        iz.w.writeframes = lambda b: (boylar.append(len(b)), gercek(b))
        self.an = 600.0
        iz.kapat()
        self.assertLessEqual(max(boylar), 16000 * 2)
        self.assertEqual(ses.ham_uzunluk(self.d, self.parcalar()), 600 * 16000)


@unittest.skipUnless(ses.ffmpeg_var(), "ffmpeg yok")
class Arsiv(unittest.TestCase):
    def test_yarim_arsiv_ham_sesi_sildirmez(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "ses"))
            ham = os.path.join(d, "ses", "ben-000.wav")
            with wave.open(ham, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes((np.random.default_rng(0).normal(0, 3000, 16000 * 30)).astype("<i2").tobytes())
            liste = [{"kanal": "ben", "dosya": "ses/ben-000.wav", "bas": 0.0}]
            flac = os.path.join(d, "ben-16k.flac")
            ses.arsivle(d, "ben", ses.zaman_cizgisi(d, "ben", liste), liste, ham_sil=False)
            with open(flac, "rb") as f:
                b = f.read()
            with open(flac, "wb") as f:  # önceki işleme arşiv yazarken kesilmiş
                f.write(b[:len(b) // 3])
            x = ses.zaman_cizgisi(d, "ben", liste)
            self.assertEqual(len(x), 30 * 16000)
            ses.arsivle(d, "ben", x, liste, ham_sil=True)
            self.assertFalse(os.path.exists(ham))
            self.assertEqual(len(ses.oku_16k(flac)), 30 * 16000)


class Komutlar(unittest.TestCase):
    def kos(self, *arg):
        cagri = []
        yama = [mock.patch.object(cli, "yukle", lambda: Ayar(not_motoru="claude-cli")),
                mock.patch.object(kontrol, "baslat", lambda a, ad, ks, k, *ek: cagri.append(("baslat", ad, ks, *(x for x in ek if x)))),
                mock.patch.object(kontrol, "durdur", lambda a: "K"),
                mock.patch.object(cli, "k_isle", lambda a, y: cagri.append(("isle", a.not_)))]
        with contextlib.ExitStack() as s, contextlib.redirect_stdout(io.StringIO()):
            for y in yama:
                s.enter_context(y)
            cli.main(list(arg))
        return cagri

    def test_baslat_konu(self):
        self.assertEqual(self.kos("baslat", "HSD haftalık")[0][1], "HSD haftalık")
        self.assertEqual(self.kos("baslat", "HSD", "haftalık", "--kisiler", "A,B")[0], ("baslat", "HSD haftalık", ["A", "B"]))
        self.assertEqual(self.kos("baslat", "--ad", "eski")[0][1], "eski")
        self.assertEqual(self.kos("baslat")[0][1], "toplanti")
        self.assertEqual(self.kos("baslat", "Fizik", "--yuz-yuze", "--ders")[0], ("baslat", "Fizik", [], True, "ders"))

    def test_durdur_varsayilan_not_yazar(self):
        self.assertEqual(self.kos("durdur"), [("isle", True)])
        self.assertEqual(self.kos("durdur", "--not"), [("isle", True)])
        self.assertEqual(self.kos("durdur", "--isle"), [("isle", False)])
        self.assertEqual(self.kos("durdur", "--yalniz"), [])

    def test_ayni_dakikada_ikinci_kayit_ayri_klasor(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = kontrol.yeni_klasor(d, "x"), kontrol.yeni_klasor(d, "x")
            self.assertNotEqual(a, b)

    def test_not_hatasi_dokumu_bosa_cikarmaz(self):
        from tutanak import goster, isle
        a = argparse.Namespace(klasor="K", kisi=None, model=None, cpu=False, ham_sakla=False, not_=True, ac=False)
        cikti = io.StringIO()
        with mock.patch.object(kontrol, "sec", lambda *_: "K"), mock.patch.object(isle, "isle", lambda *_, **__: {}), \
                mock.patch.object(goster, "olustur", lambda k: "izle.html"), \
                mock.patch.object(notyaz, "yaz", side_effect=RuntimeError("kota")), contextlib.redirect_stdout(cikti):
            with self.assertRaises(SystemExit):
                cli.k_isle(a, Ayar())
        self.assertIn("Döküm hazır", cikti.getvalue())


class Dur(Exception):
    pass


class Nobetci(unittest.TestCase):
    def kos(self, mikrofon, aktifler, baslat=None):
        """mikrofon: her turda kullanan uygulama listesi; aktifler: her turda süren kayıt."""
        olay = []
        sahte = types.SimpleNamespace(
            aktif=mock.Mock(side_effect=aktifler),
            baslat=mock.Mock(side_effect=baslat or (lambda *a: "BIZIM")),
            durdur=mock.Mock(side_effect=lambda a: olay.append("durdur") or "BIZIM"))
        import tutanak
        with mock.patch.object(nobet, "mikrofonu_kullananlar", mock.Mock(side_effect=mikrofon)), \
                mock.patch.object(nobet, "bildir", lambda b, m: olay.append(b)), \
                mock.patch.object(tutanak, "kontrol", sahte), \
                mock.patch.object(nobet.time, "sleep", mock.Mock(side_effect=[None] * (len(mikrofon) - 1) + [Dur])), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(Dur):
                nobet.calistir(Ayar(), True, False, aralik=15)
        return olay

    def test_baslatma_hatasi_nobeti_oldurmez(self):
        olay = self.kos([["zoom.exe"], ["zoom.exe"]], [None, None], baslat=SystemExit("aygıt yok"))
        self.assertEqual(olay, ["Tutanak: kayıt BAŞLAMADI"])

    def test_kendi_kaydini_durdurur(self):
        a = {"klasor": "BIZIM"}
        self.assertIn("durdur", self.kos([["zoom.exe"], [], [], []], [None, a, a, a]))

    def test_elle_baslatilan_kayda_dokunmaz(self):
        # Nöbetçinin kaydı elle durdurulup yerine başka bir kayıt başlatılmış.
        b = {"klasor": "ELLE"}
        self.assertNotIn("durdur", self.kos([["zoom.exe"], [], [], []], [None, b, b, b]))


class NotYazimi(unittest.TestCase):
    def test_tirnakli_ad_frontmatteri_bozmaz(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "dokum.md"), "w", encoding="utf-8") as f:
                f.write("x")
            with open(os.path.join(d, "kayit.json"), "w", encoding="utf-8") as f:
                json.dump({"ad": 'Plan "B"', "baslangic": 1_700_000_000}, f)
            with mock.patch.object(notyaz, "claude_cli", lambda *a: "## Özet\n- x"), \
                    contextlib.redirect_stdout(io.StringIO()):
                y = notyaz.yaz(d, Ayar(not_motoru="claude-cli"))
            with open(y["not"], encoding="utf-8") as f:
                baslik = f.read().splitlines()[1]
            self.assertTrue(json.loads(baslik.split(": ", 1)[1]).endswith('Plan "B"'))


class AramaKim(unittest.TestCase):
    def test_turkce_kisi_filtresi(self):
        from tutanak.arama import sade
        self.assertEqual(len({sade(a) for a in ("İrem", "irem", "IREM", "İREM", "ırem")}), 1)
        self.assertEqual(sade("GÜRAY"), sade("güray"))


if __name__ == "__main__":
    unittest.main()
