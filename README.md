# saas

A small Django site (tasks, sign-in, a streamed summary, an upgrade) used to test how [apx](https://marsapi.net) sits in
front of a real server. All data is made up, and the site has a few deliberate web weaknesses; do not copy it as an
example of safe view code. The repository around it is meant to be set up well.

One image runs as four services on one server, one per way a visitor can arrive:

| Service | Address | In front | Port on the server |
| --- | --- | --- | --- |
| `pg.prod.saas` | `https://saas.<sites zone>` | Cloudflare's proxy, which connects over HTTP | 8080 |
| `pg.prod.saas-tunnel` | `https://saas-tunnel.<sites zone>`, `https://staff-saas-tunnel.<sites zone>` | A Cloudflare tunnel | none |
| `pg.prod.saas-nginx` | `https://saas-nginx.<sites zone>`, `https://staff-saas-nginx.<sites zone>` | nginx on the server | 443 and 80 (nginx), 8002 behind it |
| `pg.prod.saas-direct` | `http://saas-direct.<sites zone>:8081` | Nothing | 8081 |

`staff-…` addresses need an apx sign-in. `pg.prod.saas-direct` serves only `/pg/health` and `/pg/whoami`
(`PLAYGROUND_DIRECT=1`), since nothing encrypts its traffic. Beside them run Postgres as `pg.prod.saas-db` and the tunnel's
`cloudflared` as `pg.prod.saas-cloudflared`.

## How a change goes live

1. A pull request needs two checks: `scan` ([scan.yml](.github/workflows/scan.yml)) and apx's
   `apx-github-actions / scan` ([apx-github-actions.yml](.github/workflows/apx-github-actions.yml)).
2. A push to any branch builds, pushes and attests both images to the customer AWS account's public ECR registry, with
   GitHub's signature and apx's ([build.yml](.github/workflows/build.yml)). The job signs in to AWS with GitHub's own
   token (the role `playground-saas-publish`), so no key is stored.
3. On `main`, [deploy.yml](.github/workflows/deploy.yml) checks the attestations, then one GitHub-hosted job behind the
   environment `production` (deployments from `main` only, no reviewer) publishes the release: a tiny image, tag
   `production` of `playground-saas`, that holds [the Compose project](deploy/compose.yaml) and the two image digests.
   It signs the release with its GitHub identity (Sigstore's `cosign`, no key) and leaves apx a deploy note.
4. On any other branch, build.yml publishes a preview release, tag `preview`, with
   [compose-preview.yaml](deploy/compose-preview.yaml): the branch's app as `pg.prod.saas-preview` at
   `saas-preview.<sites zone>`, beside production and on its database. The last pushed branch wins.
5. The server looks at both tags every minute ([pull.sh](deploy/pull.sh), started by `saas-pull.timer`). It takes a
   production release only with a signature of `deploy.yml` on `main` of this repository, a preview only with one of
   `build.yml` on a branch, then pulls the images and restarts that Compose project.

**Why the server pulls.** No secret is stored on either side: the jobs push with an AWS session of that run, and the
server reads a public registry and checks a signature against public keys. Only the job of `deploy.yml` on `main` can
sign a production release, so moving the tag by other means changes nothing on the server. A runner on the server would
have kept a GitHub credential there and given workflow jobs root on it. What it costs: the workflow is green before the
server has restarted (`journalctl -u saas-pull` on the server has the result), and an older release is accepted again if
somebody with registry write access moves the tag back to it.

Roll back by running **Deploy** by hand with an earlier pair of image digests (an earlier run's log has them).

## Repository settings

Applied by the playground's Terraform, not by hand:

| Setting | Value |
| --- | --- |
| Visibility | Public: a free organization enforces the rules below only there |
| Ruleset on `main` | A pull request with 1 approval, stale approvals dismissed, the last push approved by someone else; required checks `scan` and `apx-github-actions / scan` (from GitHub Actions), branch up to date; no force push, no deletion. Bypass: organization admins only, because publishing the baseline force-pushes `main` |
| Tag `baseline` | Only organization admins may create, move or delete it |
| Environment `production` | Deployments from `main` only; no reviewer, since agents drive the playground alone |
| Actions, permissions | Default token read-only; Actions may not approve pull requests; only GitHub's actions, `docker/*`, `aws-actions/*` and `apx-dist/*`; full commit SHA required |
| Runners | GitHub's only |
| Images | `playground-saas` and `playground-saas-db` in the customer AWS account's public ECR registry (infra/aws/registry.tf) |
| Variables | `APX_ZONE` (the apx installation's domain), `AWS_REGION`, `SAAS_REGISTRY`, `AWS_PUBLISH_ROLE` |
| Secrets | None |

## What the server must have

Set up once, when the server is made (x64, systemd):

- Docker Engine with the Compose plugin; `pull.sh` as `/usr/local/sbin/saas-pull` (root, `0755`), `saas-pull.service` and
  `saas-pull.timer` in `/etc/systemd/system`, and `/etc/saas/pull.conf` with `SAAS_REPOSITORY`, `APX_ZONE` and `SITES_ZONE`.
- `apx-hostd`, approved into the fleet `pg-prod`, which every service here lists, so each has its own
  `/run/apx-hostd-services/<service>/host.jwt`; its container binds that directory, and only it, at `/run/apx-identity`.
- `apx-launch` as `/usr/local/bin/apx-launch`, which the Compose project lends to Cloudflare's image.
- For each of the six services, `/etc/apx/<service>.credential`, owner root, mode `0400`, in a root-owned `/etc/apx`,
  holding `host:apx-stage:<service>` (not a secret).
- Cloudflare's tunnel, which sends both its host names to `http://saas-tunnel:8000`. Its token is not on the server.
- nginx with [the site's file](deploy/nginx/saas-nginx.conf.template) and certbot's certificate.
- The provider's firewall: 80, 443 and 8081 from anywhere, 8080 from Cloudflare's ranges only, nothing else (8002 is
  open on every interface behind it). Cloudflare needs an origin rule for `saas.<sites zone>` to port 8080 and SSL mode
  Flexible for that name.

## What apx must have

In the environment `pg.prod`, before the first deploy:

| Object | For |
| --- | --- |
| The six services, all allowed to sign in with the host (`authMethods` includes `workload`) | |
| Fronts: `cloudflare`, `tunnel`, `proxies` with `trustedProxies` `127.0.0.1/32`, `direct` | In the order of the table above |
| Read values `DATABASE_URL` = `postgresql://app:<password>@db:5432/app?sslmode=disable` and `SEARCH_DATABASE_URL`, the same with the role `playground_search` and another password (letters, digits, `_` and `-` only) | The four site services and `saas-db` |
| Read value `DJANGO_SECRET_KEY` | The four site services |
| Read value `TUNNEL_TOKEN`, the tunnel's token | `saas-cloudflared` only |
| Crypto keys in the slots `passwords` (type `password`) and `signing` (type `secret`) | The four site services |
| Proxy grants of `custom-llm` and `custom-pay` | The four site services |
| Staff sites for the two `staff-…` addresses | |

Postgres takes its passwords at its first start. After changing one, remove the volume `saas_data` and deploy again.

## Planted for apx's feature checks

Besides the web weaknesses of the site itself, two pieces of bad code are here on purpose, each one contained by apx:

- `GET /pg/beacon` phones home to `https://example.com/` on every request, as a bad dependency would. With the
  service's egress lock in block mode (`pg.prod.saas-tunnel`, which has `NET_ADMIN` for it) the connection is refused
  and apx lists the destination.
- A provider key "left in the code" (`tasksite/legacy_settings.py` in the decoy's label): the value is an apx decoy,
  made fresh by each check run rather than committed, so whoever uses it is refused and raises a critical alert.
