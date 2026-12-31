# Blackthorn transparency log

Every release of Blackthorn's hosted API, as the MPC parties run it: the gateway policy they enforce and their public keys. Each release is signed into [Sigstore](https://www.sigstore.dev)'s public transparency log, [Rekor](https://search.sigstore.dev), by this repository's own workflow. Nobody can remove or rewrite an entry, including Arcium.

The Blackthorn client checks the log. Each time it attests a GPU session, the parties sign the digest of the policy they enforce. `blackthorn verify`, `blackthorn status` and the web chat's Security panel then check that:

1. the policy is logged here, in a statement signed by this repository's workflow into Rekor;
2. the statement names the parties whose signatures the client checked;
3. when a session is open, the statement lists the model that session's keys are bound to.

If any of these fails, so does the check. A policy the hosted API runs without logging it, or a party key swapped quietly, shows up as a failed check instead of going unnoticed.

## What's here

```
policies/<policy sha256>/
  policy.txt              the policy text, as the host serves it at /v1/attestation/policy
  statement.json          the release: policy digest, party keys, hosts, models
  statement.sigstore.json the Sigstore bundle: certificate, signature, Rekor entry
cvm/<release sha256>/     a release of a CVM node (see below)
  statement.json          the release: measurements, config, GPUs, models
  statement.sigstore.json the Sigstore bundle
```

## CVM releases

In CVM mode a model runs in a confidential VM (Intel TDX) on NVIDIA GPUs. A release in `cvm/` is what one such node runs, by what the hardware measures of it. Nodes measure differently, so each has its own entry, with:

- `measurements`: the VM's `MRTD` and `RTMR0` to `RTMR3`, as in the node's TDX quote;
- `config_sha256`: the digest of the configuration measured into `RTMR3`;
- `gpus`: how many, and the driver and VBIOS versions accepted;
- `models`: each model's Hugging Face commit, the digests of its weights, and the container image that serves it;
- `allowlist`: the version and SHA-256 of the owner-signed allowlist that admitted the node. The API serves it at `/v1/allowlist`, with an API key;
- `source_revision`: the commit the VM's image was built from, as Arcium states it. The repository is private;
- `released`: the day the owner signed the allowlist that first admitted it.

`<release sha256>` is SHA-256 over `blackthorn cvm release v1`, a zero byte, then the five measurements as raw bytes, 48 each, in the order above. So a quote alone leads to its entry:

```sh
(printf 'blackthorn cvm release v1\0'; jq -j '.measurements | .mrtd, .rtmr0, .rtmr1, .rtmr2, .rtmr3' statement.json | xxd -r -p) | sha256sum
```

`blackthorn --mode cvm verify` checks a node against the allowlist, not yet against this log. The [CVM attestation specification](https://docs.arcium.com/blackthorn/cvm-attestation) says how to check a quote, and how to recompute the weights' digests.

## Models

A statement names each model by its weights digest: blackthorn-verify's SHA-256 tree over the exported FP8 weights, which the engine computes on the GPU when it starts. Statements from 2026-11-26 on also carry the names (`model_names`). The digests so far:

| Weights digest | Model |
| --- | --- |
| `23b64da8ce48386344545a00c58496b312f9e3bc6f9e838623511d084ffeb201` | Qwen4-35B-A3B Abliterated, FP8 + MTP (`qwen4-35b-a3b-bllm`): [arcium-hq/qwen4-35b-a3b-bllm](https://huggingface.co/arcium-hq/qwen4-35b-a3b-bllm) |
| `1a7976cb69a96d3e3613dcf744617910614481a743f200225a05933d5a7c2154` | Qwen4-35B-A3B, FP8 + MTP (`qwen4-35b-a3b-bllm`) |
| `34a1dde68b39bba474caceb334bedb57f2a6fdc8aff61e83096ca06622d12262` | Qwen 3.8 27B Abliterated, FP8 (`qwen3.8-27b-bllm`): [arcium-hq/qwen3.8-27b-bllm](https://huggingface.co/arcium-hq/qwen3.8-27b-bllm) |
| `2844a322ec7b9d7811fc061b70b928dceb21d02d77151a4dfab96bdf65eed1cd` | Qwen 3.8 27B, FP8 |

To recompute a digest, download the model's exported weights file from its link and run the `weights_digest.py` published next to it. The file is a 36-byte header starting with `BLW2`, then the body the engine loads, and the digest is over the body, in 1 MiB leaves:

```
leaf_i = SHA-256(body[i MiB .. (i+1) MiB])        (the last one shorter)
digest = SHA-256("bllm weights v1\0" ‖ body length as u64 little-endian ‖ leaf_0 ‖ leaf_1 ‖ …)
```

`<policy sha256>` is the digest the parties sign: SHA-256 over `bllm gateway policy v1`, a zero byte, then `policy.txt`.

```sh
(printf 'bllm gateway policy v1\0'; cat policy.txt) | sha256sum
```

The log starts with the release of 2026-11-24. Earlier policies are not in it.

## Check an entry yourself

With [cosign](https://docs.sigstore.dev/cosign/system_config/installation/):

```sh
cd policies/<policy sha256>
cosign verify-blob statement.json --bundle statement.sigstore.json \
  --certificate-identity https://github.com/arcium-hq/blackthorn-transparency/.github/workflows/sign.yml@refs/heads/main \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

To see every release ever signed, search Rekor for that identity, for example with [rekor-monitor](https://github.com/sigstore/rekor-monitor). A release signed into Rekor but missing here is as visible there as one listed here.

## What it shows, and what it doesn't

For Sealed, it shows that every policy and set of party keys the client accepts was published, permanently, by this repository's workflow. It doesn't show that a policy is a good one: that is for you, and anyone else, to read. Nor does it show how the parties are run: that is in the trust model of Blackthorn's docs.

For CVM, it shows that what a node measures was published, permanently, by this repository's workflow. It doesn't show what that software does, or prove which source it was built from. A node that isn't logged doesn't fail the client's checks yet.

## Adding a release

```sh
./add-release.py POLICY_TEXT identities.json --host bt-api.arcium.com --model '<weights digest>=<name>' --source-revision <rev>
git add policies && git commit && git push
```

A CVM release, from a live node that `blackthorn` has verified (once per node; it needs an API key):

```sh
blackthorn --mode cvm verify --save bundle.json
./add-cvm-release.py bundle.json --source-revision <rev>
git add cvm && git commit && git push
```

The push runs [`sign.yml`](.github/workflows/sign.yml), which signs the new statement and commits its bundle. A Sealed release goes into the log before the hosted API serves it; a CVM release once a node runs it, as its entry is made from the node's own evidence.
