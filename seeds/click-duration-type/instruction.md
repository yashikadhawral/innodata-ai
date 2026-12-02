# Add a `Duration` parameter type

Command-line tools often accept time spans such as timeouts, cache lifetimes or
retry intervals. Today click users have to accept a plain number and convert it
themselves. Add a built-in parameter type, `click.Duration`, that parses
human-friendly durations into `datetime.timedelta` objects.

## Requirements

1. Add a new parameter type class `Duration` to `click` and export it from the
   top-level package, so `click.Duration` works. It must be a subclass of
   `click.ParamType`.
2. Constructor: `Duration(min=None, max=None)`. `min` and `max` are optional
   `datetime.timedelta` bounds (inclusive). They are stored as the `min` and
   `max` attributes.
3. The converted value is always a `datetime.timedelta`.
4. Accepted input strings:
   * A plain non-negative number, interpreted as **seconds**: `"90"` → 90 seconds,
     `"2.5"` → 2.5 seconds.
   * One or more `<number><unit>` segments written together with no spaces, for
     example `"1h30m"`, `"2d"`, `"1.5h"`, `"1w2d"`, `"45s"`. Numbers may contain a
     decimal part. Units are case-insensitive:
     * `w` – weeks, `d` – days, `h` – hours, `m` – minutes, `s` – seconds.
   * Each unit may appear at most once in a value (`"1h2h"` is invalid). The
     order of segments does not matter (`"30m1h"` equals `"1h30m"`).
   * Leading and trailing whitespace around the whole value is ignored.
5. If the value is already a `datetime.timedelta`, it is returned unchanged
   (bounds are still checked).
6. Anything else is invalid: empty strings, negative numbers, unknown units,
   spaces between segments (`"1h 30m"`), repeated units, a unit without a number.
   Invalid values must fail with a `click.BadParameter` whose message is exactly:

   ```
   {value!r} is not a valid duration.
   ```

   where `{value!r}` is the `repr()` of the original value passed in.
7. Bounds (only checked for valid values):
   * shorter than `min` → fail with the message
     `{value!r} is shorter than the minimum duration of {min}.`
   * longer than `max` → fail with the message
     `{value!r} is longer than the maximum duration of {max}.`

   `{min}` / `{max}` are rendered with `str()` of the `timedelta`
   (for example `0:01:00`).
8. The type's `name` is `"duration"`, so help pages show the metavar `DURATION`
   for options using it, and `repr(click.Duration())` is `"Duration"`.
9. `to_info_dict()` must include the keys `"min"` and `"max"` (the bounds or
   `None`) in addition to the keys every parameter type reports.

## Example

```python
import datetime

import click

@click.command()
@click.option("--timeout", type=click.Duration(max=datetime.timedelta(hours=2)))
def cli(timeout):
    click.echo(int(timeout.total_seconds()))
```

```
$ cli --timeout 1h30m
5400
$ cli --timeout 3h
Error: Invalid value for '--timeout': '3h' is longer than the maximum duration of 2:00:00.
```

Do not change the behaviour of any existing parameter type.
