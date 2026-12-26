"""What people see in the terminal when something goes wrong."""
import os
import subprocess
import sys

import pytest

import llm


def fail(error):
    raise error


@pytest.mark.parametrize("error, message", [
    (FileNotFoundError(2, "No such file", "my.txt"), "my.txt was not found"),
    (PermissionError(13, "Permission denied", "data.csv"), "data.csv cannot be opened"),
    (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"), "Encoding: UTF-8"),
    (ValueError("Something else."), "Error: Something else."),
])
def test_file_problems_are_explained(error, message):
    with pytest.raises(SystemExit, match=message):
        llm.run_cli(lambda: fail(error))


def test_ctrl_c_stops_without_a_long_error():
    with pytest.raises(SystemExit, match="Stopped"):
        llm.run_cli(lambda: fail(KeyboardInterrupt()))


def test_urdu_can_be_sent_to_a_file():
    code = r"import llm; llm.run_cli(lambda: print('\u0627\u0631\u062f\u0648'))"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert result.stdout.decode("utf-8").strip() == "\u0627\u0631\u062f\u0648", result.stderr
