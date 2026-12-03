# Add `default_is_abort` keyword argument to `confirm()`

Safety prompts (like "Are you sure you want to delete production? [y/N]") often want the default "No" action to be treated as an immediate abort rather than requiring the user to explicitly type "n". Add a `default_is_abort` keyword argument to `click.confirm()` so that pressing Enter when a default is configured automatically triggers the abort behaviour.

## Requirements

1. Update `click.confirm()` in `src/click/termui.py` to accept a new keyword argument `default_is_abort: bool = False`.
2. If `default_is_abort=True`, `default` is not `None`, and the user provides empty input (pressing Enter without typing anything, thereby accepting the default value), `confirm()` treats this selection of the default value as an abort action: it raises `click.Abort()`.
3. This behavior applies regardless of whether `abort=True` or `abort=False`. (When `abort=True`, negative answers or default aborts both raise `click.Abort()`; when `abort=False`, a negative answer normally returns `False`, but if `default_is_abort=True`, accepting the default via empty input raises `click.Abort()` instead of returning `False`).
4. If `default=None`, `default_is_abort` has no effect because empty input continues to re-prompt until valid input is given.
5. If explicit input is provided (e.g. typing `y`, `yes`, `n`, or `no`), `default_is_abort` does not trigger an abort; normal evaluation rules apply.

## Example

```python
import click

@click.command()
def cli():
    if click.confirm("Delete database?", default=False, default_is_abort=True):
        click.echo("Deleted!")
    else:
        click.echo("Cancelled!")

if __name__ == "__main__":
    cli()
```

```
$ python cli.py
Delete database? [y/N]: 
Aborted!
```

Do not change the behaviour of any existing arguments or functions when `default_is_abort` is not enabled or when non-empty input is received.
