# Add timeout support or non-blocking mode to click.getchar

- **Task ID**: `task_04`
- **Repository**: `pallets/click` (https://github.com/pallets/click)
- **Base Commit**: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`
- **Difficulty**: `hard`

## Description

Enhance click.termui.getchar to support an optional timeout parameter on supported platforms to allow non-blocking or timed-out key/character reads.

## Rationale

Enables interactive CLI tools to implement polling loops or exit on idle timeouts when waiting for single character user input.

## Requirements

- Update click.termui.getchar(echo: bool = False, timeout: float | None = None) -> str (and _getchar callable type) in src/click/termui.py to forward timeout to the underlying _termui_impl.getchar implementation.
- Update both the Windows and POSIX getchar(echo: bool, timeout: float | None = None) implementations in src/click/_termui_impl.py to return an empty string '' when no input arrives within timeout seconds (using msvcrt.kbhit() polling on Windows and select.select() on POSIX), while preserving blocking behavior when timeout is None.

## Acceptance Criteria

- Calling click.getchar(timeout=0.05) returns '' without blocking when no input is available on both Windows and POSIX.
- Normal interactive character input with timeout=None or available input works identically to existing behavior.

## Affected Files

- `src/click/termui.py`
- `src/click/_termui_impl.py`

## Environment Notes

- The `pallets/click` repository is checked out at `/app` on commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`.
- An editable installation of `click` and `pytest` are pre-installed in the environment.
- Implement the requested changes cleanly without breaking existing Click functionality.
