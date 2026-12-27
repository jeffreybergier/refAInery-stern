# Device lifecycle — single-node milestone

The controller manages one already enrolled `stern@` service, never the gateway's management daemon. The private binding stays outside the repository. The VPN client, deployment address and node name must be replaceable without changing the implementation.

1. Reconcile a full strongSwan VICI snapshot at startup, after tunnel events, and periodically. Events are hints, not proof of identity.
2. Require one established IKEv1 connection with the configured XAuth identity, virtual address and an installed ESP tunnel with matching name, request ID and selectors. Reject conflicting claims. Never build service names from peer data.
3. Start only on a validated match. Keep an already running node through a short rekey or reconnect gap, not through a conflicting identity. Stop on sustained absence, controller failure or shutdown. Never log out, delete persistent state, or modify the management node.
4. Provide read-only status. Do not expose credentials or dump raw protocol payloads. Keep the configuration and all rendered files out of Git.
5. Verify using synthetic snapshots, followed by a disposable client's native VPN switch. Check service presence separately from tailnet visibility, verify the same node ID returns, and confirm management SSH stays available. Tests do not enroll a physical device.

This milestone automates the existing transport. It does not provision VPN credentials, register nodes, or coordinate multiple devices sharing host routes. Unclean disconnects are detectable only after the gateway notices them.
