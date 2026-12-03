# Add a `Regex` parameter type

CLI authors frequently need to validate strict string formats like custom IDs, semantic versions, or tokens without writing verbose custom callback functions. Add a built-in parameter type, `click.Regex`, that validates input strings against a compiled regular expression and optionally returns specific capture groups or named groups as the converted value.

## Requirements

1. Add a new parameter type class `Regex` to `click.types` and export it from the top-level package (`click`), so `click.Regex` works. It must be a subclass of `click.ParamType`.
2. Constructor signature: `Regex(pattern: str | re.Pattern[str], group: int | str | None = None, message: str | None = None)`.
   * `pattern`: A regular expression string or a pre-compiled `re.Pattern` object. It is stored compiled as a `re.Pattern` attribute named `pattern` (compiled via `re.compile(pattern)` if passed as a `str`).
   * `group`: Optional integer index or string name specifying which capture group to extract and return. If `None`, the full matched string is returned.
   * `message`: Optional custom error message format string used when validation fails.
3. Matching behavior:
   * Input is converted by matching against the pattern using `re.fullmatch(self.pattern, value)` (treating the string as the entire input). If `value` is not a string, it is converted to `str` via `str(value)`.
   * If a `group` is specified, extraction is performed on the match object via `match.group(self.group)`.
4. If the value does not match the pattern:
   * Raise `click.BadParameter`.
   * If a custom `message` was provided in `__init__`, it is used as the error message (with `.format(value=value, pattern=self.pattern.pattern)` available if formatting is used).
   * If no custom `message` is provided, the error message must be exactly:

     ```
     {value!r} is not a valid value for pattern {pattern!r}.
     ```

     where `{value!r}` is the `repr()` of the input value and `{pattern!r}` is the `repr()` of the pattern string (`self.pattern.pattern`).
5. `to_info_dict()` must include the keys `"pattern"` (the pattern string) and `"group"` (the group index, name, or `None`) in addition to the keys every parameter type reports.
6. The type's `name` attribute is `"regex"`, so help pages show the metavar `REGEX` for options using it, and `repr(click.Regex(r"a+"))` is `"Regex('a+')"`.

## Example

```python
import click

@click.command()
@click.option("--version-id", type=click.Regex(r"v(\d+)\.(\d+)"))
def cli(version_id):
    click.echo(f"Matched: {version_id}")
```

```
$ cli --version-id v1.2
Matched: v1.2
$ cli --version-id invalid
Error: Invalid value for '--version-id': 'invalid' is not a valid value for pattern 'v(\\d+)\\.(\\d+)'.
```

Do not change the behaviour of any existing parameter type.
