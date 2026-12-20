#pragma once

// The setup page on the bot's own "Marina-setup" network: a DNS server that
// answers every name with the bot (so phones pop the page up by themselves)
// and a small web form for the home Wi-Fi, the bot key and the bridge URL.
void portal_start(void);
void portal_stop(void);
