#pragma once
// Commands on the USB serial port (115200, any terminal or tools/botctl.py):
//   wifi "<name>" "<password>"   save the home network and join it
//   key <bot key>                save the bot-only key for the bridge
//   bridge <url>                 bridge base URL (default http://192.168.1.15:8765)
//   bright <day%> [night%]       panel brightness
//   pin aa:bb:cc:dd:ee:ff        pin the bridge host's hardware address (see net/arp_pin.h)
//   ap [bssid]                   join only this access point (none: any)
//   setup                        open the Marina-setup network now
//   forget                       drop the saved network
//   status                       network, bridge, clock (never prints secrets)
//   T <unix seconds>             set the clock (tools/settime.py)
//   restart
void console_start(void);
