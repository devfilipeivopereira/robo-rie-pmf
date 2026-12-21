import ctypes
CF_UNICODETEXT=13
ctypes.windll.user32.OpenClipboard(0)
h=ctypes.windll.user32.GetClipboardData(CF_UNICODETEXT)
ctypes.windll.user32.GlobalLock.restype=ctypes.c_wchar_p
txt=ctypes.windll.user32.GlobalLock(h)
ctypes.windll.user32.GlobalUnlock(h)
ctypes.windll.user32.CloseClipboard()
open("teste_pessoal.py","w",encoding="utf-8").write(txt or "")
print("OK: teste_pessoal.py atualizado.")
