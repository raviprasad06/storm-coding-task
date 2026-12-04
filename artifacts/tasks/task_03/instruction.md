# Add max_content_width support to HelpFormatter

- **Task ID**: `task_03`
- **Repository**: `pallets/click` (https://github.com/pallets/click)
- **Base Commit**: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`
- **Difficulty**: `easy`

## Description

Expose and respect an explicit maximum wrapping constraint in click.formatting.HelpFormatter when wrapping paragraphs or sections, complementing the existing width and max_width attributes.

## Rationale

Improves formatting control for customized CLI help generation under varying terminal window dimensions.

## Requirements

- Ensure HelpFormatter respects an optional max_width or constraint parameter during text wrapping operations in formatting.py.
- Update wrap_text function in src/click/formatting.py to correctly handle width bounds.

## Acceptance Criteria

- HelpFormatter correctly caps line lengths at max_width when configured.
- All existing help formatting tests pass successfully.

## Affected Files

- `src/click/formatting.py`

## Environment Notes

- The `pallets/click` repository is checked out at `/app` on commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`.
- An editable installation of `click` and `pytest` are pre-installed in the environment.
- Implement the requested changes cleanly without breaking existing Click functionality.
