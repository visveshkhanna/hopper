# 1. Open-source client, hosted coordinator

Date: 2026-12-21. Status: accepted.

## Context

Hopper reaches teams through a free pytest plugin and earns money from a hosted coordination service. Teams will eventually want to self-host.

## Decision

- This repository (`hopper`, Apache-2.0) holds everything that runs on the customer's runners: the pytest plugin, the GitHub Action, the website and the protocol specification.
- A private repository (`hopper-cloud`) holds the coordinator: the ledger, the API, the dashboard and billing.
- The plugin talks to the coordinator only through the documented protocol ([protocol.md](../protocol.md)) at a configurable URL, so a self-hosted coordinator needs no plugin changes.
- Coordination rules live in a storage-independent ledger module, so the same rules can later ship in a self-hosted build.

## Consequences

- Static splitting, the free tier's core, works with no coordinator at all.
- The plugin's tests cover what they can without a coordinator; multi-worker end-to-end tests live in `hopper-cloud`, which installs the plugin from this checkout.
- Protocol changes need a version bump and must keep older plugins working or fail them with a clear message.
