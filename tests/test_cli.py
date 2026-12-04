"""The command line: what it prints, and what it returns to the shell."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dlen.cli import FORMATTERS, build_parser, main
from dlen.core import Code, Finding, Level


@pytest.fixture
def long_function(tmp_path: Path) -> Path:
    """Over the default max of 40, so it is an error without passing any flag."""
    path = tmp_path / "long.py"
    path.write_text("def long_one():\n" + "    x = 1\n" * 50, encoding="utf-8")
    return path


@pytest.fixture
def middling_function(tmp_path: Path) -> Path:
    """Between the default warn of 25 and max of 40, so it only warns."""
    path = tmp_path / "middling.py"
    path.write_text("def middling():\n" + "    x = 1\n" * 30, encoding="utf-8")
    return path


def test_a_clean_file_says_nothing_and_succeeds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "clean.py"
    path.write_text("def short():\n    pass\n", encoding="utf-8")

    assert main([str(path)]) == 0
    assert capsys.readouterr().out == ""


def test_an_error_exits_one_so_a_ci_job_fails(
    long_function: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main([str(long_function)])

    out = capsys.readouterr().out
    assert code == 1
    assert f"{long_function}:1:1: DL001 function 'long_one' is 51 lines (max 40)" in out


def test_a_warning_is_reported_but_still_exits_zero(
    middling_function: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main([str(middling_function)])

    assert code == 0
    assert "DL001" in capsys.readouterr().out


def test_thresholds_can_be_raised_from_the_command_line(
    long_function: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main([str(long_function), "--warn-function", "80", "--max-function", "90"])

    assert code == 0
    assert capsys.readouterr().out == ""


def test_the_class_threshold_can_be_lowered(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "klass.py"
    path.write_text("class Small:\n" + "    x = 1\n" * 5, encoding="utf-8")

    code = main([str(path), "--max-class", "3"])

    assert code == 1
    assert "DL002" in capsys.readouterr().out


TWO_FINDINGS = [
    Finding(Path("a.py"), 3, 5, Code.FUNCTION_TOO_LONG, Level.ERROR, "too long"),
    Finding(Path("b.py"), 7, 1, Code.CLASS_TOO_LONG, Level.WARNING, "also long"),
]


class TestOutputFormats:
    def test_github_format_annotates_the_diff(
        self, long_function: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        main([str(long_function), "--output-format", "github"])

        out = capsys.readouterr().out
        assert out == (
            f"::error file={long_function},line=1,col=1,title=DL001::"
            "function 'long_one' is 51 lines (max 40)\n"
        )

    def test_github_format_marks_a_warning_as_a_warning(
        self, middling_function: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        main([str(middling_function), "--output-format", "github"])

        assert capsys.readouterr().out.startswith("::warning file=")

    def test_full_format_is_one_line_per_finding(self) -> None:
        assert FORMATTERS["full"](TWO_FINDINGS) == (
            "a.py:3:5: DL001 too long\nb.py:7:1: DL002 also long"
        )

    def test_github_format_is_one_command_per_finding(self) -> None:
        assert FORMATTERS["github"](TWO_FINDINGS) == (
            "::error file=a.py,line=3,col=5,title=DL001::too long\n"
            "::warning file=b.py,line=7,col=1,title=DL002::also long"
        )

    def test_json_format_indents_by_two(self) -> None:
        assert FORMATTERS["json"](TWO_FINDINGS[:1]) == (
            "[\n"
            "  {\n"
            '    "path": "a.py",\n'
            '    "line": 3,\n'
            '    "column": 5,\n'
            '    "code": "DL001",\n'
            '    "level": "error",\n'
            '    "message": "too long"\n'
            "  }\n"
            "]"
        )

    def test_json_format_is_machine_readable(
        self, long_function: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        main([str(long_function), "--output-format", "json"])

        payload = json.loads(capsys.readouterr().out)
        assert payload == [
            {
                "path": str(long_function),
                "line": 1,
                "column": 1,
                "code": "DL001",
                "level": "error",
                "message": "function 'long_one' is 51 lines (max 40)",
            }
        ]


def test_a_directory_is_accepted(long_function: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main([str(long_function.parent)])

    assert code == 1
    assert "long.py" in capsys.readouterr().out


def test_a_missing_path_is_an_error_not_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main([str(tmp_path / "nope.py")])

    assert code == 1
    assert "DL900" in capsys.readouterr().out


def test_no_paths_is_rejected_by_the_parser() -> None:
    with pytest.raises(SystemExit) as exit_info:
        main([])

    assert exit_info.value.code == 2


class TestParser:
    def test_the_defaults_are_the_documented_limits(self) -> None:
        args = build_parser().parse_args(["x.py"])

        assert (args.warn_function, args.max_function, args.max_class) == (25, 40, 500)
        assert args.output_format == "full"
        assert args.paths == [Path("x.py")]

    def test_each_limit_flag_sets_its_own_threshold(self) -> None:
        args = build_parser().parse_args(
            ["x.py", "--warn-function", "1", "--max-function", "2", "--max-class", "3"]
        )

        assert (args.warn_function, args.max_function, args.max_class) == (1, 2, 3)

    def test_the_help_describes_every_option(self) -> None:
        raw_help = build_parser().format_help()
        help_text = " ".join(raw_help.split())

        assert help_text.startswith("usage: dlen [-h] [--warn-function N]")
        assert "\n\nCheck how long your functions and classes are.\n\n" in raw_help
        assert "PATH files or directories" in help_text
        assert "--warn-function N warn above N lines (default: 25)" in help_text
        assert "--max-function N fail above N lines (default: 40)" in help_text
        assert "--max-class N fail above N lines (default: 500)" in help_text
        assert "--output-format FORMAT" in help_text

    def test_an_unknown_output_format_is_rejected(self) -> None:
        with pytest.raises(SystemExit) as exit_info:
            build_parser().parse_args(["x.py", "--output-format", "xml"])

        assert exit_info.value.code == 2
