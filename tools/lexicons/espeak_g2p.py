"""eSpeak NG phonemes for building lexicons offline (never at run time). Uses the espeakng-loader package."""
import ctypes, re
import espeakng_loader as L

_lib = ctypes.cdll.LoadLibrary(L.get_library_path())
_lib.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
_lib.espeak_Initialize(0x02, 0, L.get_data_path().encode(), 0)
_lib.espeak_TextToPhonemes.restype = ctypes.c_char_p
_lib.espeak_TextToPhonemes.argtypes = [ctypes.POINTER(ctypes.c_char_p), ctypes.c_int, ctypes.c_int]


def voice(name):
    _lib.espeak_SetVoiceByName(name.encode())


def ipa(text):
    """IPA with a space between phonemes and the stress mark before the stressed vowel"""
    b = ctypes.c_char_p(text.encode()); p = ctypes.pointer(b); out = []
    while p.contents.value:
        r = _lib.espeak_TextToPhonemes(p, 1, 0x02 | (ord(" ") << 8))
        if r: out.append(r.decode())
    return " ".join(out)
