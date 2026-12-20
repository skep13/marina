#!/usr/bin/env python3
"""Stream the watch's serial log to stdout, line by line, without resetting it."""
import glob, sys, time
import serial
secs = float(sys.argv[1]) if len(sys.argv) > 1 else 600
p = glob.glob('/dev/cu.usbmodem*')[0]
s = serial.Serial(); s.port = p; s.baudrate = 115200; s.dtr = False; s.rts = False; s.timeout = 0.5
s.open()
end = time.time() + secs
while time.time() < end:
    line = s.readline()
    if line:
        print(time.strftime('%H:%M:%S'), line.decode(errors='replace').rstrip(), flush=True)
