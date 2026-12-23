# coinjoin-lab-deploy

One Compose project runs the Scenario Lab and its frontend from published images
or from local source checkouts. Run all Compose commands in `coinjoin-lab-deploy`.

By default both services use published images. To work on just one component,
set its source to `local` in `.env`.
For example, [developing Scenario Lab](#local-development) takes only
`LAB_SOURCE=local` and a checkout of `scenario-lab` beside this repository.
All source combinations use [the same sign-in rules](GETTING_STARTED.md#optional-automatic-sign-in)
and can submit real jobs.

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
a commit whose tests passed. The Lab sends its program with every request. Its
YAML, CLI calls and run layout must match the pipeline inside the frontend.
See [Checking a release and rolling back](#checking-a-release-and-rolling-back).

## What you need for published images

On MetaCentrum:

- an account with Kerberos (`<login>@META`),
- a Kubernetes namespace on the e-INFRA Rancher cluster, and its kubeconfig,
- a CESNET S3 bucket and an access key,
- the S3 credentials file and the kubeconfig in your MetaCentrum home, at the paths you put
  in the site file: PBS jobs read them there (the analyses the S3 key, the job that drives a
  run also the kubeconfig),
- access to the PBS queue named in the site file as `conductorQueue` (`oven`), where the
  job that drives a run and the job that ticks the experiment queue run.

By default the pipeline creates a temporary Kubernetes Secret for each run and
deletes it after upload. Only the [existing Secret mode](GETTING_STARTED.md#8-choose-the-kubernetes-s3-secret-mode)
requires a Secret in advance.

On this machine:

- Docker with Compose and network access to the PBS server for submissions,
- `~/.aws/credentials` with the S3 key (the profile named in the site file),
- the kubeconfig,
- access to the images: `docker login ghcr.io` with a token that can read packages.

The frontend image contains the Kerberos client; this repository supplies its public
MetaCentrum realm configuration in `config/krb5.conf`. No Kerberos installation or
`/etc/krb5.conf` setup is needed on your machine. To use a custom configuration, set
`KRB5_CONFIG_FILE` in `.env` to its path. Passwords and tickets are not part of this file;
the optional password lives in a separate directory.

## Start with published images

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
```

Open http://127.0.0.1:5173. For manual login run `docker exec -it cj-frontend cj-kinit`.
For automatic login, create `.secrets/kerberos/password` (one line, mode 0600).
Only the frontend mounts this directory. Use `cj-login` to sign in now and
`cj-logout` to stay signed out across restarts. See [the setup guide](GETTING_STARTED.md#optional-automatic-sign-in)
for commands and migration steps.

## Local development

Install the Docker Buildx plugin and use BuildKit when building locally.
This applies when `FRONTEND_SOURCE=local` or when both `LAB_SOURCE` and
`EXPLORER_SOURCE` are `local`. Published images and source mounts alone need
no builder. Check the installation before running Compose:

```sh
docker buildx version
docker buildx ls
```

If either command fails, install or enable Buildx for your Docker installation.
If the build reports an unsupported architecture with an empty value or ignores
`additional_contexts`, check that BuildKit is enabled (remove `DOCKER_BUILDKIT=0`).
The classic builder does not supply `TARGETARCH` or the extra contexts used for
the local pipeline runtime and Explorer checkout.

### Choose individual components

Follow the published-image setup above, including `./site/site.json`.
For example, to edit only Scenario Lab, put its checkout at `../scenario-lab`
and use these settings in `.env`:

```dotenv
LAB_SOURCE=local
FRONTEND_SOURCE=image
PIPELINE_SOURCE=image
EXPLORER_SOURCE=image
```

```sh
docker compose config --quiet
docker compose up -d
```

All four switches default to `image`. They can be combined freely. Only
components set to `local` need a checkout. Paths are relative to this repository.
Keep the same project name to reuse the data volumes, socket and ticket.

| Switch | What `local` does | Path setting and default |
| --- | --- | --- |
| `LAB_SOURCE` | Mounts the live Lab checkout. Vite reads the local UI and server. | `LAB_CHECKOUT_DIR=../scenario-lab` |
| `FRONTEND_SOURCE` | Builds `cj-frontend:local` from its Dockerfile. | `CJ_FRONTEND_CHECKOUT_DIR=../cj-frontend` |
| `PIPELINE_SOURCE` | Mounts the pipeline over the copy in either frontend. The run directory is configured separately. | `PIPELINE_CHECKOUT_DIR=../coinjoin-pipeline` |
| `EXPLORER_SOURCE` | Mounts the Explorer Python sources read-only over the copy in the Lab image. | `EXPLORER_CHECKOUT_DIR=../coinjoin-explorer` |

### Full local build

Set all four switches to `local` and run `docker compose up -d --build`.
The two pairs work independently.

- **Lab and Explorer.** With both local, Compose builds the Lab with its own
  npm and Python dependencies and uses the Explorer checkout as a build context.
  Otherwise it uses the published Lab image and mounts only the selected source.
  `EXPLORER_SOURCE_DIR` can override the live `cj_browser` directory. For a
  nonstandard repository location, set `EXPLORER_CHECKOUT_DIR` to its root.
- **Frontend and pipeline.** With both local, Compose builds the pipeline
  runtime before building the frontend. A local frontend alone uses its
  Dockerfile's pinned runtime. A local pipeline alone uses the Python
  dependencies in the published frontend.

Run `docker compose up -d` after switching sources or changing frontend code.
The Lab keeps `node_modules` in an anonymous volume when using a local checkout.
After changing its dependencies or switching the underlying image, refresh it
with `docker compose up -d --no-deps -V lab`. To return to published code,
set all four switches to `image`.

### Storage and migration

Source selection leaves the site, data and socket paths alone. By default both
services read `./site/site.json`, use the bundled Kerberos configuration on the
frontend and keep data and the socket in Docker volumes. To change only the
catalogue, set `LAB_SCENARIOS_DIR=../coinjoin-scenarios`. See [.env.example](.env.example)
for the other paths. Create writable host directories before starting Docker.

When upgrading, remove the old Compose profile setting from `.env` and the
shell. Existing published-image installations need no further changes.
For an existing all-local installation, keep the same `COMPOSE_PROJECT_NAME`
and any custom paths, including `LAB_MCP_FILES_DIR`. To reproduce the former
development defaults, use the following settings and adjust paths as needed.

```dotenv
LAB_SOURCE=local
FRONTEND_SOURCE=local
PIPELINE_SOURCE=local
EXPLORER_SOURCE=local
LAB_SITE_DIR=../scenario-lab/site
LAB_RUNS_HOST_DIR=../lab-runs
LAB_DOWNLOAD_HOST_DIR=../metacentrum-data
LAB_SCENARIOS_DIR=../coinjoin-scenarios
LAB_SCENARIOS_ACCESS=ro
FRONTEND_SOCKET_DIR=../scenario-lab/.frontend-container
PIPELINE_RUNS_HOST_DIR=../coinjoin-pipeline/coinjoin-runs
KRB5_CONFIG_FILE=/etc/krb5.conf
```

Wait for active local submissions, workers and notebook tunnels to finish
before the first switch. Run `docker compose config --quiet`, then
`docker compose up -d`. Keep the existing volumes.

To check all source combinations locally, run `python3 -B tests/test_compose.py`.
This optional test uses example settings in a temporary directory and never starts
containers. It requires the Docker Compose plugin and Python 3.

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

Each start checks GHCR for the services using published images. Compose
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

### Checking a release and rolling back

When using the published frontend, Compose passes the selected frontend and Lab
image references to the pipeline. The CLI carries them through the queue in
`pipeline_source.deployment_images`. A locally mounted Lab is excluded.
Use `versions.env` for exact deployment digests. A running container cannot
recover its original digest from today's value of a floating tag.

The default `latest` tags move independently. [versions.env](versions.env) records
one pair of full commit tags and image digests plus the pipeline commit inside
`cj-frontend`. Keep your account settings in `.env`. To propose a release, update
the pins together in a pull request and check **Deployment compatibility** before
merging.

The workflow checks Compose on every pull request and push to `main`.
It signs in to GHCR and tests the images only when `LAB_TAG` or `FRONTEND_TAG`
in `versions.env` changes, including a change to the digest. It compares the
proposed merge with the PR base, or the complete push with the previous tip of
`main`. Adding the file triggers the first check. Comments, line order and
`PIPELINE_REVISION` alone do not trigger downloads. Use **Run workflow** to
recheck the same pair manually. For private packages, grant this repository
Actions read access in both package settings.

To run the same checks locally with Python 3 and Docker signed in to GHCR:

```sh
python3 -B tests/test_compose.py
python3 -B tests/check_pair.py
```

The second check pulls the pinned images and checks their revision labels.
It runs disposable containers with networking off, the example site and no
deployment state. It compares the run layout, exercises the frontend's request
handler and passes two Lab-generated experiments to `cjp run --dry-run`.
When the Lab offers plan previews, it also validates both `cjp plan` replies
with the Lab's schema. The initial Lab pin predates previews. A pass covers
these interfaces only. It does not exercise sign-in or submit a remote job.

For a rollback, set all four sources to `image` and use the
`versions.env` from a revision whose check passed. Clear exported tag and
source overrides in the shell first. After local submissions
and notebook sessions finish, run:

```sh
unset LAB_TAG FRONTEND_TAG
unset LAB_SOURCE FRONTEND_SOURCE PIPELINE_SOURCE EXPLORER_SOURCE
docker compose --env-file .env --env-file versions.env up -d
```

Keep both flags on subsequent updates to stay on that pair. Plain
`docker compose up -d` follows `.env` again. This changes only the two services.
It leaves the volumes, queued jobs and workload image selections in place.

## Notes

- The page and MCP share one port and have no login. Leave `DANGEROUS_LAB_BIND`
  unset or empty for localhost only. To switch to a trusted LAN, set it in
  `.env` to this host's LAN address (e.g. `DANGEROUS_LAB_BIND=192.168.1.10`).
  This replaces the loopback binding. `0.0.0.0` publishes on all IPv4 interfaces.
  Apply either change with `docker compose up -d --no-deps --no-build lab`.
- Published deployments use Docker volumes for `lab-runs` (the Lab's run records), `lab-downloads`
  (downloaded runs), `scenarios` (your scenario catalogue, empty at first; `LAB_SCENARIOS_DIR`
  mounts a directory of this machine instead, with the layout of coinjoin-scenarios), `frontend-home` (the frontend's run directories), `frontend-runs` (the
  pipeline's run directories), `frontend-ticket`.
