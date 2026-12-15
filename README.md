# coinjoin-lab-deploy

One Compose project runs the Scenario Lab and its frontend from published images
or from local source checkouts. Run all Compose commands in `coinjoin-lab-deploy`.

Use `COMPOSE_PROFILES=prod` (default) for published images or `dev` for local
builds and live sources. Both use [the same sign-in rules](GETTING_STARTED.md#optional-automatic-sign-in).

Set exactly one value in `.env`. The file uses that value to select a service
definition through `extends`, so a CLI `--profile` flag alone cannot switch modes.
Both use `docker compose up -d` and keep the service names `lab` and `frontend`.
Development can still submit real jobs. See [Local development](#local-development)
before migrating an existing checkout.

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

- Docker with Compose, IPv6 connectivity (MetaCentrum's PBS server has no IPv4 address),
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

Both profiles mount the catalogue at `/workspace/coinjoin-scenarios` outside the Lab checkout.
Set `LAB_SCENARIOS_DIR=../coinjoin-scenarios` in `.env` to use a sibling catalogue in
production. This is already the default for development.

Keep the `scenario-lab`, `cj-frontend`, `coinjoin-pipeline`, `coinjoin-explorer`
and `coinjoin-scenarios` checkouts beside this repository. Use `.env.example` here
as the starting point. For an existing installation, transfer your settings from
`scenario-lab/.env` and keep the original Compose project name so the ticket,
home and pipeline volumes remain attached.

```dotenv
COMPOSE_PROFILES=dev
COMPOSE_PROJECT_NAME=scenario-lab
```

Keep using the site file in `../scenario-lab/site/` for both containers and
native Lab commands. Development uses the host's `/etc/krb5.conf` by default.
The old `LAB_BIND` setting is ignored. Both profiles now publish the port on
loopback by default. Keep the existing paths for runs, downloads, the catalogue and
the MCP directory. Relative paths resolve from this deployment directory.

```sh
docker compose config --quiet
docker compose up -d
```

Use the same sign-in steps as above. Compose builds
the Lab's `dev` target and the local pipeline runtime used by `cj-frontend`.
The Lab, Explorer and pipeline use the live checkouts. Rebuild the frontend
after changing its code or pipeline dependencies. Renew the Lab's anonymous
dependency volume after changes to `package-lock.json` with
`docker compose up -d --build --no-deps -V lab`.

For the first switch, wait for active local submissions, workers and notebook
tunnels to finish. Run `up` directly with the existing project name. Do not
remove the volumes. The socket remains at `../scenario-lab/.frontend-container/frontend.sock`.

To check both configurations locally, run `python3 -B tests/test_compose.py`.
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

In `prod`, each start checks both configured image tags on GHCR and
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

For a rollback in `prod`, use the `versions.env` from a revision whose check
passed. Clear exported tag overrides in the shell first. After local submissions
and notebook sessions finish, run:

```sh
unset LAB_TAG FRONTEND_TAG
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
