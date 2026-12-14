"""Every error the program raises on purpose shares one parent class."""

import importlib
import inspect
import pkgutil
import unittest

import src
from src.errors import BasketAtlasError


def error_classes():
    """Every class named *Error defined inside the src package (not imported), except the base itself."""
    found = {}
    for module_info in pkgutil.iter_modules(src.__path__):
        module = importlib.import_module(f"src.{module_info.name}")
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if name.endswith("Error") and cls.__module__ == module.__name__ and cls is not BasketAtlasError:
                found[name] = cls
    return found


class TestErrorHierarchy(unittest.TestCase):

    def test_there_are_fourteen_error_classes(self):
        self.assertEqual(len(error_classes()), 14)

    def test_every_error_class_inherits_from_the_shared_base(self):
        for name, cls in error_classes().items():
            self.assertTrue(issubclass(cls, BasketAtlasError), f"{name} does not inherit BasketAtlasError")

    def test_the_base_is_still_an_ordinary_exception(self):
        self.assertTrue(issubclass(BasketAtlasError, Exception))

    def test_a_single_except_catches_any_of_them(self):
        for name, cls in error_classes().items():
            with self.assertRaises(BasketAtlasError, msg=name):
                raise cls("planned failure")

    def test_a_real_bug_is_not_caught_by_the_base(self):
        self.assertFalse(issubclass(KeyError, BasketAtlasError))
        self.assertFalse(issubclass(TypeError, BasketAtlasError))
