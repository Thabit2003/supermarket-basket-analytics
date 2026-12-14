"""
errors.py

The one base class that every error raised on purpose by this program inherits from.

Each module keeps its own error class (DataLoadError, DatabaseError, GraphError and so on) so a
message and a catch can say exactly what went wrong. They all share this parent, so code that
only needs to know "the program refused or failed in an expected way" can write a single
`except BasketAtlasError` instead of listing every class. A genuine bug (TypeError, KeyError...)
does not inherit from it and still shows up as a crash instead of being hidden.
"""


class BasketAtlasError(Exception):
    """Base class for every expected error in the program."""
