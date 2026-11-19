# Ollama Network Lock for Home Assistant

Keeps a local [Ollama](https://ollama.com) server off the internet, and gives you a
Home Assistant switch to open it briefly when you want to download a new model.

## Why this exists

People increasingly run local AI models on private material: tax documents, medical
records, photos, personal messages. If you use Ollama for this kind of work, it is
worth being precise about what the actual risk is, because the common fear and the
real risk are not the same thing.

### The fear vs the real risk

**The common fear:** a model made by Alibaba or Google is secretly sending your
documents back to their servers.

**Why that specific fear is unlikely:** open-weight models like Qwen or Gemma are
files of numbers, called weights. When Ollama loads one and runs it, the model
performs matrix multiplications on your input and returns a response. It has no code
that opens network connections. The company that trained the model receives nothing
when you run it locally. This is fundamentally different from using a cloud API, where
every prompt does go to their servers.

**The real risk is different:** Ollama is an ordinary program written in Go. As an
ordinary program it has normal internet access. It does not, by design, send your
prompts to external servers, but that is a statement about its current behaviour and
intentions, not something the operating system enforces. Software behaviour can change
in updates. Programs can be compromised in supply chain attacks (the xz/liblzma
incident in 2024 came within one step of doing exactly this to SSH on Linux). Ollama
previously added telemetry and removed it after community pushback, which shows that
what a program does on the network is not permanently fixed.

**What people sometimes confuse this with:** the concern about local AI sending data
outside often comes from two real but different incidents.

The first is DeepSeek. Users ran DeepSeek through its cloud API service thinking it
was local, and their prompts went to servers in China. That is a cloud-API problem.
Running the same model weights locally through Ollama is a completely different thing.

The second is AI agents with tools. Research has shown that AI coding agents given
shell access or web browsing can be manipulated through crafted inputs to call external
APIs or exfiltrate data. This is real, but it is a property of agentic tool use, not
of a plain Ollama inference API that just returns text.

### What this project does

It moves the guarantee from "Ollama promises not to" to "the kernel prevents it".

A systemd drop-in sets IPAddressDeny=any on ollama.service. The Linux kernel enforces
this for every process of the service via eBPF/cgroups. Ollama cannot open a
connection to any address outside the allowlist regardless of what it tries to do,
what a future version might add, or whether it is compromised. The installer verifies
this with a real outbound connection attempt under the same rules.

A Home Assistant switch opens the lock for a configurable window (default 15 minutes)
when you need to pull a new model. The timer runs in the host service, not in Home
Assistant, so it closes again even if Home Assistant goes down. If the machine reboots
during the window, the lock is applied on start.

During download mode Ollama has normal internet access. Do not send private material
to Ollama while the switch is off.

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
