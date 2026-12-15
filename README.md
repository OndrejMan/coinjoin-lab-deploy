# coinjoin-lab-deploy

Runs the Scenario Lab of the CoinJoin analysis pipeline on your machine, from published
images only. No source checkout is needed.

**New user? Follow the [complete installation guide](GETTING_STARTED.md).** It covers
account and storage preparation, every configuration file, credentials on the local
machine and PBS nodes, sign-in, a first run, notebooks, and troubleshooting.
[ARCHITECTURE.md](ARCHITECTURE.md) shows how the containers, their volumes and the
MetaCentrum services fit together.

| Service                    | Image                            | What it does                                                                                                                                  |
| -------------------------- | -------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `lab`                      | `ghcr.io/ondrejman/scenario-lab` | the web page: scenarios, runs, results; reads S3 itself                                                                                       |
| `frontend` (`cj-frontend`) | `ghcr.io/ondrejman/cj-frontend`  | the MetaCentrum frontend's role: starts the emulation as a Kubernetes Job, the analyses as PBS jobs, and works with S3; contains the pipeline |

Each repository publishes its image (tags `latest` and the commit SHA): scenario-lab by its
`Publish images` workflow, cj-frontend by `Publish image`. cj-frontend starts from the
pipeline's runtime image `ghcr.io/ondrejman/coinjoin-pipeline-runtime`, pinned by digest to
a commit whose tests passed; Dependabot in cj-frontend proposes each newer one. It holds
nothing of the Lab: the Lab sends its program with every request, so
`LAB_TAG` and `FRONTEND_TAG` in `.env` can change independently.

## What you need

On MetaCentrum:

- an account with Kerberos (`<login>@META`),
- a Kubernetes namespace on the e-INFRA Rancher cluster, and its kubeconfig,
- a CESNET S3 bucket and an access key, also stored as a Secret in that namespace,
- the S3 credentials file and the kubeconfig in your MetaCentrum home, at the paths you put
  in the site file: PBS jobs read them there (the analyses the S3 key, the job that drives a
  run also the kubeconfig),
- access to the PBS queue named in the site file as `conductorQueue` (`oven`), where the
  job that drives a run and the job that ticks the experiment queue run.

On this machine:

- Docker with Compose, IPv6 connectivity (MetaCentrum's PBS server has no IPv4 address),
- `~/.aws/credentials` with the S3 key (the profile named in the site file),
- the kubeconfig,
- access to the images: `docker login ghcr.io` with a token that can read packages.

The frontend image contains the Kerberos client; this repository supplies its public
MetaCentrum realm configuration in `config/krb5.conf`. No Kerberos installation or
`/etc/krb5.conf` setup is needed on your machine. To use a custom configuration, set
`KRB5_CONFIG_FILE` in `.env` to its path. Passwords and tickets are not part of this file;
sign in inside the container with `cj-kinit` as shown below.

## Start

```bash
cp .env.example .env
cp site/site.example.json site/site.json
```

In `.env` set your login, home, principal and kubeconfig. In `site/site.json` replace every
value of the example account `alice` with your own (bucket, namespace, home paths,
principal, and the `mainnet` URIs). Every key is required and nothing is inherited: the
images hold no account of their own, so a missing or unknown key stops the Lab at startup
with a message that names it.
CoinJoin Explorer comes inside the Lab image: the Lab renders the pages of emulated runs with
it and sends it with every mainnet job that renders Explorer pages, so neither this machine
nor the frontend needs a checkout, and a newer Explorer arrives with the Lab image.

```bash
docker compose up -d
docker exec -it cj-frontend cj-kinit
```

`cj-kinit` asks for your MetaCentrum password once. The container renews the ticket
until its renewal limit (7 days), after which you run `cj-kinit` again. The Lab is at
http://127.0.0.1:5173.

For [optional automatic sign-in](GETTING_STARTED.md#optional-automatic-sign-in),
enable `COMPOSE_FILE=compose.yaml:compose.auth.yaml` in `.env` and create
`./.secrets/metacentrum_password` manually (one line, mode 0600) before starting
the services. Compose mounts it only in the frontend. Set `CJ_PASSWORD_FILE`
only for a different path. Recreate the frontend after replacing the file. Use
`docker exec cj-frontend cj-auth-status` to check the current mode. Sign out with
`docker exec cj-frontend cj-logout` and resume with `docker exec cj-frontend cj-login`
when the file is mounted. Logout survives a restart with the same ticket volume.

## Jupyter on MetaCentrum

Open **Notebook over the index** from Mainnet. The notebook is a separate PBS job; the index is mounted read-only. Opening
Jupyter goes through the Lab's socket to `cj-frontend`, which makes an SSH tunnel
directly to the allocated node. It uses the same container Kerberos ticket as
PBS submissions. The compute node must be directly reachable and permit Kerberos SSH
authentication and port forwarding.

Saved notebooks live in the real MetaCentrum shared home. The optional initial file
and live connection metadata are handed off through private objects in the run's
`.notebook/` S3 prefix, checked against the current PBS job. The local `frontend-home`
volume is not a mount of remote storage. HTTP and kernel WebSocket traffic stay behind the Lab's
scoped cookie; no additional port is published. Closing the notebook tab leaves the
PBS job running until stopped or its walltime expires. Both the Lab and frontend images
and the pipeline runtime must include the notebook container/S3 handoff support.

## Agents (MCP)

The Lab serves its MCP endpoint itself, at `/mcp` of the page's port, so there is nothing
else to start. It answers only when addressed as `127.0.0.1` or `localhost` and has no
login. Connect Claude Code with:

```bash
claude mcp add --transport http -s user scenario-lab http://127.0.0.1:5173/mcp
```

Tools that save a file (`run_archive`, `analysis_graph_file`) write into the `mcp-files`
volume, or into the directory of this machine named by `LAB_MCP_FILES_DIR`, which is then
mounted at its own path; a path outside it is refused.

## Updating

Each start with the command below checks both configured image tags on GHCR and
recreates services whose images changed. Keep Docker signed in for private images.

```bash
docker compose up -d
```

Runs and the experiment queue do not live in these containers: each run is driven by a PBS
job on MetaCentrum (its conductor), the queue by another, and both go on while the
containers are recreated or this machine is off. Recreating `cj-frontend` interrupts only a
submission in flight, open notebook tunnels and a re-analysis or mainnet synchronization it
is waiting on. The same holds for a second installation over the same bucket and login: it
shows the same queue and the same runs, and needs its own Kerberos login. A run's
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
- Data lives in Docker volumes: `lab-runs` (the Lab's run records), `lab-downloads`
  (downloaded runs), `scenarios` (your scenario catalogue, empty at first; `LAB_SCENARIOS_DIR`
  mounts a directory of this machine instead, with the layout of coinjoin-scenarios), `frontend-home` (the frontend's run directories), `frontend-runs` (the
  pipeline's run directories), `frontend-ticket`.
