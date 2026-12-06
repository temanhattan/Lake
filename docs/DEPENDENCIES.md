# Dependency locks

CI installs only hash-pinned locks under locks/:

- requirements.lock covers runtime dependencies.
- requirements-dev.lock includes runtime, test, and audit dependencies from requirements-dev.txt.
- requirements-browser.lock covers the optional Playwright Python package from tests/browser/requirements.txt.

The locks target CPython 3.11 and 3.12 on Windows x64 and Ubuntu x64. All locked distributions have compatible wheels for those targets. MCP's pywin32 dependency is Windows-only (sys_platform == "win32" and Python below 3.14); the runtime and development lock entries preserve that marker so Ubuntu skips the Windows package.

## Refresh

Use a throwaway Python 3.11 environment outside the repository. From the repository root, create it and install only the approved compiler version and its required dependencies:

    $toolEnv = Join-Path $env:TEMP "lake-pip-tools"
    py -3.11 -m venv $toolEnv
    & (Join-Path $toolEnv "Scripts\python.exe") -m pip install --index-url https://pypi.org/simple pip-tools==7.7.0

Then compile from the repository root:

    & (Join-Path $toolEnv "Scripts\pip-compile.exe") --no-config --index-url https://pypi.org/simple --generate-hashes --allow-unsafe --output-file locks/requirements.lock requirements.txt
    & (Join-Path $toolEnv "Scripts\pip-compile.exe") --no-config --index-url https://pypi.org/simple --generate-hashes --allow-unsafe --output-file locks/requirements-dev.lock requirements-dev.txt
    & (Join-Path $toolEnv "Scripts\pip-compile.exe") --no-config --index-url https://pypi.org/simple --generate-hashes --output-file locks/requirements-browser.lock tests/browser/requirements.txt

When compiling on Windows, check that pywin32 remains marked sys_platform == "win32" and python_version < "3.14" in both runtime and development locks. pip-tools resolves the Windows marker in its current environment, so restore that marker on the pywin32 pin if it emits the pin unconditionally. Do not change the source requirements files.

Before committing refreshed locks, install them in a clean throwaway environment with python -m pip install --require-hashes -r locks/requirements-dev.lock (and the browser lock when needed), run python -m pip check and the full test suite, and let the Windows/Ubuntu Python 3.11/3.12 CI matrix validate platform installs. CI runs pip-audit and license reporting from the development lock.
