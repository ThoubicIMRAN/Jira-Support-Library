# Docker image size

## Why the image was about 1 GB

Measured in a clean environment with only `requirements.txt` installed:

| Part | Size |
|---|---|
| Installed Python packages | 602 MB |
| Test folders shipped inside packages | 67 MB |
| Type stubs and C headers (build-time only) | 11 MB |
| Wheel files copied by the old separate `pip download` layer | 139 MB |

The old Dockerfile downloaded the wheels in one layer and installed them in the next. Deleting the
downloaded folder in a later step does not shrink the image, because the earlier layer keeps it.

## What the new Dockerfile does (no features removed)

1. Installs the dependencies and removes test folders, type stubs and headers in the same layer, so
   nothing deleted is kept in the image.
2. Checks that every runtime dependency still imports, and fails the build if not.
3. The `.dockerignore` keeps `docs/releases.json`, which the What's New page reads, and excludes the
   other documents, tests and archives.

The cleanup was tested on a copy of the environment: 602 MB became 527 MB, and the application's
dependency imports still succeeded.

## Expected result

About 130 MB (Python base) + 527 MB (packages) + a few MB (application) = roughly 660 MB, down from
about 1 GB. The size of the base image depends on the Python tag you use.

## Verify after building

    docker build -t jira-support-library:latest .
    docker image ls jira-support-library
    docker history --no-trunc jira-support-library:latest | head -20

The largest layer should now be the single dependency layer, with no separate download layer.
For a file-level breakdown, use `dive jira-support-library:latest`.

## Not changed

- The Postgres and Ollama images in `docker-compose.yml` are separate images and not part of this one.
  Ollama's size depends on the model you pull.
- Pandas, NumPy and PyArrow stay: Streamlit requires them. Plotly stays: the dashboard charts use it.
