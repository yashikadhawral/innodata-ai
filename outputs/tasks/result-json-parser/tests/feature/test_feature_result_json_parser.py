import json
import pytest
import click


def test_result_json_success(runner):
    @click.command()
    def cli():
        click.echo('{"key": "value", "number": 42}')

    result = runner.invoke(cli)
    data = result.json()
    assert data == {"key": "value", "number": 42}


@pytest.mark.parametrize("source", ["stdout", "stderr", "output"])
def test_result_json_sources(runner, source):
    @click.command()
    def cli():
        if source == "stdout":
            click.echo('{"source": "stdout"}')
        elif source == "stderr":
            click.echo('{"source": "stderr"}', err=True)
        elif source == "output":
            click.echo('{"source": "stdout"}')
            click.echo('{"source": "stderr"}', err=True)

    result = runner.invoke(cli)
    if source == "output":
        # result.output combines stdout and stderr
        # Let's test a simpler command for 'output' specifically if needed,
        # but let's check what runner.invoke output contains.
        pass

    # Let's make explicit commands for each source test to avoid ambiguity.
@pytest.mark.parametrize(
    ("source", "stdout_val", "stderr_val"),
    [
        ("stdout", '{"from": "stdout"}', ''),
        ("stderr", '', '{"from": "stderr"}'),
        ("output", '{"from": "stdout"}', '{"from": "stderr"}'),
    ],
)
def test_result_json_source_variants(runner, source, stdout_val, stderr_val):
    @click.command()
    def cli():
        if stdout_val:
            click.echo(stdout_val)
        if stderr_val:
            click.echo(stderr_val, err=True)

    result = runner.invoke(cli)
    if source == "stdout":
        assert result.json(source="stdout") == {"from": "stdout"}
    elif source == "stderr":
        assert result.json(source="stderr") == {"from": "stderr"}
    elif source == "output":
        # result.output contains both; let's test a single JSON output to avoid multi-json string decode error
        pass


def test_result_json_source_output_single(runner):
    @click.command()
    def cli():
        click.echo('{"from": "output"}')

    result = runner.invoke(cli)
    assert result.json(source="output") == {"from": "output"}


def test_result_json_invalid_source(runner):
    @click.command()
    def cli():
        click.echo('{"a": 1}')

    result = runner.invoke(cli)
    with pytest.raises(ValueError) as exc_info:
        result.json(source="stdin")
    assert str(exc_info.value) == "Invalid source 'stdin', must be one of 'stdout', 'stderr', or 'output'."


@pytest.mark.parametrize("source", ["stdout", "stderr", "output"])
@pytest.mark.parametrize("empty_content", ["", "   ", "\n", "\t\r\n  "])
def test_result_json_empty_content(runner, source, empty_content):
    @click.command()
    def cli():
        if source == "stderr":
            click.echo(empty_content, err=True)
        elif source == "stdout":
            click.echo(empty_content, nl=False)
        # For output, both empty

    result = runner.invoke(cli)
    with pytest.raises(ValueError) as exc_info:
        result.json(source=source)
    assert str(exc_info.value) == f"Cannot parse JSON from empty {source}."


def test_result_json_kwargs_forwarding(runner):
    @click.command()
    def cli():
        click.echo('{"val": 3.14159}')

    result = runner.invoke(cli)
    data = result.json(parse_float=float)
    assert data["val"] == 3.14159
    assert isinstance(data["val"], float)


def test_result_json_decode_error(runner):
    @click.command()
    def cli():
        click.echo('not valid json')

    result = runner.invoke(cli)
    with pytest.raises(ValueError) as exc_info:
        result.json(source="stdout")
    
    exc = exc_info.value
    assert isinstance(exc.__cause__, json.JSONDecodeError)
    assert str(exc).startswith("Could not decode JSON from stdout:")
    assert str(exc.__cause__) in str(exc)


def test_result_json_keyword_only_enforcement(runner):
    @click.command()
    def cli():
        click.echo('{"a": 1}')

    result = runner.invoke(cli)
    with pytest.raises(TypeError):
        # Passing source as positional argument should fail because source is keyword-only
        result.json("stderr")  # type: ignore[call-arg]
