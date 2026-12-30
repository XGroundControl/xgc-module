# XGC Module

A C ABI and a Rust host for loading multiple modules on one device. Modules
exchange data over typed channels. A manifest defines the module libraries
and wiring. External adapters expose device-specific interfaces.

## Platforms

Ubuntu 18.04 (bionic), 20.04 (focal) and 24.04 (noble), amd64 and arm64. The host binary needs glibc 2.27 and is built
once against the oldest of them. Building from source needs Rust 1.85 or newer, a C and a C++ compiler for the test
modules, and cmake for the SDK package.

The host is built once per architecture with a glibc 2.27 floor.
Each target distribution builds its own link modules and SDK.

## Parts

| Path | What |
|---|---|
| `include/xgc/module.h` | The module ABI (version 2.1), a C11 and C++ header; `include/xgc/frame.h` is the byte frame convention for edges that cross a host. A module is a shared library that exports `xgc2_module_entry()`. |
| `sdk/` | CMake package `xgc_module` (target `xgc_module::sdk`, version 0.3) that installs the headers, the header-only C++ module SDK (`xgc/sdk/host.hpp`, `json_config.hpp`, `frame.hpp`, and the in-test host `test_host.hpp`) and the linker script `exports.map`; Debian package `libxgc-module-dev`. The one copy every module of the platform builds on. |
| `modules/` | The frame links as modules of the host: `peer_link` (UDP between hosts, bounded fragmentation) and `shm_bridge` (shared memory between the host processes of one machine), with their tests. |
| `crates/xgc-module` | The host: library and the binary `xgc-module-host`. |
| `tests/modules/` | Small C and C++ test modules, built by the integration tests. |
| `docs/` | [architecture](docs/architecture.md), [manifest](docs/manifest.md), [control API](docs/control-api.md), an example manifest. |
| `scripts/bionic-test.sh` | Builds and tests the host against the Ubuntu 18.04 sysroot (glibc 2.27). |
| `.xgc2/` | Product metadata and the Debian package scripts. |

## Using it

```text
xgc-module-host --manifest entity.toml [--control-socket PATH] [--workers N] [--log-level LEVEL]
xgc-module-host --manifest entity.toml --check     # load the libraries, plan the channels, start nothing
```

The manifest (see [docs/manifest.md](docs/manifest.md) and [docs/examples/entity.toml](docs/examples/entity.toml))
names the entity, the clock, the module libraries (with an optional sha256 pin), and the instances with their
configuration, period, step budgets, affinity and port-to-channel bindings. Affinity defaults to `"sticky"`: all
lifecycle calls and steps stay on one pool worker for thread-affine libraries and cache locality. `"any"` permits
migration and lets input chains use run-next across instances with fewer worker wake-ups. The process runs until SIGINT or SIGTERM. When a
control socket is configured, [`GET /v1/describe`](docs/control-api.md) answers whether the entity is ready; the optional
`wait_ready_ms=0..30000` query holds an unbound request until readiness or the wait expires, within its XRPC deadline. The
other endpoints change it live.

Writing a module: include `<xgc/module.h>`, describe the ports (name, direction, `state` or `event`, schema id, size
and alignment of a plain struct), implement `create`, `configure`, `start`, `step`, `stop` and `destroy`, and export
`xgc2_module_entry()`. The rules a module has to follow are in the header and in
[docs/architecture.md](docs/architecture.md#module-author-notes).

## Build, test, measure

```bash
cargo build --locked --release                  # target/release/xgc-module-host
cargo test --locked                    # unit tests and integration tests with real C modules (needs cc and c++)
cargo bench --bench handoff            # handoff latency and CPU of a 3-module chain at 500 Hz, sticky and any
scripts/bionic-test.sh                 # the same tests against glibc 2.27, on the glibc 2.27 loader
python3 sdk/tests/test_sdk.py --work-dir /tmp/sdk-check    # the SDK as a module author consumes it
```

The Rust SDK for the local control socket is pinned by commit in Cargo.toml and Cargo.lock.

The host uses `Runtime`/`RuntimeOptions`, `Host::bind`, `handler`, `Context` (`query`, `deadline`, `blocking`),
`Fault`, `Limits`, `Method`, `new_instance_id` and `BlockingClient` in its tests. Tokio watch notifications and
timers implement the describe readiness wait.

## Packages

`.xgc2/product.yml` declares the product `xgc-module` with two Debian packages for bionic, focal and noble:

* `libxgc-module-dev` (architecture all): `/usr/include/xgc/module.h` and the `xgc_module` CMake package;
* `xgc-module-host` (amd64, arm64): `/usr/bin/xgc-module-host`, the documentation and the example manifest. The same package installs the four frame links `/usr/lib/xgc/modules/libxgc_peer_link.so`, `libxgc_peer_link_8k.so`, `libxgc_shm_bridge.so` and `libxgc_shm_bridge_8k.so`.

`.xgc2/scripts/` builds and checks them; CI builds and tests both architectures.


### Verify the installed host

Run `xgc-module-host --describe-lib /usr/lib/xgc/modules/libxgc_peer_link.so`
to read a bundled library descriptor without opening a transport.
Use `/usr/share/xgc/process-definitions/xgc-module-host.json` to discover
the command and manifest parameters. The example entity also needs its
own controller libraries.

The executable is `xgc-module-host`. The original attribution in `NOTICE`
is retained. The C entry point, module descriptor identities, frame schema
IDs and XRPC service ID are unchanged.
