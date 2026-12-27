"""Dış programlar: yalnız PATH'ten bulunur, zaman aşımında bütün süreç ağacı kapanır."""
from __future__ import annotations

import os
import signal
import subprocess

_PENCERESIZ = 0x08000000 if os.name == "nt" else 0


def bul(ad: str) -> str | None:
    """Programın tam yolu. Windows'un tersine çalışılan klasöre bakmaz: indirilenler klasöründeki sahte bir
    ffmpeg.exe / claude.cmd, `tutanak` orada çalıştırıldı diye gerçeğinin yerine geçmesin."""
    uzantilar = [""]
    if os.name == "nt" and not os.path.splitext(ad)[1]:
        uzantilar = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(os.pathsep)
    klasorler = [""] if os.path.dirname(ad) else [
        d.strip('"') for d in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(d.strip('"'))]
    for d in klasorler:
        for u in uzantilar:
            yol = os.path.join(d, ad + u)
            if os.path.isfile(yol) and os.access(yol, os.X_OK):
                return yol
    return None


def sistem(ad: str) -> str:
    """System32'deki aracın tam yolu (ör. powershell)."""
    kok = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    return os.path.join(kok, *(("WindowsPowerShell", "v1.0") if ad == "powershell" else ()), ad + ".exe")


def _is_nesnesi(p: subprocess.Popen):
    """Süreci ve torunlarını kapsayan Windows işi; kapanınca (Tutanak ölse de) hepsi ölür. Olmazsa None."""
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32")
    k.CreateJobObjectW.restype = w.HANDLE
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    k.CloseHandle.argtypes = [w.HANDLE]
    h = k.CreateJobObjectW(None, None)
    if not h:
        return None
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION: 64 bitte 144, 32 bitte 112 bayt; LimitFlags 16. baytta
    bilgi = ctypes.create_string_buffer(144 if ctypes.sizeof(ctypes.c_void_p) == 8 else 112)
    ctypes.c_uint32.from_buffer(bilgi, 16).value = 0x2000  # KILL_ON_JOB_CLOSE
    if k.SetInformationJobObject(h, 9, bilgi, len(bilgi)) and k.AssignProcessToJobObject(h, int(p._handle)):
        return lambda: k.CloseHandle(h)
    k.CloseHandle(h)
    return None


def kostur(komut: list[str], girdi: str, sure: float, cwd: str) -> subprocess.CompletedProcess:
    """subprocess.run gibi, ama süre dolunca (ya da Ctrl+C) torunlar da kapanır.

    `claude.CMD` bir cmd.exe'dir: subprocess.run yalnız onu öldürür, asıl claude çalışmayı ve boruyu tutmayı
    sürdürür (ölçüm: 3 sn'lik sınır 21 sn'de döndü).
    """
    p = subprocess.Popen(komut, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace", cwd=cwd, creationflags=_PENCERESIZ,
                         start_new_session=os.name != "nt")
    kapat = _is_nesnesi(p) if os.name == "nt" else None
    try:
        cikti, hata = p.communicate(girdi, timeout=sure)
    except BaseException:
        if os.name != "nt":
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        p.kill()
        raise
    finally:
        if kapat:
            kapat()
    return subprocess.CompletedProcess(komut, p.returncode, cikti, hata)
