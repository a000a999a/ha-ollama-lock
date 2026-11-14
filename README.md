# Ollama Network Lock for Home Assistant

Keeps a local [Ollama](https://ollama.com) server off the internet, and gives you a
Home Assistant switch to open it for a few minutes when you want to download a model.

## Why this exists

Local AI models are increasingly used for private material: tax documents, medical
records, photos, messages. If you are running Ollama for this kind of work, it is
worth understanding exactly what can and cannot leak, and why.

**The model files cannot send your data anywhere.** A model such as Qwen or Gemma is
a file of numbers — weights. When it runs, it performs matrix multiplications on your
input and produces an output. It has no ability to open a network connection. The fact
that a model was made by a company in another country is irrelevant to this: the file
runs entirely on your machine, and the company receives nothing when it does.

**Ollama is a different matter.** Ollama is an ordinary program, written in Go, that
loads and runs those model files. As an ordinary program it has normal internet access.
It does not, by design, transmit your prompts or documents to external servers. But
that is a statement about its current behaviour and intentions — not something the
operating system enforces.

**This project enforces it at the OS level.** A systemd drop-in sets `IPAddressDeny=any`
on `ollama.service`. The Linux kernel applies this to every process of the service via
eBPF/cgroups. Ollama cannot open a connection to any address outside the allowlist,
regardless of what it tries to do or what a future version might do. The protection
does not depend on trusting Ollama.

A Home Assistant switch opens the lock for a configurable time window (default 15
minutes) when you need to download a new model. The timer runs in the host service,
not in Home Assistant, so the lock closes again even if Home Assistant goes down. If
the machine reboots during the window, the lock is closed on start.

**During download mode, Ollama has normal internet access. Do not process private
material while the switch is off.**

## How it works

There are two parts.

**On the machine that runs Ollama**: a systemd drop-in sets `IPAddressDeny=any` on
`ollama.service`, with an allowlist for the machine itself and private networks. The
Linux kernel enforces this for every process of the service. A small service,
`ollama-lock-api`, can switch that drop-in off and on again. It listens on
`127.0.0.1:19877` and requires a token.

**In Home Assistant**: a custom integration adds one switch.

| Switch | Meaning |
|---|---|
| On (normal) | Ollama can reach only the machine itself and private networks |
| Off | Download mode: Ollama can reach the internet |

## Requirements

- Linux with systemd and cgroup v2, Ollama installed as `ollama.service`
- Python 3 and curl on that machine
- Home Assistant 2024.11 or newer, able to reach the API (see "Home Assistant on
  another machine" below)

## Install

### 1. On the Ollama machine

```bash
git clone https://github.com/a000a999a/ha-ollama-lock
sudo bash ha-ollama-lock/host-service/install.sh
```

The installer writes the lock, restarts Ollama, checks that a process under the same
rules cannot reach the internet, and prints the token you need in step 2.

By default these networks stay reachable: loopback, `10.0.0.0/8`, `172.16.0.0/12`,
`192.168.0.0/16` and `100.64.0.0/10` (Tailscale). To narrow that down:

```bash
sudo ALLOW_NETS="127.0.0.0/8 ::1/128 192.168.1.0/24" bash ha-ollama-lock/host-service/install.sh
```

An existing `network-lock.conf` is kept as it is.

### 2. In Home Assistant

1. HACS → three-dot menu → Custom repositories → add
   `https://github.com/a000a999a/ha-ollama-lock` as type Integration.
2. Install "Ollama Network Lock" and restart Home Assistant.
3. Settings → Devices & services → Add integration → Ollama Network Lock.
4. Enter host, port, the token, and how many minutes download mode may last.

The download time can be changed later under Configure.

### Home Assistant on another machine

The API listens on `127.0.0.1` only. That works when Home Assistant runs on the same
machine, including in Docker with `network_mode: host`. For a Home Assistant on
another machine, add a drop-in for `ollama-lock-api.service` with
`Environment=OLLAMA_LOCK_BIND=<address of the Ollama machine>` and restart it. The
API uses plain HTTP, so do this only on a network you trust.

## Downloading a model

1. Turn the switch off.
2. `ollama pull <model>`
3. Turn the switch on, or wait for the timer.

The switch attribute `relock_at` shows when the lock closes again.

## What to know

- Switching in either direction restarts Ollama. A request that is running at that
  moment is cut off, and loaded models are unloaded.
- The rule applies in both directions. Clients from networks that are not on the
  allowlist cannot use Ollama while it is locked.
- Devices on allowed networks can still talk to Ollama. The lock stops Ollama from
  reaching out; it does not decide who on your network may use it.
- The token is stored in `/etc/ollama-lock-api/token`, readable by root only. Anyone
  who has it and can reach the API can open the lock for up to 120 minutes.
- In download mode Ollama has normal internet access. Do not process private
  material while the switch is off.

## API

All requests need `Authorization: Bearer <token>`.

| Request | Effect |
|---|---|
| `GET /status` | `{"status": "locked" or "unlocked", "relock_at": <unix time or null>}` |
| `POST /lock` | Close the lock now |
| `POST /unlock?minutes=15` | Open the lock for 1 to 120 minutes |

`status` is what systemd reports for the running service, not whether a file exists.

## Uninstall

```bash
sudo systemctl disable --now ollama-lock-api
sudo rm /usr/local/bin/ollama-lock-api /etc/systemd/system/ollama-lock-api.service
sudo rm -r /etc/ollama-lock-api
```

To remove the lock itself, also delete
`/etc/systemd/system/ollama.service.d/network-lock.conf`, then run
`sudo systemctl daemon-reload && sudo systemctl restart ollama`.

## What Ollama can and cannot reach when locked

This is what the kernel enforces when the switch is on.

### Allowed (by default)

| Network | What it covers |
|---|---|
| `127.0.0.0/8` and `::1/128` | The machine itself — your apps and tools talking to Ollama locally |
| `10.0.0.0/8` | Private networks in the 10.x range |
| `172.16.0.0/12` | Private networks in the 172.16–172.31 range (includes Docker bridge networks) |
| `192.168.0.0/16` | Home and office networks in the 192.168.x range |
| `100.64.0.0/10` | Tailscale (the shared address space that Tailscale uses) |

These are the defaults from the installer. To use a narrower set, pass `ALLOW_NETS`
when you run `install.sh` (see Install above).

### Blocked

Everything else — which in practice means the entire public internet, including:

- Ollama own registry (registry.ollama.ai) and update servers
- The servers of whoever made the model (Alibaba for Qwen, Google for Gemma, Meta for Llama, etc.)
- Any telemetry or analytics endpoint
- Cloud APIs and anything else with a public IP address

This is enforced by the Linux kernel at the cgroup level (eBPF). Ollama cannot open
a connection to a blocked address regardless of what it tries to do or what a future
version might add. It is not a firewall rule that software can disable; it is part of
how the service process is defined.

The installer verifies this by running a real outbound connection attempt under the
same rules and checking that it fails before finishing.

### During download mode (switch off)

The lock drop-in is renamed and Ollama is restarted without it. For the duration of
the timer Ollama has the same internet access as any other program on the machine.
The timer runs in ollama-lock-api, not in Home Assistant, so it closes again even
if Home Assistant is down. Do not send private material to Ollama while the switch is
off.
