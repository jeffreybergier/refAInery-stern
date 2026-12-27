# refAInery STERN

STERN gives a legacy device its own Tailscale identity without installing Tailscale on the device. A Linux gateway terminates the device's native IPsec tunnel and runs a separate Tailscale daemon for that device in a network namespace.

```text
Legacy client ── IPsec ── Gateway ── veth ── Device namespace ── Tailnet
                              │               NAT + tailscaled
                              └── Independent management node
```

**Status: single-device prototype, not an installer.** The design was tested with an iOS 6 VM and Debian 12. The public templates contain no deployment values, credentials, or node state. They cannot be applied as-is.

## How traffic moves

The gateway binds an authenticated VPN login to a private address and an IPsec policy. Policy routing directs the client's tailnet traffic to the namespace. Source NAT gives outbound connections the device node's identity; destination NAT sends incoming connections to the client. Traffic for the gateway's own tailnet address also takes this path so it cannot bypass tailnet policy via a local shortcut.

The device node's persistent state is separate from the management daemon. Replacing a client requires revoking the old VPN credentials and issuing new ones, not copying the Tailscale state to the client. The gateway holds the node keys and is a trust boundary. A node appearing online does not prove that the VPN client is reachable. Session-driven startup and shutdown are not implemented yet.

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
- `GATEWAY_IP`, `CLIENT_PUBLIC_IP` and `WAN` describe the VPN endpoints and uplink. `VPN_IP` is the client's assigned address. `LINK_HOST` and `LINK_NODE` are opposite ends of a dedicated transit subnet. Choose an unused `HOST_VETH` name and routing `TABLE`.
- `NODE_IP` and `MANAGEMENT_IP` are distinct tailnet identities. `TAILNET_CIDR`, `MAGIC_DNS` and `TAILNET_DOMAIN` drive split routing and name resolution. Provide an independent bootstrap resolver file for the namespace rather than relying on the management daemon.
- `EXCLUDED_DESTINATIONS` is an nftables list of networks the namespace must not reach through its public transport. Include private, reserved, link-local, metadata and tailnet destinations.

## Safety and verification

The VPN proposals include legacy IKEv1 modes for compatibility, not as a recommendation for modern clients. Restrict exposure and use unique credentials. Never commit rendered files, client profiles, private keys, or Tailscale state.

The transport example changes host routing and forwarding. It assumes exclusive ownership of those settings. Do not start multiple copies or replace a working firewall without an independent recovery path. Check rendered units and rules with `systemd-analyze verify` and `nft -c` in a test environment first.

Verify a connection in both directions using an endpoint service, not just a node status check. Confirm the peer sees the device identity rather than the gateway, DNS works, and disconnecting the VPN makes the client unreachable while management remains online.
