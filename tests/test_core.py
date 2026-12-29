"""The engine against the shapes real Python takes."""

from __future__ import annotations

from pathlib import Path

import pytest

from dlen.core import Code, Finding, Level, Limits, check_file, check_paths, check_source

HERE = Path("sample.py")

# Shape tests pin their own thresholds: they test detection, not the defaults.
STRICT = Limits(warn_function=12, max_function=20, max_class=500)


def body(lines: int, indent: str = "    ") -> str:
    return "".join(f"{indent}x = {i}\n" for i in range(lines))


def test_a_middling_function_is_only_a_warning() -> None:
    (finding,) = check_source(f"def middling():\n{body(15)}", HERE, STRICT)

    assert finding.level is Level.WARNING
    assert "warn 12" in finding.message


def test_thresholds_are_honoured() -> None:
    source = f"def middling():\n{body(15)}"

    assert check_source(source, HERE, Limits(warn_function=50, max_function=60)) == []


def test_a_long_class_is_reported() -> None:
    source = "class Big:\n" + body(600)

    (finding,) = [f for f in check_source(source, HERE, STRICT) if f.code is Code.CLASS_TOO_LONG]

    assert finding.message == "class 'Big' is 601 lines (max 500)"
    assert finding.level is Level.ERROR


def test_unparseable_source_is_a_finding_not_a_crash() -> None:
    (finding,) = check_source("def broken(:\n", HERE, STRICT)

    assert finding.code is Code.SYNTAX_ERROR
    assert finding.level is Level.ERROR
    assert "cannot parse" in finding.message


def test_findings_come_back_in_file_order() -> None:
    source = f"def first():\n{body(30)}\n\ndef second():\n{body(30)}"

    lines = [f.line for f in check_source(source, HERE, STRICT)]

    assert lines == sorted(lines)


def test_two_runs_do_not_contaminate_each_other() -> None:
    """The old engine kept findings on the class, so a second run inherited the first."""
    first = check_source(f"def long_one():\n{body(30)}", HERE, STRICT)
    second = check_source("def short():\n    pass\n", HERE, STRICT)

    assert len(first) == 1
    assert second == []


class TestFiles:
    def test_a_utf_8_bom_does_not_hide_a_long_function(self, tmp_path: Path) -> None:
        path = tmp_path / "bom.py"
        path.write_text(f"def long_one():\n{body(30)}", encoding="utf-8-sig")

        (finding,) = check_file(path, STRICT)

        assert finding.code is Code.FUNCTION_TOO_LONG
        assert finding.line == 1

    def test_an_unreadable_file_is_a_finding(self, tmp_path: Path) -> None:
        (finding,) = check_file(tmp_path / "missing.py", STRICT)

        assert finding.code is Code.SYNTAX_ERROR
        assert "cannot read" in finding.message

    def test_a_directory_is_walked_for_python_files_only(self, tmp_path: Path) -> None:
        (tmp_path / "pkg").mkdir()
        (tmp_path / "pkg" / "a.py").write_text(f"def a():\n{body(30)}", encoding="utf-8")
        (tmp_path / "pkg" / "notes.txt").write_text("def ignored():\n", encoding="utf-8")

        findings = check_paths([tmp_path], STRICT)

        assert [f.path.name for f in findings] == ["a.py"]


@pytest.mark.parametrize("limit", [0, 1])
def test_a_tiny_limit_reports_everything(limit: int) -> None:
    findings = check_source("def one_liner():\n    pass\n", HERE, Limits(max_function=limit))

    assert len(findings) == 1


