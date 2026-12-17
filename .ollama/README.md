# Ollama station sources (`.ollama/`)

Ollama is the station's model server, not a harness, so this folder has no `seed.json`.
It holds the two scripts the station spec installs by hand, and their tests.

- [SPEC-OLLAMA.md](../docs/harnesses/SPEC-OLLAMA.md): the station spec, including the install steps for both scripts.
- [sources/ollama_gate.py](sources/ollama_gate.py): a loopback proxy that forwards inference requests only.
- [sources/ollama_tunnel.py](sources/ollama_tunnel.py): the on and off switch for the SSH forward to the other machine.
- `tests/`: run with `python3 -m unittest discover -s .ollama/tests`.

Keep hostnames, ports, key paths and any other machine-specific value out of this folder; the spec says where each is supplied at install time.
