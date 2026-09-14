# Private ChatGPT Connection

Folio's MCP bridge exposes paper-scoped context and version-checked edits, not
a shell or general filesystem access. ChatGPT stays in its own browser tab.
Keep the editor on loopback; never publicly tunnel its HTTP ports.

## Your Tunnel

1. In [tunnel settings](https://platform.openai.com/settings/organization/tunnels),
   create your own tunnel and associate your ChatGPT workspace. Creation needs
   Tunnels Read + Manage; runtime needs Read + Use. Developer-mode access is separate.
2. Download the official `tunnel-client` for your OS/architecture from the
   [latest release](https://github.com/openai/tunnel-client/releases/latest).
   Verify the release checksum, extract it, and put the executable on PATH or
   set `FOLIO_TUNNEL_CLIENT` to its path. No binary or credentials are bundled.
3. Create a runtime key with only the necessary tunnel permissions. Never share
   it, commit it, or put it in a ChatGPT message.
4. Keep Folio running. Start **Connect ChatGPT.command** or run
   `.venv/bin/python scripts/connect_chatgpt.py`. Enter your tunnel ID and the
   runtime key at the hidden prompt. The key is not saved by Folio.
5. In [ChatGPT Plugins](https://chatgpt.com/plugins), create a developer-mode app,
   choose **Tunnel**, and select yours. Use **No Auth** for this bridge: it has no
   separate OAuth server; access is controlled by your private tunnel and Folio.
6. Keep the tunnel running, add Folio to a conversation, and test a read-only
   title request before edits.

[Official tunnel setup and troubleshooting](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels).
Availability and permissions vary by account. Do not purchase services as part
of setup unless you independently choose to; Folio cannot guarantee tunnel pricing.

## Local Checks

Setup installs the optional MCP dependency. If you used manual setup instead:

```sh
.venv/bin/python -m pip install -r requirements-connector.txt
```

The bridge enables the initial paper when started. Enable additional papers
individually from their ChatGPT panel. Stop the connector terminal with Ctrl-C
or disable paper access to block new requests. Keys remain process-local, but
your OS and tunnel client are trusted components; do not run this on a shared
untrusted host.

For non-default editor ports, pass the same `FOLIO_API_PORT` to this command.
If creation fails, confirm Folio is running, the tunnel is healthy and polling,
and you selected the matching workspace. A tool timestamp only confirms a tool
request arrived; it does not verify which account is signed into your browser.

No private tunnel can be reused as a public plugin distribution. This ZIP is
shared source for separate personal installations, not a shared hosted service.
