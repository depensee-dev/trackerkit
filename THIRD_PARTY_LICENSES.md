# Third-Party Licenses

This project depends on third-party open source libraries.

The table below lists direct runtime dependencies declared in `pyproject.toml`.
It is intended as a human-readable summary, not as a replacement for each
dependency's own license files or package metadata.

| Dependency | Version constraint | License | Source |
| --- | --- | --- | --- |
| `pydantic` | `>=2.12.5,<3.0.0` | MIT | https://github.com/pydantic/pydantic |
| `jira` | `>=3.10.5,<4.0.0` | BSD License | https://github.com/pycontribs/jira |
| `yandex-tracker-client` | `>=2.10,<3.0` | BSD License | https://github.com/yandex/yandex_tracker_client |
| `httpx` | `>=0.28.1,<1.0.0` | BSD-3-Clause | https://github.com/encode/httpx |
| `requests` | `>=2.32,<3.0` | Apache-2.0 | https://github.com/psf/requests |

For release or compliance checks, regenerate this list from the resolved
environment and review transitive dependencies separately.
