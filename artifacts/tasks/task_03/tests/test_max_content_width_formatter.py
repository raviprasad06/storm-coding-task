import click


def test_help_formatter_max_content_constraint():
    formatter = click.HelpFormatter(width=120, max_content_width=60)
    assert formatter.width == 60

    formatter2 = click.HelpFormatter(width=40, max_content_width=60)
    assert formatter2.width == 40

    formatter3 = click.HelpFormatter(width=None, max_width=100, max_content_width=70)
    assert formatter3.width <= 70
