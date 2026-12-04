# Add total progress customization to ProgressBar render_finish

- **Task ID**: `task_05`
- **Repository**: `pallets/click` (https://github.com/pallets/click)
- **Base Commit**: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`
- **Difficulty**: `medium`

## Description

Add an option to click._termui_impl.ProgressBar to control whether the progress bar prints a newline or a custom finish message string upon completion via render_finish().

## Rationale

Gives developers finer control over terminal output cleanup when progress bars finish executing in scripts.

## Requirements

- Update ProgressBar.__init__ in src/click/_termui_impl.py to accept finish_message: str | None = None and store self.finish_message.
- Modify ProgressBar.render_finish() in src/click/_termui_impl.py to write self.finish_message (followed by a newline if needed) to self.file when provided and not hidden on a TTY.
- Update click.progressbar() and its @t.overload signatures in src/click/termui.py to accept finish_message: str | None = None and pass it to ProgressBar.

## Acceptance Criteria

- Calling click.progressbar(..., finish_message='Done!') or ProgressBar(..., finish_message='Done!') outputs 'Done!' when render_finish() completes on a TTY stream.
- Existing progress bar behavior remains unaltered when finish_message is None.

## Affected Files

- `src/click/_termui_impl.py`
- `src/click/termui.py`

## Environment Notes

- The `pallets/click` repository is checked out at `/app` on commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`.
- An editable installation of `click` and `pytest` are pre-installed in the environment.
- Implement the requested changes cleanly without breaking existing Click functionality.
