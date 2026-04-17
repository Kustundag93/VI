' VI reports HTTP server — konsol penceresi açmadan sessizce başlatır.
' Windows Startup klasörüne kopyala: kullanıcı girişinde otomatik çalışır.

Set WshShell = CreateObject("WScript.Shell")
' pythonw.exe = konsolsuz Python. 0 = pencere yok, False = bekleme
WshShell.Run """C:\Users\Kaan\Desktop\VI\.venv\Scripts\pythonw.exe"" ""C:\Users\Kaan\Desktop\VI\scripts\serve_reports.py""", 0, False
Set WshShell = Nothing
