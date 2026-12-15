# Local Package Mirror

Keep a small offline cache of package artifacts for a disconnected lab. Import an artifact once, refer to it by package name and version, and check its bytes before handing its filesystem path to another tool. This is a **local file repository**, not a server or a drop-in apt, pip, npm, or OS update mirror. It doesn't download, install, or execute anything.

Requires Python 3.9+ and a local filesystem with hard-link support. Run the commands from this directory on Linux or macOS:

```sh
python3 mirror.py --repo mirror-data import chart-helper 1.0.0 demo-chart.pkg
python3 mirror.py --repo mirror-data list
python3 mirror.py --repo mirror-data verify
python3 mirror.py --repo mirror-data path chart-helper 1.0.0
```

The demo file is plain text, not an installable package. Import prints a manifest containing its byte count and SHA-256. Verification reports `Verified 1 manifest(s).` The last command prints the verified absolute path inside `mirror-data/objects/`; it does not open the artifact. The commands exit **0** on success, **1** on a mirror or integrity error, or **2** on bad command syntax.

The manifests in `index/<name>/<version>.json` point to objects named by their content digest. Re-importing identical bytes is safe, even under another package name. A version already mapped to different bytes isn't replaced. Import first writes the full object and then publishes its manifest, so a failed import cannot expose a partially written object under its final name. An interrupted import can leave an unreferenced object; this version does not garbage collect or provide power-loss durability.

Use `import ... --sha256 <digest>` to refuse bytes that don't match a checksum you already obtained from a trusted source. A checksum calculated after import detects accidental corruption; it does **not** authenticate the publisher. An attacker who can rewrite both files and manifests could forge a consistent result. Keep the repository in a directory you control and prevent untrusted users from writing to it while commands run. Verification checks indexed artifacts only; it does not certify software safety.

## Try it

Copy `demo-chart.pkg`, append a line, and import the copy using the same name and version. Confirm that the command refuses it and the original still verifies. Then import the copy as version `1.0.1`; both versions should verify.

```sh
python3 -m unittest discover -v
```
