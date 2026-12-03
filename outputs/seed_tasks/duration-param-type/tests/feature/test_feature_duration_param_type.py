import datetime

import pytest

import click


def _run(runner, value, **type_kwargs):
    @click.command()
    @click.option("--span", type=click.Duration(**type_kwargs))
    def cli(span):
        click.echo(repr(span.total_seconds()))

    return runner.invoke(cli, ["--span", value])


def test_exported_and_is_param_type():
    assert issubclass(click.Duration, click.ParamType)
    assert click.Duration().name == "duration"
    assert repr(click.Duration()) == "Duration"


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("90", 90.0),
        ("2.5", 2.5),
        ("45s", 45.0),
        ("2m", 120.0),
        ("1h30m", 5400.0),
        ("30m1h", 5400.0),
        ("1.5h", 5400.0),
        ("2d", 172800.0),
        ("1w2d", 777600.0),
        ("1H30M", 5400.0),
        ("  10m  ", 600.0),
    ],
)
def test_valid_values(runner, value, seconds):
    result = _run(runner, value)
    assert result.exit_code == 0, result.output
    assert float(result.output.strip()) == seconds


@pytest.mark.parametrize("value", ["", "abc", "-5", "1h 30m", "1h2h", "10x", "h", "1.h"])
def test_invalid_values(runner, value):
    result = _run(runner, value)
    assert result.exit_code == 2
    assert f"{value!r} is not a valid duration." in result.output


def test_convert_returns_timedelta_and_passthrough():
    duration = click.Duration()
    assert duration.convert("1m", None, None) == datetime.timedelta(minutes=1)
    span = datetime.timedelta(hours=3)
    assert duration.convert(span, None, None) is span


def test_bad_parameter_raised_directly():
    with pytest.raises(click.BadParameter, match="is not a valid duration"):
        click.Duration().convert("soon", None, None)


def test_min_bound(runner):
    result = _run(runner, "30s", min=datetime.timedelta(minutes=1))
    assert result.exit_code == 2
    assert "'30s' is shorter than the minimum duration of 0:01:00." in result.output
    ok = _run(runner, "1m", min=datetime.timedelta(minutes=1))
    assert ok.exit_code == 0, ok.output


def test_max_bound(runner):
    result = _run(runner, "3h", max=datetime.timedelta(hours=2))
    assert result.exit_code == 2
    assert "'3h' is longer than the maximum duration of 2:00:00." in result.output
    ok = _run(runner, "2h", max=datetime.timedelta(hours=2))
    assert ok.exit_code == 0, ok.output


def test_bounds_apply_to_timedelta_values():
    with pytest.raises(click.BadParameter, match="longer than the maximum"):
        click.Duration(max=datetime.timedelta(seconds=1)).convert(
            datetime.timedelta(seconds=5), None, None
        )


def test_help_metavar(runner):
    @click.command()
    @click.option("--span", type=click.Duration())
    def cli(span):
        pass

    result = runner.invoke(cli, ["--help"])
    assert "--span DURATION" in result.output


def test_info_dict():
    info = click.Duration(min=datetime.timedelta(seconds=1)).to_info_dict()
    assert info["min"] == datetime.timedelta(seconds=1)
    assert info["max"] is None
    assert info["name"] == "duration"
    assert info["param_type"] == "Duration"
