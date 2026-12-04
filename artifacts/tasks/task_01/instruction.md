# Add custom error hook or message handler in ClickException

- **Task ID**: `task_01`
- **Repository**: `pallets/click` (https://github.com/pallets/click)
- **Base Commit**: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`
- **Difficulty**: `easy`

## Description

Enhance click.exceptions.ClickException to support a custom message formatting callback or attribute so applications can intercept or customize how exception messages are displayed via ClickException.show().

## Rationale

Allows downstream applications to wrap or format exception text consistently without needing custom subclassing for every exception type.

## Requirements

- Modify click.exceptions.ClickException to accept an optional format_func parameter in its __init__ method.
- Ensure ClickException.format_message() utilizes this custom formatter if provided.

## Acceptance Criteria

- Raising a ClickException initialized with a custom format_func prints the formatted message correctly.
- Existing tests for ClickException and subclasses continue to pass.

## Affected Files

- `src/click/exceptions.py`

## Environment Notes

- The `pallets/click` repository is checked out at `/app` on commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`.
- An editable installation of `click` and `pytest` are pre-installed in the environment.
- Implement the requested changes cleanly without breaking existing Click functionality.
