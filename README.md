# refAInery STERN

STERN gives a legacy device its own Tailscale identity without installing Tailscale on the device. A Linux gateway terminates the device's native IPsec tunnel and runs a separate Tailscale daemon for that device in a network namespace.

```text
Legacy client ── IPsec ── Gateway ── veth ── Device namespace ── Tailnet
                              │               NAT + tailscaled
                              └── Independent management node
```

**Status: single-device prototype with a working lifecycle controller.** Tested with an iOS 6 VM and Debian 12. The installer installs only the controller; the gateway, namespace and device node must already be provisioned. The templates contain no deployment values, credentials, or node state.

## How traffic moves

The gateway binds an authenticated VPN login to a private address and an IPsec policy. Policy routing directs the client's tailnet traffic to the namespace. Source NAT gives outbound connections the device node's identity; destination NAT sends incoming connections to the client. Traffic for the gateway's own tailnet address also takes this path so it cannot bypass tailnet policy via a local shortcut.

The device node's persistent state is separate from the management daemon. Replacing a client requires revoking the old VPN credentials and issuing new ones, not copying the Tailscale state to the client. The gateway holds the node keys and is a trust boundary. A node appearing online does not prove that the VPN client is reachable. The controller follows authenticated sessions, not the physical power state of the client.

## Run the controller

Use Python 3.11 or later, systemd, and strongSwan with the local VICI socket. Run `python3 -B -m unittest` before installing. The tests require neither root nor a live VPN.

On the gateway, from a reviewed checkout:

```sh
curl -fSL https://files.pythonhosted.org/packages/e8/89/241f45ca169e43bc0104a3696f020c11eebcb195c2c9631b798c026de469/vici-6.0.3-py3-none-any.whl -o vici.whl
sudo sh install.sh vici.whl
```

The installer checks the wheel's pinned SHA-256 digest before importing it. It installs `sternctl` and `stern-watch@.service`, not a VPN configuration. It does not activate or restart services. Keep the VICI socket restricted to administrators.

Create a root-owned, mode 0600 TOML file **outside the repository** at `/etc/stern/<device>/binding.toml`. Use exactly these top-level fields. Never put passwords, key material or enrollment URLs in it.

| Field | Required value |
| --- | --- |
| `connection`, `login`, `child` | Strings matching the strongSwan connection name, authenticated XAuth username and child name |
| `address`, `network` | Strings containing the assigned client IPv4 address (no prefix) and exact local traffic selector (canonical CIDR) |
| `reqid` | Positive integer matching both the child and gateway firewall |

Use a device identifier matching the provisioned `stern@` instance. Identifiers start with a letter or digit and use up to 63 ASCII letters, digits, underscores or hyphens. Check the values against `sudo swanctl --list-sas`. Keep the underlying node unit disabled at boot; enable the watcher instead. Set `DEVICE` to the local instance name before running:

```sh
sudo sternctl status "$DEVICE"
sudo systemctl enable --now "stern-watch@$DEVICE.service"
sudo journalctl -u "stern-watch@$DEVICE.service"
```

The watcher checks VICI at startup, on tunnel events and after three seconds without events. Missing sessions get a five-second grace period after the first observed absence; conflicting identities stop the node without grace. The next check applies any expired timeout. An unresponsive client may remain present until dead peer detection runs. The watcher stops its node on shutdown or failure; systemd retries failed watches. To take the node offline intentionally, stop the **watcher**, not just the node. Restart the watcher after changing its binding or upgrading the controller.

`status` reports the gateway's local tunnel and systemd states, not whether a peer has observed an online/offline change. See [lifecycle checks](LIFECYCLE.md) for acceptance criteria.

## Template reference

Files under `templates/` use `@NAME@` markers. Supply trusted values and render outside the checkout. There is no bundled site configuration or automatic deployment.

| Template | Purpose |
| --- | --- |
| `vpn.conf.in` | strongSwan connection, virtual address pool, split route and DNS domain. Supply secrets separately. |
| `gateway.nft.in` | Gateway input, IPsec forwarding and transport NAT. Review the default-drop policy before use. |
| `device.nft.in` | Per-device namespace firewall and bidirectional NAT. |
| `transport.service.in` | Namespace, veth pair, routes and policy rules for `stern-@DEVICE@-net.service`. |
| `node.service.in` | Separate daemon, socket and persistent state for `stern@@DEVICE@.service` (systemd instance separator followed by the device name). |
| `stop-table.conf.in` | Optional nftables service override to stop only the gateway table. |

Keep these settings consistent across templates:

- `DEVICE` is a logical name, not a credential. `VPN_ID` identifies the authenticated client; `VPN_CHILD` names the child security association. `REQID` must match the firewall's IPsec policy selector.
- `GATEWAY_IP` and `WAN` identify the gateway's public address and uplink. The VPN uses `remote_addrs = %any` so clients can reconnect from different Wi-Fi networks and hotspots. Both the pre-shared key and XAuth are still required.
- `VPN_IP` is the client's assigned tunnel address. `LINK_HOST` and `LINK_NODE` are opposite ends of a dedicated transit subnet. Choose an unused `HOST_VETH` name and routing `TABLE`.
- `NODE_IP` and `MANAGEMENT_IP` are distinct tailnet identities. `TAILNET_CIDR`, `MAGIC_DNS` and `TAILNET_DOMAIN` drive split routing and name resolution. Provide an independent bootstrap resolver file for the namespace rather than relying on the management daemon.
- `EXCLUDED_DESTINATIONS` is an nftables list of networks the namespace must not reach through its public transport. Include private, reserved, link-local, metadata and tailnet destinations.

## Safety and verification

The VPN proposals include legacy IKEv1 modes for compatibility, not as a recommendation for modern clients. Restrict exposure and use unique credentials. Never commit rendered files, client profiles, private keys, or Tailscale state.

The transport example changes host routing and forwarding. It assumes exclusive ownership of those settings. Do not start multiple copies or replace a working firewall without an independent recovery path. Check rendered units and rules with `systemd-analyze verify` and `nft -c` in a test environment first.

Verify a connection in both directions using an endpoint service, not just a node status check. Confirm the peer sees the device identity rather than the gateway, DNS works, and disconnecting the VPN makes the client unreachable while management remains online.
