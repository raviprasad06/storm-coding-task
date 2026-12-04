import click
from click.exceptions import ClickException


def test_click_exception_custom_format_func(runner):
    @click.command()
    def cli():
        raise ClickException(
            "something went wrong",
            format_func=lambda msg: f"CUSTOM: {msg.upper()}"
        )

    result = runner.invoke(cli)
    assert result.exit_code == 1
    assert "Error: CUSTOM: SOMETHING WENT WRONG" in result.output
