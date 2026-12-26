"""What people see in the terminal when something goes wrong."""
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
