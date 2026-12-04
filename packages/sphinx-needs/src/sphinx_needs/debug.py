"""
Contains debug features to track down
runtime and other problems with Sphinx-Needs
"""

from __future__ import annotations

import inspect
import json
import os.path
from collections.abc import Callable
from datetime import datetime
from functools import partial, wraps
from pathlib import Path
from timeit import default_timer as timer  # Used for timing measurements
from typing import Any, TypeVar

from sphinx.application import Sphinx

from sphinx_needs._jinja import render_template_string

TIME_MEASUREMENTS: dict[str, Any] = {}  # Stores the timing results
EXECUTE_TIME_MEASUREMENTS: bool = (
    False  # Will be used to de/activate measurements. Set during a Sphinx Event
)

START_TIME: float = 0.0

T = TypeVar("T", bound=Callable[..., Any])


def _callable_name(func: Callable[..., Any]) -> str:
    """A name for a measured callable, which need not have a ``__name__``.

    A ``functools.partial`` is named after what it wraps, a callable instance after its
    type; never its ``repr``, which would put memory addresses and bound arguments into
    the report.
    """
    name = getattr(func, "__name__", None)
    if isinstance(name, str) and name:
        return name
    if isinstance(func, partial):
        return f"partial({_callable_name(func.func)})"
    return type(func).__name__


# Where a measured callable came from is a debugging aid, so a callable inspect cannot
# place -- a partial or an instance (TypeError), a file that is gone or a class in
# ``__main__`` (OSError), a file rewritten since (tokenize.TokenError) -- is recorded
# without it rather than ending the build.


def _source_file(func: Callable[..., Any]) -> str | None:
    """The file ``func`` was defined in, or ``None`` if inspect cannot place it."""
    try:
        return inspect.getfile(func)
    except Exception:
        return None


def _source_line(func: Callable[..., Any]) -> int | None:
    """The first line of ``func``'s source, or ``None`` if it cannot be read."""
    try:
        return inspect.getsourcelines(func)[1]
    except Exception:
        return None


def measure_time(
    category: str | None = None, source: str = "internal", name: str | None = None
) -> Callable[[T], T]:
    """
    Decorator for measuring the needed execution time of a specific function.

    It measures:

    * Amount of executions
    * Overall time consumed
    * Average time of an execution as `avg`
    * Minimum time of an execution as `min`
    * Maximum time of an execution as `max`

    For `max` also the used function parameters are stored as string values, to make
    it easier to reproduce the maximum case.

    Usage as decorator::

        from sphinx_needs.utils import measure_time

        @measure_time('my_category')
        def my_cool_function(a, b,c ):
            # does something

    :param category: Name of a category, which helps to cluster the measured functions.
    :param source: Should be "internal" or "user". Used to easily structure function written by user.
    :param name: Name to use for the measured. If not given, the function name is used.
    """

    def inner(func: T) -> T:
        @wraps(func)
        def wrapper(*args: list[object], **kwargs: dict[object, object]) -> Any:
            """
            Wrapper function around a given/decorated function, which cares about measurement and storing the result

            :param args: Arguments for the original function
            :param kwargs: Keyword arguments for the original function
            """
            if not EXECUTE_TIME_MEASUREMENTS:
                return func(*args, **kwargs)

            start = timer()
            # Execute original function
            result = func(*args, **kwargs)
            end = timer()

            runtime = end - start

            func_name = _callable_name(func)
            mt_name = func_name if name is None else name

            mt_id = f"{category}_{func_name}"

            if mt_id not in TIME_MEASUREMENTS:
                TIME_MEASUREMENTS[mt_id] = {
                    "name": mt_name,
                    "category": category,
                    "source": source,
                    "doc": func.__doc__,
                    "file": _source_file(func),
                    "line": _source_line(func),
                    "amount": 0,
                    "overall": 0,
                    "avg": None,
                    "min": None,
                    "max": None,
                    "min_max_spread": None,
                    "max_params": {"args": [], "kwargs": {}},
                }

            runtime_dict = TIME_MEASUREMENTS[mt_id]

            runtime_dict["amount"] += 1
            runtime_dict["overall"] += runtime

            if runtime_dict["min"] is None or runtime < runtime_dict["min"]:
                runtime_dict["min"] = runtime

            if runtime_dict["max"] is None or runtime > runtime_dict["max"]:
                runtime_dict["max"] = runtime
                runtime_dict["max_params"] = {  # Store parameters as a shorten string
                    "args": str([str(arg)[:80] for arg in args]),
                    "kwargs": str(
                        {key: str(value)[:80] for key, value in kwargs.items()}
                    ),
                }
            runtime_dict["min_max_spread"] = (
                runtime_dict["max"] / runtime_dict["min"] * 100
            )
            runtime_dict["avg"] = runtime_dict["overall"] / runtime_dict["amount"]
            return result

        return wrapper  # ty: ignore[invalid-explicit-return]

    return inner


def measure_time_func(
    func: T,
    category: str | None = None,
    source: str = "internal",
    name: str | None = None,
) -> T:
    """Wrapper for measuring the needed execution time of a specific function.

    Usage as function::

        from sphinx_needs.utils import measure_time

        # Old call: my_cool_function(a,b,c)
        new_func = measure_time_func('my_category', func=my_cool_function)
        new_func(a,b,c)
    """
    return measure_time(category, source, name)(func)


def _print_timing_results(app: Sphinx) -> None:
    for value in TIME_MEASUREMENTS.values():
        print(value["name"])
        print(f" amount:  {value['amount']}")
        print(f" overall: {value['overall']:2f}")
        print(f" avg:     {value['avg']:2f}")
        print(f" max:     {value['max']:2f}")
        print(f" min:     {value['min']:2f} \n")


def _store_timing_results_json(app: Sphinx, build_data: dict[str, Any]) -> None:
    json_result_path = os.path.join(str(app.outdir), "debug_measurement.json")

    data = {"build": build_data, "measurements": TIME_MEASUREMENTS}

    with open(json_result_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)
    print(f"Timing measurement results (JSON) stored under {json_result_path}")


def _store_timing_results_html(app: Sphinx, build_data: dict[str, Any]) -> None:
    template_path = Path(__file__).parent / "templates" / "time_measurements.html"
    template_content = template_path.read_text(encoding="utf-8")
    out_file = Path(str(app.outdir)) / "debug_measurement.html"
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(
            render_template_string(
                template_content,
                {"data": TIME_MEASUREMENTS, "build_data": build_data},
                autoescape=True,
            )
        )
    print(f"Timing measurement report (HTML) stored under {out_file}")


def process_timing(app: Sphinx, _exception: Exception | None) -> None:
    if EXECUTE_TIME_MEASUREMENTS:
        build_data = {
            "project": app.config["project"],
            "start": START_TIME,
            "end": timer(),
            "duration": timer() - START_TIME,
            "timestamp": datetime.now().isoformat(),
        }

        _print_timing_results(app)
        _store_timing_results_json(app, build_data)
        _store_timing_results_html(app, build_data)
