# Add skip_validation parameter to Choice parameter type

- **Task ID**: `task_02`
- **Repository**: `pallets/click` (https://github.com/pallets/click)
- **Base Commit**: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`
- **Difficulty**: `medium`

## Description

Add a skip_validation boolean parameter to click.types.Choice. When set to True, the choice type accepts any input value provided by the user while preserving the completion and documentation behaviors of Choice.

## Rationale

Enables flexible options or arguments that provide suggestions or completions via Choice, but also permit arbitrary custom inputs.

## Requirements

- Update click.types.Choice.__init__ to accept skip_validation: bool = False.
- Modify Choice.convert() to return the value directly without raising BadParameter when skip_validation is True.

## Acceptance Criteria

- Passing an unlisted string to an option using Choice(..., skip_validation=True) succeeds and returns the string.
- Shell completion for the choice option still suggests the configured choices.

## Affected Files

- `src/click/types.py`

## Environment Notes

- The `pallets/click` repository is checked out at `/app` on commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`.
- An editable installation of `click` and `pytest` are pre-installed in the environment.
- Implement the requested changes cleanly without breaking existing Click functionality.
