from __future__ import annotations
import click
import click._termui_impl

def test_progressbar_custom_finish_message(runner, monkeypatch):
    monkeypatch.setattr(click._termui_impl, "isatty", lambda _: True)
    stream = io = __import__("io").StringIO()
    with click.progressbar(range(2), label="test", finish_message="All Done!", file=stream) as bar:
        for _ in bar:
            pass
    output = stream.getvalue()
    assert "All Done!" in output

def test_progressbar_class_custom_finish_message(runner, monkeypatch):
    monkeypatch.setattr(click._termui_impl, "isatty", lambda _: True)
    stream = __import__("io").StringIO()
    with click._termui_impl.ProgressBar(range(2), finish_message="Finished!", file=stream) as bar:
        for _ in bar:
            pass
    assert "Finished!" in stream.getvalue()
