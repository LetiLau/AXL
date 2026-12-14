# A-X-L Slave Node (Rust)

Drop-in replacement in Rust per [slave_daemon.py](../slave_node/slave_daemon.py): espone gli stessi endpoint (`GET /health`, `GET /telemetry`, `POST /execute`) sulla porta `8001` (configurabile tramite `AXL_SLAVE_PORT`), senza richiedere Python o `.venv` sulla macchina target.

## Prerequisiti

Se non hai ancora Rust installato su Fedora:

```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
source "$HOME/.cargo/env"
```

## Compilazione ed esecuzione

```bash
cd slave_node_rs
cargo build --release
./target/release/axl-slave
```

Il binario compilato si trova in `target/release/axl-slave` (o `axl-slave.exe` su Windows) ed è autonomo.

## Variabili d'ambiente

- `AXL_SLAVE_PORT`: porta HTTP di ascolto (default `8001`).
- `RUST_LOG`: livello di logging (default `axl_slave=info`).
