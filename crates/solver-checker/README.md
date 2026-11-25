# Independent certificate checker

The checker accepts a canonical LP certificate only after exact primal/dual
feasibility and objective-equality checks. It does not call the optimization search.
See [the core certificate specification](../solver-core/README.md) for row order,
minimization conversion, arithmetic limits, and the shared trusted computing base.

```sh
cargo run --offline -p solver-checker --bin oa-check -- certificate-bundle.json
cargo run --offline -p solver-checker --bin oa-check -- - < certificate-bundle.json
```

The JSON bundle contains `schema_version: 1`, `model`, and `certificate`. Omit the
path to read standard input. Input is limited to 1 MiB. The process exits with 0
for acceptance and 1 for rejection, malformed input, or unsupported versions.
Verification JSON includes `kernel_formally_verified: false`: this implementation
has not been formally proved. Unknown fields in models and certificates are
rejected rather than ignored.

The checker verifies the model contained in the bundle. The caller must compare
that model with the intended task; a certificate is not an authentication mechanism.
