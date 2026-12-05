# The reference receiver in a container

The [Python reference receiver](../../receivers/python/) as an image: `ghcr.io/owen282000/life-dashboard-protocol-receiver`. It checks `X-Signature`, answers, and keeps the records in a SQLite file. It is the reference, small and readable, not a product: read what it leaves out in [its README](../../receivers/python/README.md) before you rely on it.

The image is published with every release from 1.2.0 on, for `linux/amd64` and `linux/arm64`, under the version (`1.2.0`), the minor (`1.2`), the major (`1`) and `latest`.

## Run it

```sh
export LIFE_DASHBOARD_SECRET="$(openssl rand -hex 32)"
echo "$LIFE_DASHBOARD_SECRET"    # the app needs the same one

docker run -d --name life-dashboard-receiver \
  -e LIFE_DASHBOARD_SECRET \
  -p 127.0.0.1:8765:8765 \
  -v life-dashboard-data:/data \
  ghcr.io/owen282000/life-dashboard-protocol-receiver:1
```

The port is published on the loopback address only, for a reverse proxy on the same machine that listens on https and passes requests on to `http://127.0.0.1:8765/`. In the app, add the proxy's address, `https://<your name>/`, as a webhook address with that secret, and send a test.

### Why not -p 8765:8765

`-p 8765:8765` publishes the port on every address of the machine, and a host firewall does not stop it. Docker writes its own rules into the kernel's packet filter, ahead of the ones `ufw` and `firewalld` manage: a published port is reachable from every network the machine is on, also when `ufw status` says the port is closed and the default is to deny. On a server with a public address that puts the receiver, without TLS, on the internet. [Docker's page on packet filtering](https://docs.docker.com/engine/network/packet-filtering-firewalls/) describes it.

So publish on `127.0.0.1` and let the reverse proxy be the one thing that listens to the network. With Caddy:

```
health.example.org {
    request_body {
        max_size 32MB
    }
    reverse_proxy 127.0.0.1:8765
}
```

On a machine without a public address, to reach the receiver from your own network without a proxy, publish on the one address of the machine that is on that network, such as `-p 192.168.1.10:8765:8765`, not on all of them. That is plain `http://`: everyone on that network can read what the phone sends, and the address exists on other networks too, see [security.md](../../spec/security.md#tls-and-plain-http).

- The database is `/data/life-dashboard.db`, in the volume, readable by the container's user only. It is health data: back it up and protect it like that.
- The container runs as user 10001, not root, and stops on `docker stop`.
- `docker logs life-dashboard-receiver` shows one line per request: the status, the size and the number of records per key, never the values.
- Arguments after the image name go to the receiver, such as `--port 9000` or `--db :memory:`.
- One phone per container: `sequence` counts per install. Give a second phone its own container, volume and secret.

With Docker Compose:

```yaml
services:
  life-dashboard-receiver:
    image: ghcr.io/owen282000/life-dashboard-protocol-receiver:1
    restart: unless-stopped
    environment:
      LIFE_DASHBOARD_SECRET: ${LIFE_DASHBOARD_SECRET:?set a secret}
    ports:
      - "127.0.0.1:8765:8765"  # for a reverse proxy on this machine; "8765:8765" would bypass ufw
    volumes:
      - life-dashboard-data:/data

volumes:
  life-dashboard-data:
```

## Check where it was built

Every published image has a provenance attestation from the workflow that built it:

```sh
gh attestation verify oci://ghcr.io/owen282000/life-dashboard-protocol-receiver:1 --repo owen282000/life-dashboard-protocol
```

## Build it yourself

From the root of the repository:

```sh
docker build -f examples/docker/Dockerfile -t life-dashboard-protocol-receiver .
```

To run the vectors against it, start it with the secret most cases use and point the checker at it:

```sh
export LIFE_DASHBOARD_SECRET=q7Vx2LmN9pRt4KwZ8sYb3HcJ6fGd1EaU0oTiXnQyWvM    # a test value from payloads.json
docker run -d --rm --name receiver-test -e LIFE_DASHBOARD_SECRET -p 127.0.0.1:8765:8765 life-dashboard-protocol-receiver --db :memory:
python3 vectors/check_receiver.py http://127.0.0.1:8765/ --wait 30 --level may
docker stop receiver-test
```

Wait a second after `docker run` when the first request gets no response: Docker opens the port a moment before the receiver listens. That run checks status only. CI runs every case with all three secrets, on status and on what the container stores, in [docker.yml](../../.github/workflows/docker.yml).
