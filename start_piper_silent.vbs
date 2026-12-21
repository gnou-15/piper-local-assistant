Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Coding\Local Agent Scripts"
WshShell.Run "pythonw.exe piper_voice.py", 0, False