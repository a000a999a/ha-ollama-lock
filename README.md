# Ollama Network Lock for Home Assistant

Keeps a local [Ollama](https://ollama.com) server off the internet, and gives you a
Home Assistant switch to open it for a few minutes when you want to download a model.

Local models are often used for private material: documents, photos, messages. The
model files cannot send anything anywhere, but the Ollama program that runs them is
an ordinary program with internet access. This project takes that access away at the
operating system level, so it does not depend on trusting Ollama or its settings.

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

Download mode ends by itself. The timer runs in `ollama-lock-api`, not in Home
Assistant, so the lock closes again even if Home Assistant is down. If the machine
reboots or the service restarts during download mode, the lock is closed on start.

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
