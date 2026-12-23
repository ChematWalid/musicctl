"""Starts a program with a window, and takes pictures of the screen."""

import subprocess
import sys
import time

program = subprocess.Popen(sys.argv[1:])
time.sleep(8)
print("runs:", program.poll() is None, program.poll())
shot = (
    "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
    "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;"
    "$p=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
    "[System.Drawing.Graphics]::FromImage($p).CopyFromScreen(0,0,0,0,$p.Size);$p.Save('window.png');\"$b\""
)
print(subprocess.run(["powershell", "-NoProfile", "-Command", shot], capture_output=True, text=True))
program.kill()
