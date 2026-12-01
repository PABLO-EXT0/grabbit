# Phase 4: Native messaging bridge + IPC
**Goal:** Click "Download" in the extension → job appears in the app.

## Tasks
- `host/host.py`: native messaging host (4-byte length-prefixed JSON on stdin/stdout). Messages: `ping`, `add` {url, headers, cookies, referer, user_agent, title, kind}. Replies `{ok, id|error}`
- Local IPC from host to the running app: unix domain socket in `$XDG_RUNTIME_DIR/grabbit.sock` (mode 0600) with a simple JSON protocol. If the app isn't running: host starts it (`python -m grabbit.app --background`) and retries
- App side: `app/ipc_server.py` listening on that socket, calling `AppService.add_download`
- Extension: `bridge.js` uses `chrome.runtime.sendNativeMessage` (host name `com.grabbit.host`); popup + floating button call it; show success/error toast
- Install script `scripts/install_host.sh`: writes native messaging manifest to the right dirs for Chrome, Chromium, Brave, Firefox on Linux (with `allowed_origins` / extension ID, documented how to get it), makes host executable
- Security: reject messages not from the host's allowed origins; sanitize filenames; never execute received strings

## Acceptance
```
make test   # includes host protocol tests (framing, add, app-not-running path) and IPC server tests
scripts/install_host.sh && echo '{"type":"ping"}' | <framed> | python host/host.py   # returns ok
# manual (record in handoff): click Download in extension → row appears in the GUI and completes
```

## Out of scope
HLS/DASH (Phase 5).
