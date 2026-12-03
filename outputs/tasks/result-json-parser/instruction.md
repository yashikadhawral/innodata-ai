# Add `Result.json()` method to parse CLI output

Command-line applications frequently support JSON output modes (e.g., `--format=json`) to facilitate automation and structured data processing. Currently, when testing such applications using `click.testing.CliRunner`, developers must manually import `json` and call `json.loads(result.output)`. Adding a built-in `json()` method to the `Result` class simplifies test code and provides standardized, descriptive error messages when output is missing or malformed, mirroring the convenience found in libraries like `requests` or `httpx`.

## Requirements

1.  Add a new method `json` to the `click.testing.Result` class in `src/click/testing.py`.
2.  **Signature**: `def json(self, *, source: str = "stdout", **kwargs: t.Any) -> t.Any:`.
3.  The method must be keyword-only except for `self`.
4.  **Source Selection**:
    *   The `source` argument determines which attribute of the `Result` instance is parsed.
    *   Valid values for `source` are `"stdout"`, `"stderr"`, and `"output"`.
    *   If `source` is any other value, raise a `ValueError` with the message:
        `Invalid source '{source}', must be one of 'stdout', 'stderr', or 'output'.`
5.  **Empty Content Handling**:
    *   Before parsing, check the text content of the selected source.
    *   If the text is empty or contains only whitespace, raise a `ValueError` with the message:
        `Cannot parse JSON from empty {source}.` (where `{source}` is the value passed to the method).
6.  **JSON Parsing**:
    *   The method must use `json.loads` from the standard library to deserialize the string content.
    *   All `**kwargs` passed to `Result.json()` must be forwarded to `json.loads(text, **kwargs)`.
7.  **Error Handling**:
    *   If `json.loads` raises a `json.JSONDecodeError`, the method must catch it and raise a `ValueError` **from** the original error.
    *   The message for this `ValueError` must be exactly:
        `Could not decode JSON from {source}: {err}`
        where `{source}` is the source name used and `{err}` is the string representation of the caught `JSONDecodeError`.

## Example

```python
import click
from click.testing import CliRunner

@click.command()
@click.option("--name")
def hello(name):
    click.echo(f'{{"hello": "{name}"}}')

runner = CliRunner()
result = runner.invoke(hello, ["--name", "World"])

# Successful parsing
data = result.json()
print(data["hello"])  # World

# Parsing with kwargs
data = result.json(parse_float=float)

# Error on invalid source
try:
    result.json(source="stdin")
except ValueError as e:
    print(e)  # Invalid source 'stdin', must be one of 'stdout', 'stderr', or 'output'.
```

Existing behavior of the `Result` class and `CliRunner` must not change.
