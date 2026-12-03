import pytest
import click
from click.testing import CliRunner


def test_mutually_exclusive_group_string(runner):
    @click.command()
    @click.option("--api-key", mutually_exclusive="auth")
    @click.option("--oauth-token", mutually_exclusive="auth")
    def cli(api_key, oauth_token):
        click.echo("Success")

    # Only one provided should succeed
    result = runner.invoke(cli, ["--api-key", "secret"])
    assert result.exit_code == 0
    assert result.output == "Success\n"

    result = runner.invoke(cli, ["--oauth-token", "token"])
    assert result.exit_code == 0
    assert result.output == "Success\n"

    # Both provided should fail with exact error message
    result = runner.invoke(cli, ["--api-key", "secret", "--oauth-token", "token"])
    assert result.exit_code != 0
    assert "Error: --api-key and --oauth-token are mutually exclusive." in result.output


def test_mutually_exclusive_list_reference(runner):
    @click.command()
    @click.option("--foo", mutually_exclusive=["--bar"])
    @click.option("--bar")
    def cli(foo, bar):
        click.echo("Success")

    # Neither provided (defaults only) should succeed
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert result.output == "Success\n"

    # Only one provided should succeed
    result = runner.invoke(cli, ["--foo", "a"])
    assert result.exit_code == 0

    result = runner.invoke(cli, ["--bar", "b"])
    assert result.exit_code == 0

    # Both provided should fail
    result = runner.invoke(cli, ["--foo", "a", "--bar", "b"])
    assert result.exit_code != 0
    assert "Error: --foo and --bar are mutually exclusive." in result.output


def test_mutually_exclusive_ignores_defaults(runner):
    @click.command()
    @click.option("--foo", default="default-foo", mutually_exclusive="group")
    @click.option("--bar", default="default-bar", mutually_exclusive="group")
    def cli(foo, bar):
        click.echo(f"foo={foo} bar={bar}")

    # When both take defaults, mutual exclusivity validation must ignore them
    result = runner.invoke(cli, [])
    assert result.exit_code == 0
    assert result.output == "foo=default-foo bar=default-bar\n"

    # Providing one explicitly alongside a default option should fail because
    # the default option is also part of the group (or check that providing
    # an explicit option when another has a default triggers or doesn't trigger
    # depending on whether default is considered 'provided').
    # Requirement 4: "Mutual exclusivity validation must ignore options that only take their default values"
    # So if neither is explicitly passed by user, it passes. If user passes --foo, --bar takes default,
    # --bar's source is DEFAULT, so it is ignored, and only --foo is explicitly provided.
    result = runner.invoke(cli, ["--foo", "custom"])
    assert result.exit_code == 0
    assert "foo=custom" in result.output


def test_mutually_exclusive_three_options(runner):
    @click.command()
    @click.option("--a", mutually_exclusive="grp")
    @click.option("--b", mutually_exclusive="grp")
    @click.option("--c", mutually_exclusive="grp")
    def cli(a, b, c):
        click.echo("Success")

    # Providing two of them should fail referencing the two provided
    result = runner.invoke(cli, ["--a", "1", "--c", "3"])
    assert result.exit_code != 0
    assert "Error: --a and --c are mutually exclusive." in result.output


def test_mutually_exclusive_environment_variable(runner, monkeypatch):
    monkeypatch.setenv("CLI_API_KEY", "env-secret")
    monkeypatch.setenv("CLI_OAUTH_TOKEN", "env-token")

    @click.command()
    @click.option("--api-key", envvar="CLI_API_KEY", mutually_exclusive="auth")
    @click.option("--oauth-token", envvar="CLI_OAUTH_TOKEN", mutually_exclusive="auth")
    def cli(api_key, oauth_token):
        click.echo("Success")

    result = runner.invoke(cli, [])
    assert result.exit_code != 0
    assert "Error: --api-key and --oauth-token are mutually exclusive." in result.output


def test_mutually_exclusive_default_map(runner):
    @click.command()
    @click.option("--api-key", mutually_exclusive="auth")
    @click.option("--oauth-token", mutually_exclusive="auth")
    def cli(api_key, oauth_token):
        click.echo("Success")

    with pytest.raises(click.UsageError) as exc_info:
        cli.make_context("cli", [], default_map={"api_key": "s", "oauth_token": "t"})
    assert "--api-key and --oauth-token are mutually exclusive" in str(exc_info.value)


def test_mutually_exclusive_help_unaffected(runner):
    @click.command()
    @click.option("--api-key", mutually_exclusive="auth", help="API Key.")
    @click.option("--oauth-token", mutually_exclusive="auth", help="OAuth Token.")
    def cli(api_key, oauth_token):
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "--api-key" in result.output
    assert "--oauth-token" in result.output
    assert "mutually exclusive" not in result.output.lower()
