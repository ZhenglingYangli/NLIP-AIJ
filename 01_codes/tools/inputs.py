"""Read the original problem for both the command line and the Python API."""

import json
import os
from fractions import Fraction


def load_json_problem(input_path):
    # Fast diagnostics for common dataset issues before parsing JSON.
    with open(input_path, "r", encoding="utf-8") as f:
        if not f.read(1):
            raise ValueError("input file is empty")
        f.seek(0)
        return json.load(f, parse_float=Fraction)


def load_problem(input_path, k=None):
    """Dispatch by extension, preserving rational JSON coefficients."""
    input_path = os.fspath(input_path)
    if input_path.endswith(".json"):
        return load_json_problem(input_path)
    elif input_path.endswith(".qplib"):
        from .qplib_parser import parse_qplib_file

        return parse_qplib_file(input_path)
    elif input_path.endswith(".smt2"):
        from .smt2_parser import parse_smt2_file

        return parse_smt2_file(input_path)
    elif input_path.endswith(".cnf"):
        if k is not None and k >= 2:
            from .diversesat_parser import parse_diversesat

            return parse_diversesat(input_path, k=k)
        from .cnf_parser import parse_cnf_file

        return parse_cnf_file(input_path)
    else:
        try:
            return load_json_problem(input_path)
        except json.JSONDecodeError:
            from .qplib_parser import parse_qplib_file

            return parse_qplib_file(input_path)
