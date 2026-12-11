# Portal release

- **Release:** no release-please. Create the GitHub release `vX.Y.Z` on main (`gh release create vX.Y.Z --target main --generate-notes`, from `portal/`, with a go-ahead). The tag runs `build_and_push.yml`, which pushes the semver images to ghcr. Wait for it to pass.
- **Infra PR:** set the tag of `radiant-api` and `radiant-mysql-proxy` (`apps/radiant-api/deployment.yaml`), `radiant-worker` and `radiant-portal` (the UI, in `apps/radiant-portal-ui/`) under `kubernetes-manifests/`, on `ghcr.io` directly. Not `scripts/deploy-radiant.sh` (ECR mirror, `<sha>-<ts>` tags).
- **Order:** when an ETL release in the same window changes the StarRocks schema the portal reads, deploy the ETL first, then the portal. ETL upgrade steps that wait for the portal run after it.
- **Checks:** the 3 deployments rolled out with the new tag, and the portal loads for the user.
