import pytest
import click
from click.testing import CliRunner


def test_confirm_default_is_abort_true_with_default_false_accepts_empty_raises_abort(runner):
    @click.command()
    def cli():
        click.confirm("Continue?", default=False, default_is_abort=True)

    result = runner.invoke(cli, input="\n", standalone_mode=False)
    assert isinstance(result.exception, click.Abort)


def test_confirm_default_is_abort_true_with_default_true_accepts_empty_raises_abort(runner):
    @click.command()
    def cli():
        click.confirm("Continue?", default=True, default_is_abort=True)

    result = runner.invoke(cli, input="\n", standalone_mode=False)
    assert isinstance(result.exception, click.Abort)


def test_confirm_default_is_abort_false_accepts_empty_returns_default(runner):
    @click.command()
    def cli():
        val = click.confirm("Continue?", default=False, default_is_abort=False)
        click.echo(f"val={val}")

    result = runner.invoke(cli, input="\n")
    assert result.exit_code == 0
    assert result.output.strip().endswith("val=False")


@pytest.mark.parametrize("default", [True, False])
def test_confirm_default_is_abort_true_with_none_default_reprompts_on_empty(runner, default):
    @click.command()
    def cli():
        val = click.confirm("Continue?", default=None, default_is_abort=True)
        click.echo(f"val={val}")

    # Providing empty input first should re-prompt, then "y" should result in True
    result = runner.invoke(cli, input="\n\ny\n")
    assert result.exit_code == 0
    assert result.output.strip().endswith("val=True")


@pytest.mark.parametrize("user_input", ["y", "yes", "Y", "YES"])
def test_confirm_default_is_abort_true_explicit_yes_returns_true(runner, user_input):
    @click.command()
    def cli():
        val = click.confirm("Continue?", default=False, default_is_abort=True)
        click.echo(f"val={val}")

    result = runner.invoke(cli, input=f"{user_input}\n")
    assert result.exit_code == 0
    assert result.output.strip().endswith("val=True")


@pytest.mark.parametrize("user_input", ["n", "no", "N", "NO"])
def test_confirm_default_is_abort_true_explicit_no_returns_false_when_abort_false(runner, user_input):
    @click.command()
    def cli():
        val = click.confirm("Continue?", default=True, default_is_abort=True, abort=False)
        click.echo(f"val={val}")

    result = runner.invoke(cli, input=f"{user_input}\n")
    assert result.exit_code == 0
    assert result.output.strip().endswith("val=False")


@pytest.mark.parametrize("user_input", ["n", "no", "N", "NO"])
def test_confirm_default_is_abort_true_explicit_no_raises_abort_when_abort_true(runner, user_input):
    @click.command()
    def cli():
        click.confirm("Continue?", default=True, default_is_abort=True, abort=True)

    result = runner.invoke(cli, input=f"{user_input}\n", standalone_mode=False)
    assert isinstance(result.exception, click.Abort)


@pytest.mark.parametrize("abort_flag", [True, False])
def test_confirm_default_is_abort_true_empty_input_always_raises_abort(runner, abort_flag):
    @click.command()
    def cli():
        click.confirm("Continue?", default=False, default_is_abort=True, abort=abort_flag)

    result = runner.invoke(cli, input="\n", standalone_mode=False)
    assert isinstance(result.exception, click.Abort)


def test_confirm_direct_function_call_default_is_abort(monkeypatch):
    monkeypatch.setattr("click.termui.visible_prompt_func", lambda *args, **kwargs: "")
    with pytest.raises(click.Abort):
        click.confirm("Prompt?", default=False, default_is_abort=True)


def test_confirm_direct_function_call_default_is_abort_none_default(monkeypatch):
    inputs = iter(["", "y"])
    monkeypatch.setattr("click.termui.visible_prompt_func", lambda *args, **kwargs: next(inputs))
    assert click.confirm("Prompt?", default=None, default_is_abort=True) is True
