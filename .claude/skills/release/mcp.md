# MCP release

- **Release:** release-please opens the release PR on each push to main. Merging it tags `vX.Y.Z`, and the tag runs `build_and_push.yml` (image `ghcr.io/radiant-network/radiant-mcp`).
- **Deploy:** the MCP is not deployed in qlin prod yet: `apps/radiant-mcp/deployment.yaml` exists but Flux does not apply it: it needs a `fluxcd/radiant-mcp.yml` (like `radiant-api.yml`) listed in `fluxcd/kustomization.yaml`. Once it is, the infra PR sets the image tag in the deployment. Check with the user where the MCP runs (QA, CHOP) before deploying anything.
- **Checks:** the deployment rolled out with the new tag; one tool call through LibreChat with the user's JWT.
