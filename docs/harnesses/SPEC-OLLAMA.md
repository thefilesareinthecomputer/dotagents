# SPEC-OLLAMA.md - Ollama on a station

How this station runs Ollama: the loopback rule, and an optional way for a second machine you own to run inference on this one's models.
Every name, address and port below is a placeholder. The real values live only in each machine's own config files.

## The rule

Ollama's HTTP API has no authentication. Anything that can reach its port can run, pull, push, create and delete models.

- Ollama listens on `127.0.0.1:11434` only. `OLLAMA_HOST` is never `0.0.0.0` or a LAN or public address, and the app's "expose to network" setting stays off.
- Nothing binds, forwards or proxies Ollama's port to another address, except the one forward described below.
- `ollama_exposure_check.py` (a SessionStart hook in [`SPEC-CLAUDE-CODE.md`](SPEC-CLAUDE-CODE.md)) reports any listener beyond loopback.

The common failure this rule prevents: Ollama is published with `OLLAMA_HOST=0.0.0.0`, a Docker port mapping or a router port-forward. Internet scanners find those servers within days, and the API's model-management endpoints have had file-write bugs.

## Remote inference from a second machine (optional)

One machine (the **host**) holds the large models. Another machine you own (the **client**) sends model calls to it.
The design puts nothing on the network but SSH, which takes keys only and works for one account:

```
client app -> client 127.0.0.1:<client port>
           -> SSH local forward, key-only, one account
           -> host 127.0.0.1:<gate port>   ollama_gate.py: inference only
           -> host 127.0.0.1:11434         Ollama
```

| Layer | What it stops |
|---|---|
| SSH key, no password, one account | anyone without the client's key |
| `from=` on the key and `AllowUsers <account>@<client address>` | the key used from another address on the LAN (spoofable on the LAN, so this is a second layer, not the main one) |
| `restrict`, a forced command, `PermitTTY no` | a shell or command on the host |
| `permitopen` and `PermitOpen` set to the gate's port | the key reaching any other port on the host |
| `ollama_gate.py` | pull, push, create, copy, delete, blob uploads, cloud models, and browser pages on either machine |
| `ollama_tunnel.py on` asks for the key's passphrase every time | an agent or script on the client opening the tunnel on its own |
| Ollama on loopback | everything else on the network |

