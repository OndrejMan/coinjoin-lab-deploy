# coinjoin-lab-deploy

Runs the Scenario Lab of the CoinJoin analysis pipeline on your machine, from published
images only. No source checkout is needed.

| Service                    | Image                            | What it does                                                                                                                                  |
| -------------------------- | -------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `lab`                      | `ghcr.io/ondrejman/scenario-lab` | the web page: scenarios, runs, results; reads S3 itself                                                                                       |
| `frontend` (`cj-frontend`) | `ghcr.io/ondrejman/cj-frontend`  | the MetaCentrum frontend's role: starts the emulation as a Kubernetes Job, the analyses as PBS jobs, and works with S3; contains the pipeline |

Each repository publishes its image (tags `latest` and the commit SHA): scenario-lab by its
`Publish images` workflow, cj-frontend by `Publish image`. cj-frontend starts from the
pipeline's runtime image `ghcr.io/ondrejman/coinjoin-pipeline-runtime`, pinned by digest to
a commit whose tests passed; Dependabot in cj-frontend proposes each newer one. It holds
nothing of the Lab: the Lab sends its program with every request, as it does over SSH, so
`LAB_TAG` and `FRONTEND_TAG` in `.env` can change independently.

## What you need

On MetaCentrum:

- an account with Kerberos (`<login>@META`),
- a Kubernetes namespace on the e-INFRA Rancher cluster, and its kubeconfig,
- a CESNET S3 bucket and an access key, also stored as a Secret in that namespace,
- the S3 credentials file and the kubeconfig in your MetaCentrum home, at the paths you put
  in the site file: PBS jobs read them there.

On this machine:

- Docker with Compose, IPv6 connectivity (MetaCentrum's PBS server has no IPv4 address),
- `~/.aws/credentials` with the S3 key (the profile named in the site file),
- the kubeconfig, `/etc/krb5.conf` with the `META` realm,
- access to the images: `docker login ghcr.io` with a token that can read packages.

## Start

```bash
cp .env.example .env
cp site/site.example.json site/site.json
```

In `.env` set your login, home, principal and kubeconfig. In `site/site.json` keep only
the keys you change (for example `metacentrum.artifactUri`, `profile`, `secret`,
`namespace`, `principal`, and the `mainnet` URIs). `credentialsFile` and `kubeconfig` are
required: the frontend links the secrets there and does not start without them. Unknown keys
stop the Lab at startup.

```bash
docker compose up -d
docker exec -it cj-frontend cj-kinit
```

`cj-kinit` asks for your MetaCentrum password once. The container renews the ticket
until its renewal limit (7 days), after which you run `cj-kinit` again. The Lab is at
http://127.0.0.1:5173.

## Updating

```bash
docker compose pull && docker compose up -d
```

Recreating `cj-frontend` stops the runs it is driving (their Kubernetes and PBS jobs go
on, but nothing submits their next stages), so update between runs. A run's
`research_manifest.json` records the pipeline commit that drove it (`pipeline_source`) and
the digests of the stage images, whatever the tags.

## A pipeline checkout instead of the image's copy

The frontend runs the pipeline from its sources, so a checkout mounted over the image's
copy takes effect at once, without a build. Put this in `compose.override.yaml` beside
`compose.yaml` (Compose reads it by itself):

```yaml
services:
  frontend:
    volumes:
      - ../coinjoin-pipeline:/workspace/coinjoin-pipeline
```

The checkout must be readable by uid 1000; the run directories stay in the `frontend-runs`
volume, which is mounted over its `coinjoin-runs`. The image carries the dependencies of its
pinned pipeline: a checkout that needs another Python package needs a cj-frontend built on
that checkout (cj-frontend's README). `research_manifest.json` then records the checkout's
commit and whether it had uncommitted changes (`pipeline_source.dirty`); runs you report
should not have any.

## Notes

- The Lab's page has no login. `LAB_BIND` stays `127.0.0.1` unless a proxy with
  authentication stands in front of it.
- Only the frontend container mode is available here; the MetaCentrum frontend over SSH
  needs the Lab's host bridge (scenario-lab repository).
- Data lives in Docker volumes: `lab-runs` (the Lab's run records), `lab-downloads`
  (downloaded runs), `frontend-home` (the frontend's run directories), `frontend-runs` (the
  pipeline's run directories), `frontend-ticket`.
