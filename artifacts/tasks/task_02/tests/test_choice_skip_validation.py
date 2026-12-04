import click
from click.testing import CliRunner
from click.types import Choice


def test_choice_skip_validation():
    choice_type = Choice(["foo", "bar"], skip_validation=True)
    assert choice_type.to_info_dict()["skip_validation"] is True

    @click.command()
    @click.option("--val", type=Choice(["foo", "bar"], skip_validation=True))
    def cli(val):
        click.echo(val)

    runner = CliRunner()
    result = runner.invoke(cli, ["--val", "baz"])
    assert result.exit_code == 0
    assert result.output.strip() == "baz"


def test_choice_skip_validation_shell_completion():
    choice_type = Choice(["foo", "bar"], skip_validation=True)
    ctx = click.Context(click.Command("test"))
    param = click.Option(["--val"], type=choice_type)
    completions = choice_type.shell_complete(ctx, param, "fo")
    assert len(completions) == 1
    assert completions[0].value == "foo"