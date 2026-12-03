import re
import pytest
import click
from click.testing import CliRunner


def test_regex_import_and_repr():
    regex_type = click.Regex(r"a+")
    assert isinstance(regex_type, click.ParamType)
    assert repr(regex_type) == "Regex('a+')"
    assert regex_type.name == "regex"


def test_regex_basic_matching(runner):
    @click.command()
    @click.option("--code", type=click.Regex(r"[A-Z]{3}-\d{3}"))
    def cli(code):
        click.echo(f"code: {code}")

    result = runner.invoke(cli, ["--code", "ABC-123"])
    assert not result.exception
    assert result.output == "code: ABC-123\n"

    result = runner.invoke(cli, ["--code", "abc-123"])
    assert result.exit_code != 0
    assert "'abc-123' is not a valid value for pattern '[A-Z]{3}-\\\\d{3}'." in result.output


def test_regex_precompiled_pattern(runner):
    compiled = re.compile(r"^\d{2}$")

    @click.command()
    @click.option("--num", type=click.Regex(compiled))
    def cli(num):
        click.echo(f"num: {num}")

    result = runner.invoke(cli, ["--num", "42"])
    assert not result.exception
    assert result.output == "num: 42\n"

    result = runner.invoke(cli, ["--num", "421"])
    assert result.exit_code != 0
    assert "'421' is not a valid value for pattern '^\\\\d{2}$'." in result.output


@pytest.mark.parametrize(
    ("group", "input_val", "expected"),
    [
        (1, "v1.2", "1"),
        ("minor", "v1.2", "2"),
        (0, "v1.2", "v1.2"),
        (None, "v1.2", "v1.2"),
    ],
)
def test_regex_capture_groups(runner, group, input_val, expected):
    @click.command()
    @click.option("--ver", type=click.Regex(r"v(?P<major>\d+)\.(?P<minor>\d+)", group=group))
    def cli(ver):
        click.echo(f"ver: {ver}")

    result = runner.invoke(cli, ["--ver", input_val])
    assert not result.exception
    assert result.output == f"ver: {expected}\n"


def test_regex_custom_message(runner):
    @click.command()
    @click.option(
        "--token",
        type=click.Regex(
            r"tok_[0-9a-f]+",
            message="Custom error for {value!r} with pattern {pattern}",
        ),
    )
    def cli(token):
        click.echo(token)

    result = runner.invoke(cli, ["--token", "bad-token"])
    assert result.exit_code != 0
    assert "Custom error for 'bad-token' with pattern tok_[0-9a-f]+" in result.output


def test_regex_to_info_dict():
    regex_type = click.Regex(r"foo-\d+", group=1)
    info = regex_type.to_info_dict()
    assert info["name"] == "regex"
    assert info["pattern"] == "foo-\\d+"
    assert info["group"] == 1


def test_regex_metavar_and_help(runner):
    @click.command()
    @click.option("--item", type=click.Regex(r"\w+"))
    def cli(item):
        pass

    result = runner.invoke(cli, ["--help"])
    assert not result.exception
    assert "--item REGEX" in result.output