What this design does not stop:
- While the tunnel is on, any program on the client can run inference on the host's local models.
- That includes setting `keep_alive` (keeping a model loaded, or unloading the host's loaded models) and a large `num_ctx`.
- The host's memory is not checked before a remote load.
- A program on the client could republish the forward to the client's own network. The host-side limits still confine it to the gate, but anyone on that network could then reach the gate.

Turn the tunnel off when it is not in use.

Rejected alternatives:
- Binding Ollama to the LAN with a firewall allowlist. Ollama itself becomes network-facing.
- A VPN overlay. It adds a third-party service and account for a single-LAN need.
- An off-the-shelf reverse proxy as the gate. It adds a dependency, and its admin API would need locking down. The gate is one standard-library Python file.

### Host setup

1. **Ollama on loopback.**
   - `lsof -nP -iTCP:11434 -sTCP:LISTEN` shows only `127.0.0.1` or `[::1]`.
   - `OLLAMA_HOST` is unset or loopback.
2. **A dedicated Standard (non-admin) account for the tunnel.**
   - Give it a long random password and keep no copy.
   - Leave its shell as a normal login shell such as `/bin/zsh`. macOS's PAM account check refuses every login, SSH included, for an account whose shell is not a valid login shell, so `/usr/bin/false` breaks the tunnel. The sshd `ForceCommand` and the key's `command=` already stop any shell or command over SSH.
3. **Remote Login** (System Settings > General > Sharing):
   - Allow only `<account>`. Remove "Administrators".
   - Turn off "Allow full disk access for remote users".
4. **sshd limits**, in a drop-in that is read before the macOS defaults, `/etc/ssh/sshd_config.d/050-<account>.conf`:

   ```
   PasswordAuthentication no
   KbdInteractiveAuthentication no
   AllowUsers <account>@<client address>

   Match User <account>
       AuthenticationMethods publickey
       AllowTcpForwarding local
       PermitOpen 127.0.0.1:<gate port>
       PermitTTY no
       X11Forwarding no
       AllowAgentForwarding no
       AllowStreamLocalForwarding no
       PermitTunnel no
       GatewayPorts no
       ForceCommand /usr/bin/false
   ```

   - In the OpenSSH that macOS ships (tested 2026-12), a `Match` block in an included file ends at that file's end, so the defaults read after it stay global. This was tested with `sshd -T` against a scratch copy of the config. Check it on yours the same way.
   - Check with `sudo sshd -t`, then `sudo sshd -T -C user=<account>,addr=<client address>,host=client`. Run the second command again for your own account and confirm its values are unchanged.
5. **The client's key**, one line in `/Users/<account>/.ssh/authorized_keys` (folder mode 0700, file mode 0600, both owned by the account):

   ```
   from="<client address>",restrict,port-forwarding,permitopen="127.0.0.1:<gate port>",command="/usr/bin/false" ssh-ed25519 <public key> <comment>
   ```

6. **The gate**, run by launchd in your own account (next section).
7. Keep the macOS firewall on, with "Block all incoming connections" off, because that setting blocks SSH.

### The gate: `ollama_gate.py`

[`ollama_gate.py`](../../.ollama/sources/ollama_gate.py) listens on `127.0.0.1:<gate port>` and forwards only:
- `POST /api/chat` and `POST /api/embed`;
- `GET /api/tags`, `GET /api/ps` and `GET /api/version`.

Everything else gets a 403 that names what is allowed.
- It passes a model only when the name matches exactly how Ollama's `/api/tags` lists a local model. Ollama accepts names loosely (other case, spaces, registry prefixes), so anything looser could reach a model the check never saw. It refuses:
  - cloud names (`:cloud`, `-cloud`);
  - remote aliases (`remote_host` in the listing);
  - unknown names;
  - any request while the listing cannot be read.
- It refuses a JSON body whose keys differ only in case. Ollama's Go decoder ignores case, so `{"model": "a", "Model": "b"}` would run `b` after the gate checked `a`.
- It refuses any request with an `Origin` or `Sec-Fetch-*` header or a non-loopback `Host`, so a browser page on either machine cannot use it.
- It runs at most 8 requests at once and answers more with a 503.
- A client must send its headers and body within 30 seconds, or it is cut off.
- Replies stream through unbuffered.
- It writes one stderr line per request (method, path, status, model), with control characters escaped, and never the content.

The allowed set is exactly what the client harness calls. Widen it only when a client needs another endpoint, and never to the model-management ones.

Install it from a reviewed copy, not the live repo, so a pull does not change what launchd runs:

```
mkdir -p ~/.local/share/ollama-gate
cp ~/.agents/.ollama/sources/ollama_gate.py ~/.local/share/ollama-gate/
```

The launchd agent goes in `~/Library/LaunchAgents/local.ollama-gate.plist`. Write out your home path, because launchd does not expand `~`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.ollama-gate</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>-I</string>
    <string><home>/.local/share/ollama-gate/ollama_gate.py</string>
    <string>--listen</string>
    <string><gate port></string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ProcessType</key><string>Background</string>
  <key>StandardErrorPath</key><string><home>/Library/Logs/ollama-gate.log</string>
</dict>
</plist>
```

| Action | Command |
|---|---|
| Start | `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.ollama-gate.plist` |
| Check it runs | `lsof -nP -iTCP:<gate port> -sTCP:LISTEN` |
| Read the log | `tail ~/Library/Logs/ollama-gate.log` |
| Stop | `launchctl bootout gui/$(id -u)/local.ollama-gate` |

The log grows by one short line per request. Have macOS rotate it at 1 MB, keeping 3 copies, by adding one root-owned file, `/etc/newsyslog.d/ollama-gate.conf`:

```
<home>/Library/Logs/ollama-gate.log  <user>:staff  640  3  1024  *  N
```

An update repeats the `cp`, then runs `launchctl kickstart -k gui/$(id -u)/local.ollama-gate`.

### Client setup

1. **Key.** Run `ssh-keygen -t ed25519 -f ~/.ssh/<key file> -C <comment>` with a passphrase. Do not save the passphrase in the Keychain or an agent: typing it is what turns the tunnel on. Copy the `.pub` file to the host's key line. The private key never leaves the client.
2. **Fixed address.** Reserve the client's address on the router. On the client's Wi-Fi network, set Private Wi-Fi Address to Fixed or Off, not Rotating.
3. **SSH config.** Add this entry to `~/.ssh/config`, above any `Host *` block:

   ```
   Host <host alias>
     HostName <host address>
     User <account>
     IdentityFile ~/.ssh/<key file>
     IdentitiesOnly yes
     IdentityAgent none
     UseKeychain no
     AddKeysToAgent no
     StrictHostKeyChecking yes
     HostKeyAlgorithms ssh-ed25519
     LocalForward 127.0.0.1:<client port> 127.0.0.1:<gate port>
     ExitOnForwardFailure yes
   ```

   Confirm that no `Host *` block sets `ForwardAgent yes`.
4. **First connection.** Before accepting the host key, compare its fingerprint with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` run on the host.
5. **The on/off switch**, [`ollama_tunnel.py`](../../.ollama/sources/ollama_tunnel.py):

   ```
   mkdir -p ~/.local/bin ~/.config/ollama-tunnel
   cp ~/.agents/.ollama/sources/ollama_tunnel.py ~/.local/bin/ollama-tunnel
   echo '<host alias>' > ~/.config/ollama-tunnel/host
   ```

   | Command | Does |
   |---|---|
   | `ollama-tunnel on` | asks for the key's passphrase, then opens the tunnel in the background |
   | `ollama-tunnel off` | closes it, and returns once the tunnel's ssh has exited and freed the local port |
   | `ollama-tunnel status` | prints `on` (exit 0) or `off` (exit 1) |

   - `on` needs a terminal, and it ignores the Keychain and any ssh-agent, so an agent or script cannot open the tunnel without you.
   - `on` and `off` are both safe to repeat.
   - Point the client harness at `http://127.0.0.1:<client port>`.

### Verify, from the client

| Check | Expected |
|---|---|
| `curl -s 127.0.0.1:<client port>/api/tags` | the host's models |
| `curl -s -X POST 127.0.0.1:<client port>/api/pull -d '{"model":"x"}'` | a 403 from `ollama_gate` |
| `ssh -o ClearAllForwardings=yes <host alias> whoami; echo $?` | no output, then `1` |
| `ssh -o ExitOnForwardFailure=no -N -L 127.0.0.1:<test port>:127.0.0.1:22 <host alias>`, then in a second terminal `nc -v -w 5 127.0.0.1 <test port>` | `administratively prohibited` in the first terminal, and no `SSH-2.0-` banner |
| `ssh -o ClearAllForwardings=yes -i ~/.ssh/<key file> <your host account>@<host address>` | `Permission denied (publickey)` |
| On the host: `lsof -nP -iTCP:11434 -sTCP:LISTEN` | loopback only |

- `-o ClearAllForwardings=yes` stops a test command from fighting the running tunnel for its port. It also cancels any `-L` on the same command line, which is why the port-22 test uses `-o ExitOnForwardFailure=no` instead.
- A full-tunnel VPN on the client routes SSH into the VPN, and the tunnel fails unless the VPN client allows local-network access.
- `bind ... Address already in use` from `on`, with nothing listening on the client port: the host alias has two `LocalForward` lines for that port, often an older entry in `~/.ssh/config` beside the included file. `ssh -G <host alias> | grep -i '^localforward'` must print exactly one line.
- `Connection reset by peer` through an open tunnel: the `LocalForward` ends at Ollama's own port, which `permitopen` refuses, instead of the gate's.
- A 403 naming an unknown model: use the name exactly as `/api/tags` lists it.
- A 502: Ollama is not running on the host. The Ollama app runs only while the account that owns it is logged in.

### Revoking access

- Remove the key line, or turn Remote Login off.
- `launchctl bootout` stops the gate.
- Record the key's fingerprint somewhere private, so you can tell which line to remove.
