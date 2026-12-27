"""Windows'un o anki varsayılan ses aygıtı (Core Audio, yalnız ctypes).

PortAudio aygıt listesini ilk açılışta dondurur ve bir akış açık kaldıkça yenilemez: kayıt sürerken takılan
kulaklığı ona sorarak görmek mümkün değildir. Bu modül doğrudan Windows'a sorar.
"""
from __future__ import annotations

import ctypes
import os

ORTAM, ILETISIM = 1, 2  # ERole: eMultimedia (sistem varsayılanı), eCommunications (görüşme uygulamaları)
AKIS = {"diger": 0, "ben": 1}  # EDataFlow: eRender, eCapture


class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]


class _ANAHTAR(ctypes.Structure):
    _fields_ = [("g", _GUID), ("n", ctypes.c_uint32)]


class _DEGER(ctypes.Structure):  # PROPVARIANT
    _fields_ = [("tur", ctypes.c_uint16), ("bos", ctypes.c_uint16 * 3), ("p", ctypes.c_void_p), ("q", ctypes.c_void_p)]


def _guid(s: str) -> _GUID:
    import uuid
    return _GUID.from_buffer_copy(uuid.UUID(s).bytes_le)


def _cagir(nesne, sira: int, turler: list, *arg) -> int:
    """COM nesnesinin sanal tablosundaki `sira`. işlevi çağırır; HRESULT döner."""
    tablo = ctypes.cast(nesne, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *turler)(tablo[sira])(nesne, *arg)


def _birak(nesne) -> None:
    if nesne:
        _cagir(nesne, 2, [])


def varsayilan(kanal: str, rol: int = ORTAM) -> tuple[str, str] | None:
    """(değişmez kimlik, görünen ad); aygıt yoksa ("", ""); Windows'a sorulamadıysa None."""
    if os.name != "nt":
        return None
    P, V = ctypes.POINTER, ctypes.c_void_p
    ole = ctypes.windll.ole32
    ole.CoTaskMemFree.argtypes = [V]
    sayici, aygit, depo = V(), V(), V()
    baslatildi = ole.CoInitializeEx(None, 0) >= 0
    try:
        clsid = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
        iid = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
        if ole.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(sayici)) < 0:
            return None
        if _cagir(sayici, 4, [ctypes.c_int, ctypes.c_int, P(V)], AKIS[kanal], rol, ctypes.byref(aygit)) < 0:
            return "", ""
        k = V()
        if _cagir(aygit, 5, [P(V)], ctypes.byref(k)) < 0:
            return None
        kimlik, ad = ctypes.wstring_at(k.value), ""
        ole.CoTaskMemFree(k)
        if _cagir(aygit, 4, [ctypes.c_uint32, P(V)], 0, ctypes.byref(depo)) >= 0:
            anahtar = _ANAHTAR(_guid("A45C254E-DF1C-4EFD-8020-67D146A850E0"), 14)  # PKEY_Device_FriendlyName
            d = _DEGER()
            if _cagir(depo, 5, [P(_ANAHTAR), P(_DEGER)], ctypes.byref(anahtar), ctypes.byref(d)) >= 0:
                if d.tur == 31 and d.p:  # VT_LPWSTR
                    ad = ctypes.wstring_at(d.p)
                ole.PropVariantClear(ctypes.byref(d))
        return kimlik, ad
    except (OSError, ValueError):
        return None
    finally:
        for n in (depo, aygit, sayici):
            _birak(n)
        if baslatildi:
            ole.CoUninitialize()


def ayri_iletisim_cikisi() -> str | None:
    """Görüşme uygulamalarına ayrı bir çıkış seçilmişse adı: ses oraya giderse kayıt onu duymaz."""
    a, b = varsayilan("diger"), varsayilan("diger", ILETISIM)
    return (b[1] or b[0]) if a and b and b[0] and a[0] != b[0] else None
