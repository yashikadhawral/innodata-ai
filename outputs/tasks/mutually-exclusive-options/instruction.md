# Add mutually exclusive options support

CLIs frequently feature alternative configuration modes or authentication mechanisms (such as `--api-key` versus `--oauth-token`) that cannot be supplied together. Add native, declarative support for mutually exclusive options so that Click automatically validates option groups and aborts with a clear usage error when multiple conflicting options are provided.

## Requirements

1. Add a `mutually_exclusive` keyword argument to `click.option` (forwarded to `Option.__init__` and stored on `Parameter.mutually_exclusive`).
   * `mutually_exclusive` can be a string group identifier (e.g., `@click.option("--foo", mutually_exclusive="auth")` and `@click.option("--bar", mutually_exclusive="auth")`). Options sharing the same group identifier are mutually exclusive.
   * `mutually_exclusive` can also be a sequence of option flag or parameter name strings (e.g., `@click.option("--foo", mutually_exclusive=["--bar"])`). Options declaring mutual exclusivity against each other's names or flags form mutually exclusive pairs.
2. During parameter processing and validation (`Command.parse_args`), check whether more than one option belonging to the same mutually exclusive group or pair has been provided by the user with a source strictly more explicit than `ParameterSource.DEFAULT` (i.e. `ctx.get_parameter_source(p.name) < ParameterSource.DEFAULT`).
3. If more than one option in a mutually exclusive group or pair is provided, Click must abort by raising a `click.UsageError` with an error message formatted as:

   ```
   Error: {opt1} and {opt2} are mutually exclusive.
   ```

   where `{opt1}` and `{opt2}` are the first option flags (or parameter names if flags are omitted) of the conflicting provided options.
4. Mutual exclusivity validation must ignore options that only take their default values (`ParameterSource.DEFAULT`). An option is considered provided if its source is strictly more explicit than `DEFAULT` (such as `COMMANDLINE`, `ENVIRONMENT`, `DEFAULT_MAP`, or `PROMPT`).
5. Help text formatting must remain clean: declaring options as mutually exclusive must not automatically alter help text or add formatting indicators.

## Example

```python
import click

@click.command()
@click.option("--api-key", mutually_exclusive="auth")
@click.option("--oauth-token", mutually_exclusive="auth")
def cli(api_key, oauth_token):
    click.echo("Success")
```

```
$ cli --api-key secret --oauth-token token
Error: --api-key and --oauth-token are mutually exclusive.
```

Do not change the behaviour of any existing options or parameters that do not use mutual exclusivity.
