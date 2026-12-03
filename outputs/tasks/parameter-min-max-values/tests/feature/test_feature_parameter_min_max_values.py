import pytest

import click


class CustomParameter(click.Parameter):
    def _parse_decls(self, decls, expose_value):
        return "baz", list(decls), []

    def add_to_parser(self, parser, ctx):
        pass


def test_parameter_attributes_defaults():
    opt = click.Option(["--foo"])
    arg = click.Argument(["bar"])
    param = CustomParameter(["--baz"])

    assert opt.min_values is None
    assert opt.max_values is None
    assert arg.min_values is None
    assert arg.max_values is None
    assert param.min_values is None
    assert param.max_values is None


def test_parameter_attributes_custom():
    opt = click.Option(["--foo"], min_values=2, max_values=5)
    arg = click.Argument(["bar"], min_values=1, max_values=3)
    param = CustomParameter(["--baz"], min_values=0, max_values=10)

    assert opt.min_values == 2
    assert opt.max_values == 5
    assert arg.min_values == 1
    assert arg.max_values == 3
    assert param.min_values == 0
    assert param.max_values == 10


def test_decorators_pass_min_max_values():
    @click.command()
    @click.option("--tag", "-t", multiple=True, min_values=2, max_values=4)
    @click.argument("files", nargs=-1, min_values=1, max_values=3)
    def cli(tag, files):
        pass

    tag_param = cli.params[0]
    files_param = cli.params[1]

    assert tag_param.min_values == 2
    assert tag_param.max_values == 4
    assert files_param.min_values == 1
    assert files_param.max_values == 3


@pytest.mark.parametrize(
    ("cls", "kwargs", "match_msg"),
    [
        (click.Option, {"min_values": -1}, "min_values must be non-negative."),
        (click.Argument, {"min_values": -5}, "min_values must be non-negative."),
        (click.Option, {"max_values": -1}, "max_values must be non-negative."),
        (click.Argument, {"max_values": -2}, "max_values must be non-negative."),
        (
            click.Option,
            {"min_values": 5, "max_values": 2},
            "min_values cannot be greater than max_values.",
        ),
        (
            click.Argument,
            {"min_values": 10, "max_values": 9},
            "min_values cannot be greater than max_values.",
        ),
    ],
)
def test_constructor_validation_invalid_bounds(cls, kwargs, match_msg):
    with pytest.raises(ValueError) as exc_info:
        if cls is click.Option:
            cls(["--foo"], **kwargs)
        else:
            cls(["foo"], **kwargs)

    assert str(exc_info.value) == match_msg


def test_constructor_validation_valid_equal_bounds():
    opt = click.Option(["--foo"], min_values=2, max_values=2)
    assert opt.min_values == 2
    assert opt.max_values == 2


def test_process_value_min_values_failure():
    opt = click.Option(["--tag"], multiple=True, min_values=2)
    ctx = click.Context(click.Command("test"))
    with pytest.raises(click.BadParameter) as exc_info:
        opt.process_value(ctx, ("a",))

    assert str(exc_info.value) == "Requires at least 2 values, but received 1."


def test_process_value_max_values_failure():
    opt = click.Option(["--tag"], multiple=True, max_values=3)
    ctx = click.Context(click.Command("test"))
    with pytest.raises(click.BadParameter) as exc_info:
        opt.process_value(ctx, ["a", "b", "c", "d"])

    assert str(exc_info.value) == "Requires at most 3 values, but received 4."


@pytest.mark.parametrize("sequence_type", [tuple, list])
def test_process_value_valid_sequence_length(sequence_type):
    opt = click.Option(["--tag"], multiple=True, min_values=1, max_values=3)
    ctx = click.Context(click.Command("test"))
    val = sequence_type(["a", "b"])
    res = opt.process_value(ctx, val)
    assert res == ("a", "b")


def test_process_value_none_skips_validation():
    opt = click.Option(["--tag"], min_values=2, max_values=4)
    ctx = click.Context(click.Command("test"))
    res = opt.process_value(ctx, None)
    assert res is None


def test_process_value_non_sequence_skips_validation():
    opt = click.Option(["--name"], min_values=10, max_values=20)
    ctx = click.Context(click.Command("test"))
    res = opt.process_value(ctx, "hello")
    assert res == "hello"


def test_cli_option_min_max_values(runner):
    @click.command()
    @click.option("--tag", "-t", multiple=True, min_values=2, max_values=4)
    def cli(tag):
        click.echo(f"Tags: {', '.join(tag)}")

    result = runner.invoke(cli, ["-t", "python"])
    assert result.exit_code != 0
    assert "Requires at least 2 values, but received 1." in result.output

    result = runner.invoke(cli, ["-t", "a", "-t", "b", "-t", "c", "-t", "d", "-t", "e"])
    assert result.exit_code != 0
    assert "Requires at most 4 values, but received 5." in result.output

    result = runner.invoke(cli, ["-t", "release", "-t", "v1.0"])
    assert result.exit_code == 0
    assert result.output == "Tags: release, v1.0\n"


def test_cli_argument_min_max_values(runner):
    @click.command()
    @click.argument("files", nargs=-1, min_values=1, max_values=2)
    def cli(files):
        click.echo(f"Files: {', '.join(files)}")

    result = runner.invoke(cli, [])
    assert result.exit_code != 0
    assert "Requires at least 1 values, but received 0." in result.output

    result = runner.invoke(cli, ["f1.txt", "f2.txt", "f3.txt"])
    assert result.exit_code != 0
    assert "Requires at most 2 values, but received 3." in result.output

    result = runner.invoke(cli, ["f1.txt", "f2.txt"])
    assert result.exit_code == 0
    assert result.output == "Files: f1.txt, f2.txt\n"
