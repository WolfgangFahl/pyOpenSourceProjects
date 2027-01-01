"""Tests for CLI entry point BaseCmd checks in CheckProject."""

import os
import tempfile
from argparse import Namespace

from osprojects.check_project import CheckProject
from osprojects.git_api import GenericRepo
from osprojects.osproject import OsProject
from tests.basetest import BaseTest

BASE_CMD_CLI = """from dataclasses import dataclass

from basemkit.base_cmd import BaseCmd


@dataclass
class Version:
    name: str = "sample"
    version: str = "0.1.0"


class SampleCmd(BaseCmd):
    def __init__(self):
        super().__init__(Version())


def main(argv=None):
    cmd = SampleCmd()
    return cmd.run(argv)
"""

ARGPARSE_CLI = """import argparse


def main(argv=None):
    parser = argparse.ArgumentParser(description="Plain argparse CLI")
    args = parser.parse_args(argv)
    return 0
"""

FAKE_LOCAL_BASE_CMD_CLI = """class BaseCmd:
    def run(self, argv=None):
        return 0


class SampleCmd(BaseCmd):
    pass


def main(argv=None):
    return SampleCmd().run(argv)
"""

IMPORT_ONLY_BASE_CMD_CLI = """import argparse

from basemkit.base_cmd import BaseCmd


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.parse_args(argv)
    return 0
"""

QUALIFIED_BASE_CMD_CLI = """import basemkit.base_cmd


class SampleCmd(basemkit.base_cmd.BaseCmd):
    pass


def main(argv=None):
    return 0
"""

ALIASED_BASE_CMD_CLI = """from basemkit.base_cmd import BaseCmd as BitplanBaseCmd


class SampleCmd(BitplanBaseCmd):
    pass


def main(argv=None):
    return 0
"""

ALIASED_MODULE_BASE_CMD_CLI = """import basemkit.base_cmd as bc


class SampleCmd(bc.BaseCmd):
    pass


def main(argv=None):
    return 0
"""

FROM_PACKAGE_MODULE_CLI = """from basemkit import base_cmd


class SampleCmd(base_cmd.BaseCmd):
    pass


def main(argv=None):
    return 0
"""


