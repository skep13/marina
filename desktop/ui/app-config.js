// Which character this build of the app is. Another build
// (desktop/build-mac.sh with APP_VARIANT) replaces this file with its own.
// sessions: the prefix of this app's chat IDs. A build with its own prefix
// lists only its own chats; Marina lists everything except other builds'
// ("app-" prefixed) chats.
window.APP = { name: 'Marina', sessions: 'marina-' };
