"""Created on 2024-08-28.

@author: wf
"""

import ast
import os
import sys
from dataclasses import dataclass
from typing import List, Optional

from git import Repo
from git.exc import InvalidGitRepositoryError, NoSuchPathError
from packaging import version

# original at ngwidgets - use redundant local copy ...
from osprojects.editor import Editor
from osprojects.github_api import GitHubAction, GitHubRepo

BASE_CMD_DOC_URL = "https://github.com/WolfgangFahl/pybasemkit#cli-tooling"


@dataclass
class Check:
    ok: bool = False
    path: str = None
    msg: str = ""
    content: str = None

    @property
    def marker(self) -> str:
        return f"✅" if self.ok else f"❌"

    @classmethod
    def file_exists(cls, path) -> "Check":
        ok = os.path.exists(path)
        content = None
        if ok and os.path.isfile(path):
            with open(path, "r") as f:
                content = f.read()
        check = Check(ok, path, msg=path, content=content)
        return check


class CheckProject:
    """Checker for an individual open source project."""

    def __init__(self, parent, project, args):
        self.parent = parent
        self.project = project
        self.args = args
        self.checks: List[Check] = []
        self.project_path = project.folder
        self.project_name = None
        self.requires_python = None
        self.min_python_version_minor = None
        self.max_python_version_minor = 13  # python 3.13 is max version
        self.scripts: dict = {}

    @property
    def total(self) -> int:
        return len(self.checks)

    @property
    def ok_checks(self) -> List[Check]:
        ok_checks = [check for check in self.checks if check.ok]
        return ok_checks

    @property
    def failed_checks(self) -> List[Check]:
        failed_checks = [check for check in self.checks if not check.ok]
        return failed_checks

    def add_error(self, ex, path: str):
        self.parent.handle_exception(ex)
        self.add_check(False, msg=f"{str(ex)}", path=path)

    def add_check(
        self, ok, msg: str = "", path: str = None, negative: bool = False
    ) -> Check:
        if not path:
            raise ValueError("path parameter missing")
        marker = ""
        if negative:
            ok = not ok
            marker = "⚠ ️"
        check = Check(ok=ok, path=path, msg=f"{marker}{msg}{path}")
        self.checks.append(check)
        return check

    def add_content_check(
        self, content: str, needle: str, path: str, negative: bool = False
    ) -> Check:
        ok = needle in content
        check = self.add_check(ok, msg=f"{needle} in ", path=path, negative=negative)
        return check

    def add_path_check(self, path) -> Check:
        # Check if path exists
        path_exists = Check.file_exists(path)
        self.checks.append(path_exists)
        return path_exists

    def generate_badge_markdown(self) -> str:
        """Generate README.md badge table markup for the forge of the
        project."""
        markup = self.project.repo.badge_markdown(self.project_name)
        return markup

    def check_local(self) -> Check:
        local = Check.file_exists(self.project_path)
        return local

    def check_workflows(self):
        """Check the CI workflow files of the forge of the project."""
        repo = self.project.repo
        workflows_path = os.path.join(self.project_path, repo.workflows_dir)
        workflows_exist = self.add_path_check(workflows_path)

        if workflows_exist.ok:
            for file in repo.required_workflows:
                file_path = os.path.join(workflows_path, file)
                file_exists = self.add_path_check(file_path)

                if file_exists.ok:
                    content = file_exists.content

                    if file == "build.yml":
                        min_python_version_minor = int(
                            self.requires_python.split(".")[-1]
                        )
                        self.add_check(
                            min_python_version_minor == self.min_python_version_minor,
                            msg=f"{min_python_version_minor} (build.yml)!={self.min_python_version_minor} (pyprojec.toml)",
                            path=file_path,
                        )
                        python_versions = f"""python-version: [ {", ".join([f"'3.{i}'" for i in range(self.min_python_version_minor, self.max_python_version_minor + 1)])} ]"""
                        self.add_content_check(
                            content,
                            python_versions,
                            file_path,
                        )
                        self.add_content_check(content, repo.os_needle, file_path)
                        self.add_content_check(
                            content, "uses: actions/checkout@v6", file_path
                        )
                        self.add_content_check(
                            content,
                            "uses: actions/setup-python@v6",
                            file_path,
                        )

                        self.add_content_check(
                            content, "sphinx", file_path, negative=True
                        )
                        scripts_ok = (
                            "scripts/install" in content
                            and "scripts/test" in content
                            or "scripts/installAndTest" in content
                        )
                        self.add_check(scripts_ok, "install and test", file_path)

                    elif file == "upload-to-pypi.yml":
                        self.add_content_check(content, "id-token: write", file_path)
                        self.add_content_check(
                            content, "uses: actions/checkout@v6", file_path
                        )
                        self.add_content_check(
                            content,
                            "uses: actions/setup-python@v6",
                            file_path,
                        )
                        self.add_content_check(
                            content,
                            "uses: pypa/gh-action-pypi-publish@release/v1",
                            file_path,
                        )

    def check_scripts(self):
        scripts_path = os.path.join(self.project_path, "scripts")
        scripts_exist = self.add_path_check(scripts_path)
        if scripts_exist.ok:
            required_files = ["blackisort", "test", "install", "doc", "release"]
            for file in required_files:
                file_path = os.path.join(scripts_path, file)
                file_exists = self.add_path_check(file_path)
                if file_exists.ok:
                    content = file_exists.content
                    if file == "doc":
                        self.add_content_check(
                            content, "sphinx", file_path, negative=True
                        )
                        self.add_content_check(
                            content, "WF 2024-07-30 - updated", file_path
                        )
                    if file == "test":
                        self.add_content_check(content, "WF 2024-08-03", file_path)
                    if file == "release":
                        self.add_content_check(content, "scripts/doc -d", file_path)

    def check_readme(self):
        readme_path = os.path.join(self.project_path, "README.md")
        readme_exists = self.add_path_check(readme_path)
        if not hasattr(self, "project_name"):
            self.add_check(
                False,
                "project_name from pyproject.toml needed for README.md check",
                self.project_path,
            )
            return
        if readme_exists.ok:
            readme_content = readme_exists.content
            badge_lines = self.project.repo.badge_lines(self.project_name)
            for line in badge_lines:
                self.add_content_check(
                    content=readme_content,
                    needle=line,
                    path=readme_path,
                )
            self.add_content_check(
                readme_content, "readthedocs", readme_path, negative=True
            )

    def check_pyproject_toml_vialib(self, toml_module) -> bool:
        """Check pyproject.toml using the given toml_module."""
        self.scripts = {}
        toml_path = os.path.join(self.project_path, "pyproject.toml")
        toml_exists = self.add_path_check(toml_path)
        if toml_exists.ok:
            content = toml_exists.content
            toml_dict = toml_module.loads(content)
            project_check = self.add_check(
                "project" in toml_dict, "[project]", toml_path
            )
            if project_check.ok:
                project_dict = toml_dict["project"]
                self.project_name = project_dict["name"]
                scripts = project_dict.get("scripts")
                if isinstance(scripts, dict):
                    self.scripts = scripts
                requires_python_check = self.add_check(
                    "requires-python" in project_dict,
                    "requires-python",
                    toml_path,
                )
                if requires_python_check.ok:
                    self.requires_python = toml_dict["project"]["requires-python"]
                    min_python_version = version.parse(
                        self.requires_python.replace(">=", "")
                    )
                    min_version_needed = "3.9"
                    version_ok = min_python_version >= version.parse(min_version_needed)
                    self.add_check(
                        version_ok, f"requires-python>={min_version_needed}", toml_path
                    )
                    self.min_python_version_minor = int(
                        str(min_python_version).split(".")[-1]
                    )
                    for minor_version in range(
                        self.min_python_version_minor, self.max_python_version_minor + 1
                    ):
                        needle = f"Programming Language :: Python :: 3.{minor_version}"
                        self.add_content_check(content, needle, toml_path)
            self.add_content_check(content, "hatchling", toml_path)
            self.add_content_check(
                content, "[tool.hatch.build.targets.wheel.sources]", toml_path
            )
        return toml_exists.ok

    def check_pyproject_toml_py311(self) -> bool:
        """Python 3.11+ implementation (uses stdlib tomllib)."""
        import tomllib

        return self.check_pyproject_toml_vialib(tomllib)

    def check_pyproject_toml_py310(self) -> bool:
        """Python 3.10 implementation (uses third-party tomli)."""
        import tomli as tomllib  # @UnresolvedImport

        return self.check_pyproject_toml_vialib(tomllib)

    def check_pyproject_toml(self) -> bool:
        """Delegator that picks the correct implementation based on Python
        version."""
        if sys.version_info >= (3, 11):
            return self.check_pyproject_toml_py311()
        return self.check_pyproject_toml_py310()

    def check_git(self) -> bool:
        """Check git repository information using GitHub class.

        Returns:
            bool: True if git owner matches project owner and the repo is not a fork
        """
        owner_match = False
        is_fork = False
        try:
            local_owner = self.project.owner
            remote_owner = self.project.repo_info["owner"]["login"]
            is_fork = self.project.repo_info["fork"]
            owner_match = local_owner.lower() == remote_owner.lower() and not is_fork
            self.add_check(
                owner_match,
                f"Git owner ({remote_owner}) matches project owner ({local_owner}) and is not a fork",
                self.project_path,
            )

            local_project_id = self.project.project_id
            remote_repo_name = self.project.repo_info["name"]
            repo_match = local_project_id.lower() == remote_repo_name.lower()
            self.add_check(
                repo_match,
                f"Git repo name ({remote_repo_name}) matches project id ({local_project_id})",
                self.project_path,
            )

            # Check if there are uncommitted changes (this still requires local git access)
            local_repo = Repo(self.project_path)
            self.add_check(
                not local_repo.is_dirty(), "uncomitted changes for", self.project_path
            )

            # Check latest workflow run - only the GitHub API is accessible
            if isinstance(self.project.repo, GitHubRepo):
                latest_run = GitHubAction.get_latest_workflow_run(self.project)
                if latest_run:
                    self.add_check(
                        latest_run["conclusion"] == "success",
                        f"Latest GitHub Actions run: {latest_run['conclusion']}",
                        latest_run["html_url"],
                    )
                else:
                    self.add_check(
                        False,
                        "No GitHub Actions runs found",
                        self.project.repo.ticketUrl(),
                    )
            else:
                self.add_check(
                    True,
                    f"{self.project.repo.forge} workflow run state not checked - see the build badge of ",
                    self.project.url,
                )

        except InvalidGitRepositoryError:
            self.add_check(False, "Not a valid git repository", self.project_path)
        except NoSuchPathError:
            self.add_check(
                False, "Git repository path does not exist", self.project_path
            )
        except Exception as ex:
            self.add_error(ex, self.project_path)

        return owner_match and not is_fork

    @staticmethod
    def _expr_dotted_name(node: ast.AST) -> Optional[str]:
        """Extract a dotted identifier name from an AST Name or Attribute node.

        Args:
            node: AST expression node.

        Returns:
            Dotted identifier string, or None for other expressions.
        """
        parts = []
        current = node
        while isinstance(current, ast.Attribute):
            parts.append(current.attr)
            current = current.value
        result = None
        if isinstance(current, ast.Name):
            parts.append(current.id)
            parts.reverse()
            result = ".".join(parts)
        return result

    @staticmethod
    def _module_subclasses_base_cmd(module_path: str) -> bool:
        """Check whether a module imports basemkit.base_cmd and subclasses
        BaseCmd.

        Args:
            module_path: Path to the Python module file.

        Returns:
            True when basemkit.base_cmd is imported and a class lists BaseCmd
            as a base class.
        """
        subclasses = False
        with open(module_path, "r", encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source, filename=module_path)
        base_cmd_names = set()
        base_cmd_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module == "basemkit.base_cmd":
                    for alias in node.names:
                        if alias.name == "BaseCmd":
                            base_cmd_names.add(alias.asname or alias.name)
                        elif alias.name == "*":
                            base_cmd_names.add("BaseCmd")
                elif node.module == "basemkit":
                    for alias in node.names:
                        if alias.name == "base_cmd":
                            base_cmd_modules.add(alias.asname or alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "basemkit.base_cmd":
                        base_cmd_modules.add(alias.asname or alias.name)
        has_base_cmd_import = bool(base_cmd_names or base_cmd_modules)
        if has_base_cmd_import:
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    for base in node.bases:
                        if isinstance(base, ast.Name) and base.id in base_cmd_names:
                            subclasses = True
                        elif isinstance(base, ast.Attribute) and base.attr == "BaseCmd":
                            base_prefix = CheckProject._expr_dotted_name(base.value)
                            if base_prefix in base_cmd_modules:
                                subclasses = True
        return subclasses

    def _resolve_module_path(self, module_name: str) -> Optional[str]:
        """Resolve a dotted module name to a file path inside the project.

        Checks both flat and src/ layouts for module files and package
        __init__.py files.

        Args:
            module_name: Dotted Python module path (for example ``pkg.cli``).

        Returns:
            Resolved file path, or None if no matching file exists.
        """
        resolved = None
        if module_name:
            rel_path = os.path.join(*module_name.split("."))
            candidates = [
                os.path.join(self.project_path, f"{rel_path}.py"),
                os.path.join(self.project_path, rel_path, "__init__.py"),
                os.path.join(self.project_path, "src", f"{rel_path}.py"),
                os.path.join(self.project_path, "src", rel_path, "__init__.py"),
            ]
            for candidate in candidates:
                if os.path.isfile(candidate):
                    resolved = candidate
                    break
        return resolved

    def check_cli_entry_points(self):
        """Verify CLI entry points in [project.scripts] subclass BaseCmd.

        Projects without ``[project.scripts]`` are unaffected.
        """
        if not self.scripts:
            return
        pyproject_path = os.path.join(self.project_path, "pyproject.toml")
        for script_name, target in self.scripts.items():
            if not isinstance(target, str) or not target.strip():
                self.add_check(
                    False,
                    msg=(
                        f"CLI entry point '{script_name}' has invalid target "
                        f"({target!r}) in "
                    ),
                    path=pyproject_path,
                )
                continue
            module_name = target.split(":", 1)[0].strip()
            module_path = self._resolve_module_path(module_name)
            if module_path is None:
                self.add_check(
                    False,
                    msg=(
                        f"CLI entry point '{script_name}' ({target}) module not "
                        f"found (see {BASE_CMD_DOC_URL}) in "
                    ),
                    path=pyproject_path,
                )
                continue
            try:
                ok = self._module_subclasses_base_cmd(module_path)
            except (OSError, SyntaxError) as ex:
                self.add_check(
                    False,
                    msg=(
                        f"CLI entry point '{script_name}' ({target}) could not "
                        f"be parsed ({ex}) in "
                    ),
                    path=module_path,
                )
                continue
            if ok:
                msg = (
                    f"CLI entry point '{script_name}' ({target}) subclasses "
                    f"BaseCmd in "
                )
            else:
                msg = (
                    f"CLI entry point '{script_name}' ({target}) does not "
                    f"subclass basemkit.base_cmd.BaseCmd "
                    f"(see {BASE_CMD_DOC_URL}) in "
                )
            self.add_check(ok, msg=msg, path=module_path)

    def check(self, title: str):
        """Check the given project and print results."""
        self.check_local()
        self.check_git()
        if self.check_pyproject_toml():
            self.check_workflows()
            self.check_readme()
            self.check_scripts()
            self.check_cli_entry_points()

        # ok_count=len(ok_checks)
        failed_count = len(self.failed_checks)
        summary = (
            f"❌ {failed_count:2}/{self.total:2}"
            if failed_count > 0
            else f"✅ {self.total:2}/{self.total:2}"
        )
        print(f"{title}{summary}:{self.project}→{self.project.url}")
        if failed_count > 0:
            # Sort checks by path
            sorted_checks = sorted(self.checks, key=lambda c: c.path or "")

            # Group checks by path
            checks_by_path = {}
            for check in sorted_checks:
                if check.path not in checks_by_path:
                    checks_by_path[check.path] = []
                checks_by_path[check.path].append(check)

            # Display results
            for path, path_checks in checks_by_path.items():
                path_failed = sum(1 for c in path_checks if not c.ok)
                if path_failed > 0 or self.args.debug:
                    print(f"❌ {path}: {path_failed}")
                    i = 0
                    for check in path_checks:
                        show = not check.ok or self.args.debug
                        if show:
                            i += 1
                            print(f"    {i:3}{check.marker}:{check.msg}")

                    if self.args.editor and path_failed > 0:
                        if os.path.isfile(path):
                            # @TODO Make editor configurable
                            Editor.open(path, default_editor_cmd="/usr/local/bin/atom")
                        else:
                            Editor.open_filepath(path)