class TestCliEntryPointCheck(BaseTest):
    """Test checkos verification that CLI entry points subclass BaseCmd."""

    def _make_project_and_checker(
        self, root: str, pyproject_content: str, files: dict[str, str]
    ) -> CheckProject:
        """Create a temporary project layout and return its CheckProject."""
        pyproject_path = os.path.join(root, "pyproject.toml")
        with open(pyproject_path, "w", encoding="utf-8") as f:
            f.write(pyproject_content)
        for rel_path, content in files.items():
            full_path = os.path.join(root, rel_path)
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            with open(full_path, "w", encoding="utf-8") as f:
                f.write(content)
        repo = GenericRepo.from_url("https://github.com/example/sample")
        os_project = OsProject.of_repo(repo)
        os_project.folder = root
        args = Namespace(badges=False, debug=False, editor=False)
        checker = CheckProject(parent=None, project=os_project, args=args)
        return checker

    def _pyproject_with_scripts(self, scripts_section: str) -> str:
        """Build a minimal compliant pyproject.toml with optional scripts."""
        base = """[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "sample"
requires-python = ">=3.10"
classifiers = [
  "Programming Language :: Python :: 3.10",
  "Programming Language :: Python :: 3.11",
  "Programming Language :: Python :: 3.12",
  "Programming Language :: Python :: 3.13",
]

[tool.hatch.build.targets.wheel.sources]
"sample" = "sample"
"""
        result = base
        if scripts_section:
            result = f"{base}\n{scripts_section}\n"
        return result

    def test_base_cmd_cli_passes(self):
        """A project with [project.scripts] subclassing BaseCmd passes."""
        scripts = '[project.scripts]\nsample = "sample.cli:main"'
        with tempfile.TemporaryDirectory() as tmpdir:
            checker = self._make_project_and_checker(
                tmpdir,
                self._pyproject_with_scripts(scripts),
                {"sample/__init__.py": "", "sample/cli.py": BASE_CMD_CLI},
            )
            checker.check_pyproject_toml()
            checker.check_cli_entry_points()
            cli_checks = [c for c in checker.checks if "CLI entry point" in c.msg]
            self.assertEqual(1, len(cli_checks))
            self.assertTrue(cli_checks[0].ok, msg=cli_checks[0].msg)

    def test_argparse_cli_fails_with_readme_link(self):
        """A plain argparse CLI fails pointing to pybasemkit CLI Tooling."""
        scripts = '[project.scripts]\nsample = "sample.cli:main"'
        with tempfile.TemporaryDirectory() as tmpdir:
            checker = self._make_project_and_checker(
                tmpdir,
                self._pyproject_with_scripts(scripts),
                {"sample/__init__.py": "", "sample/cli.py": ARGPARSE_CLI},
            )
            checker.check_pyproject_toml()
            checker.check_cli_entry_points()
            cli_checks = [c for c in checker.checks if "CLI entry point" in c.msg]
            self.assertEqual(1, len(cli_checks))
            self.assertFalse(cli_checks[0].ok)
            self.assertIn("pybasemkit", cli_checks[0].msg)
            self.assertIn("cli-tooling", cli_checks[0].msg.lower())

    def test_project_without_scripts_unaffected(self):
        """A project without [project.scripts] gets no CLI entry point checks."""
        with tempfile.TemporaryDirectory() as tmpdir:
            checker = self._make_project_and_checker(
                tmpdir,
                self._pyproject_with_scripts(""),
                {"sample/__init__.py": "", "sample/cli.py": ARGPARSE_CLI},
            )
            checker.check_pyproject_toml()
            before = len(checker.checks)
            checker.check_cli_entry_points()
            self.assertEqual(before, len(checker.checks))

    def test_import_variants_pass(self):
        """Qualified and aliased imports of basemkit.base_cmd.BaseCmd pass."""
        variants = {
            "qualified": QUALIFIED_BASE_CMD_CLI,
            "aliased_class": ALIASED_BASE_CMD_CLI,
            "aliased_module": ALIASED_MODULE_BASE_CMD_CLI,
            "from_package": FROM_PACKAGE_MODULE_CLI,
        }
        scripts = '[project.scripts]\nsample = "sample.cli:main"'
        for name, source in variants.items():
            with self.subTest(variant=name), tempfile.TemporaryDirectory() as tmpdir:
                checker = self._make_project_and_checker(
                    tmpdir,
                    self._pyproject_with_scripts(scripts),
                    {"sample/__init__.py": "", "sample/cli.py": source},
                )
                checker.check_pyproject_toml()
                checker.check_cli_entry_points()
                cli_checks = [c for c in checker.checks if "CLI entry point" in c.msg]
                self.assertEqual(1, len(cli_checks))
                self.assertTrue(cli_checks[0].ok, msg=cli_checks[0].msg)

    def test_fake_local_base_cmd_fails(self):
        """A local BaseCmd without importing basemkit.base_cmd fails."""
        scripts = '[project.scripts]\nsample = "sample.cli:main"'
        with tempfile.TemporaryDirectory() as tmpdir:
            checker = self._make_project_and_checker(
                tmpdir,
                self._pyproject_with_scripts(scripts),
                {"sample/__init__.py": "", "sample/cli.py": FAKE_LOCAL_BASE_CMD_CLI},
            )
            checker.check_pyproject_toml()
            checker.check_cli_entry_points()
            cli_checks = [c for c in checker.checks if "CLI entry point" in c.msg]
            self.assertEqual(1, len(cli_checks))
            self.assertFalse(cli_checks[0].ok)
            self.assertIn("pybasemkit", cli_checks[0].msg)

    def test_import_without_subclass_fails(self):
        """Importing BaseCmd without subclassing it fails."""
        scripts = '[project.scripts]\nsample = "sample.cli:main"'
        with tempfile.TemporaryDirectory() as tmpdir:
            checker = self._make_project_and_checker(
                tmpdir,
                self._pyproject_with_scripts(scripts),
                {"sample/__init__.py": "", "sample/cli.py": IMPORT_ONLY_BASE_CMD_CLI},
            )
            checker.check_pyproject_toml()
            checker.check_cli_entry_points()
            cli_checks = [c for c in checker.checks if "CLI entry point" in c.msg]
            self.assertEqual(1, len(cli_checks))
            self.assertFalse(cli_checks[0].ok)
            self.assertIn("pybasemkit", cli_checks[0].msg)

    def test_src_and_package_init_layouts_pass(self):
        """Entry points in src/ layout and package __init__.py resolve properly."""
        layouts = {
            "src_module": ("src/sample/cli.py", "sample.cli:main"),
            "package_init": ("sample/cli/__init__.py", "sample.cli:main"),
            "src_package_init": ("src/sample/cli/__init__.py", "sample.cli:main"),
        }
        for name, (rel_path, target) in layouts.items():
            scripts = f'[project.scripts]\nsample = "{target}"'
            with self.subTest(layout=name), tempfile.TemporaryDirectory() as tmpdir:
                checker = self._make_project_and_checker(
                    tmpdir,
                    self._pyproject_with_scripts(scripts),
                    {rel_path: BASE_CMD_CLI},
                )
                checker.check_pyproject_toml()
                checker.check_cli_entry_points()
                cli_checks = [c for c in checker.checks if "CLI entry point" in c.msg]
                self.assertEqual(1, len(cli_checks))
                self.assertTrue(cli_checks[0].ok, msg=cli_checks[0].msg)

    def test_missing_module_fails(self):
        """A script pointing at a missing module fails cleanly."""
        scripts = '[project.scripts]\nsample = "sample.missing:main"'
        with tempfile.TemporaryDirectory() as tmpdir:
            checker = self._make_project_and_checker(
                tmpdir,
                self._pyproject_with_scripts(scripts),
                {"sample/__init__.py": ""},
            )
            checker.check_pyproject_toml()
            checker.check_cli_entry_points()
            cli_checks = [c for c in checker.checks if "CLI entry point" in c.msg]
            self.assertEqual(1, len(cli_checks))
            self.assertFalse(cli_checks[0].ok)
            self.assertIn("not found", cli_checks[0].msg)

    def test_multiple_scripts_checked_independently(self):
        """Each [project.scripts] entry point is checked independently."""
        scripts = (
            "[project.scripts]\n"
            'good = "sample.good:main"\n'
            'bad = "sample.bad:main"'
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            checker = self._make_project_and_checker(
                tmpdir,
                self._pyproject_with_scripts(scripts),
                {
                    "sample/__init__.py": "",
                    "sample/good.py": BASE_CMD_CLI,
                    "sample/bad.py": ARGPARSE_CLI,
                },
            )
            checker.check_pyproject_toml()
            checker.check_cli_entry_points()
            cli_checks = [c for c in checker.checks if "CLI entry point" in c.msg]
            self.assertEqual(2, len(cli_checks))
            by_name = {
                "good": [c for c in cli_checks if "'good'" in c.msg][0],
                "bad": [c for c in cli_checks if "'bad'" in c.msg][0],
            }
            self.assertTrue(by_name["good"].ok)
            self.assertFalse(by_name["bad"].ok)
            self.assertIn("pybasemkit", by_name["bad"].msg)
