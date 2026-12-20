#!/usr/bin/env python3
"""Set the watch's clock from this Mac over USB.

Usage: python3 tools/settime.py [/dev/cu.usbmodemXXXX]
Needs pyserial (the ESP-IDF Python environment has it).
"""
import glob
import sys
import time

import serial

port = sys.argv[1] if len(sys.argv) > 1 else (glob.glob("/dev/cu.usbmodem*") or [None])[0]
if not port:
    sys.exit("watch not found: no /dev/cu.usbmodem* port")

s = serial.Serial()
s.port = port
s.baudrate = 115200
s.dtr = False   # keep DTR/RTS low so opening the port doesn't reset the chip
s.rts = False
s.timeout = 1
s.open()
s.write(f"T {int(time.time())}\n".encode())
s.flush()
time.sleep(0.5)
print(s.read(4096).decode(errors="replace").strip() or "sent")
s.close()