class TestTheDefaults:
    """The defaults are a claim about real code, so they get their own test."""

    def test_they_are_the_measured_ones_not_the_2017_ones(self) -> None:
        assert (Limits().warn_function, Limits().max_function) == (25, 40)
        assert Limits().max_class == 500

    def test_a_thirty_line_function_only_warns(self) -> None:
        (finding,) = check_source(f"def thirty():\n{body(30)}", HERE, Limits())

        assert finding.level is Level.WARNING

    def test_a_fifty_line_function_is_an_error(self) -> None:
        (finding,) = check_source(f"def fifty():\n{body(50)}", HERE, Limits())

        assert finding.level is Level.ERROR

    def test_the_median_function_out_there_is_nowhere_near_the_limit(self) -> None:
        """Median function length across the stdlib and seven big libraries is 5."""
        assert check_source(f"def median_sized():\n{body(5)}", HERE, Limits()) == []


def measured(source: str) -> int:
    (finding,) = check_source(source, HERE, Limits(warn_function=0, max_function=0))
    return int(finding.message.split(" lines")[0].rsplit(" ", 1)[1])


@pytest.mark.parametrize(
    ("source", "length"),
    [
        ("def f():\n    return 1\n", 2),
        ('def f():\n    """One line."""\n    return 1\n', 2),
        ('def f():\n    """Two\n    lines."""\n    return 1\n', 2),
        ('def f():\n    """Three\n    more\n    lines."""\n    a = 1\n    return a\n', 3),
        ("def f():\n    a = 1\n\n    return a\n", 3),
        ("def f():\n\n    a = 1\n    return a\n\n\n", 3),
        ("@d\ndef f():\n    return 1\n", 3),
        ("def f():\n    a = (1,\n         2)\n    return a\n", 4),
    ],
)
def test_the_length_counts_exactly_the_lines_you_read(source: str, length: int) -> None:
    assert measured(source) == length


@pytest.mark.parametrize(
    ("length", "level"),
    [(12, None), (13, Level.WARNING), (20, Level.WARNING), (21, Level.ERROR)],
)
def test_function_limits_are_inclusive(length: int, level: Level | None) -> None:
    findings = check_source(f"def f():\n{body(length - 1)}", HERE, STRICT)

    assert [f.level for f in findings] == ([] if level is None else [level])


@pytest.mark.parametrize(("length", "reported"), [(500, False), (501, True)])
def test_the_class_limit_is_inclusive(length: int, reported: bool) -> None:
    findings = check_source(f"class Big:\n{body(length - 1)}", HERE, STRICT)

    assert [f.code for f in findings] == ([Code.CLASS_TOO_LONG] if reported else [])


def test_a_class_finding_carries_its_path() -> None:
    (finding,) = check_source(f"class Big:\n{body(10)}", Path("big.py"), Limits(max_class=3))

    assert finding.path == Path("big.py")


def test_a_syntax_error_is_reported_where_it_happens() -> None:
    (finding,) = check_source("x = 1\ndef broken(:\n", Path("bad.py"), STRICT)

    assert finding == Finding(
        Path("bad.py"), 2, 12, Code.SYNTAX_ERROR, Level.ERROR, "cannot parse: invalid syntax"
    )


def test_a_syntax_error_without_a_position_points_at_the_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_source: str) -> None:
        raise SyntaxError("no position")

    monkeypatch.setattr("ast.parse", refuse)

    (finding,) = check_source("anything", Path("odd.py"), STRICT)

    assert finding == Finding(
        Path("odd.py"), 1, 1, Code.SYNTAX_ERROR, Level.ERROR, "cannot parse: no position"
    )


def test_an_unreadable_file_is_reported_at_its_start(tmp_path: Path) -> None:
    path = tmp_path / "missing.py"

    (finding,) = check_file(path, STRICT)

    assert (finding.path, finding.line, finding.column) == (path, 1, 1)


def test_files_are_read_as_utf_8_whatever_the_locale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "accents.py"
    path.write_text("x = 'ñ'\n", encoding="utf-8")

    def utf_8_only(self: Path, encoding: str) -> str:
        assert encoding == "utf-8-sig"
        return self.read_bytes().decode(encoding)

    monkeypatch.setattr(Path, "read_text", utf_8_only)

    assert check_file(path, STRICT) == []
