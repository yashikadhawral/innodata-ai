# Add `min_values` and `max_values` keyword arguments to validate sequence parameter counts

When collecting multiple values (such as options with `multiple=True` or positional arguments with `nargs=-1`), developers often need to enforce length bounds such as "at least 1 argument" or "at most 5 tags". Currently, Click only enforces fixed `nargs` arity or presence checking via `required=True`, forcing developers to write repetitive validation boilerplate inside parameter callbacks.

Add `min_values` and `max_values` keyword arguments to parameters to automatically validate the length of sequence values.

## Requirements

1. **API**: `click.Parameter`, `click.Option`, `click.Argument`, `@click.option`, and `@click.argument` accept optional `min_values: int | None = None` and `max_values: int | None = None` keyword arguments.
2. **Attributes**: Parameter instances store the configured limits (or `None`) as attributes `min_values` and `max_values`.
3. **Constructor Validation**:
   - If `min_values is not None` and `min_values < 0`, parameter initialization raises `ValueError("min_values must be non-negative.")`.
   - If `max_values is not None` and `max_values < 0`, parameter initialization raises `ValueError("max_values must be non-negative.")`.
   - If both `min_values` and `max_values` are set and `min_values > max_values`, parameter initialization raises `ValueError("min_values cannot be greater than max_values.")`.
4. **Runtime Validation**:
   - Length validation is performed during `process_value` whenever the converted value is a sequence (`tuple` or `list`). If `value is None`, length validation is skipped.
   - If `len(value) < min_values`, a `click.BadParameter` exception is raised with the exact message:
     ```
     Requires at least {min_values} values, but received {len(value)}.
     ```
   - If `len(value) > max_values`, a `click.BadParameter` exception is raised with the exact message:
     ```
     Requires at most {max_values} values, but received {len(value)}.
     ```

## Example

```python
import click

@click.command()
@click.option("--tag", "-t", multiple=True, min_values=2, max_values=4)
def cli(tag):
    click.echo(f"Tags: {', '.join(tag)}")

if __name__ == "__main__":
    cli()
```

```
$ python cli.py -t python
Error: Invalid value for '--tag' / '-t': Requires at least 2 values, but received 1.

$ python cli.py -t a -t b -t c -t d -t e
Error: Invalid value for '--tag' / '-t': Requires at most 4 values, but received 5.

$ python cli.py -t release -t v1.0
Tags: release, v1.0
```

Do not change the behavior of parameters when `min_values` and `max_values` are not specified.
