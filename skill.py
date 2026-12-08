"""Index repo-local Skill docs by their slash-separated paths, without granting tools."""

from dataclasses import dataclass
from pathlib import Path
import re


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    prompt: str
    tools: tuple
    validator: object


class Skills:
    def __init__(self, directory, policies, *, aliases=None):
        root = Path(directory).resolve()
        docs = {}

        def scan(folder):
            for path in sorted(folder.iterdir()):
                # A linked file/directory must not stand in for a registered document.
                if path.is_symlink() or path.resolve() != path:
                    raise ValueError(f"Skill 目录不允许链接: {path.relative_to(root).as_posix()}")
                if path.is_dir():
                    scan(path)
                elif path.suffix.lower() == ".md" and path.is_file():
                    name = path.relative_to(root).with_suffix("").as_posix()
                    if name in docs:
                        raise ValueError(f"重复 Skill 文档: {name}")
                    docs[name] = path

        scan(root)
        unknown = docs.keys() - policies.keys()
        missing = policies.keys() - docs.keys()
        if unknown or missing:
            errors = []
            if unknown:
                errors.append("未注册 Skill 文档: " + ", ".join(sorted(unknown)))
            if missing:
                errors.append("缺少 Skill 文档: " + ", ".join(sorted(missing)))
            raise ValueError("；".join(errors))

        self._aliases = dict(aliases or {})
        if self._aliases.keys() & policies.keys() or set(self._aliases.values()) - policies.keys():
            raise ValueError("Skill 别名冲突或指向未注册的 Skill")
        self._by_name = {}
        self._categories = {"": set()}
        self._members = {"": []}
        for name, path in sorted(docs.items()):
            description, allowed, validator = policies[name]
            prompt = path.read_text(encoding="utf-8")
            lines = re.findall(r"^授权的工具：[ \t]*(.*)$", prompt, re.MULTILINE)
            if len(lines) != 1:
                raise ValueError(f"Skill {name} 必须有且只有一行「授权的工具：」")
            tools = tuple(part.strip() for part in re.split(r"[,，]", lines[0]) if part.strip())
            if len(set(tools)) != len(tools) or not set(tools).issubset(allowed):
                raise ValueError(f"Skill {name} 声明了重复或未经代码授权的工具")
            self._by_name[name] = Skill(name, description, prompt, tools, validator)

            parent = ""
            for part in name.split("/")[:-1]:
                category = f"{parent}/{part}" if parent else part
                self._categories[parent].add(category)
                self._categories.setdefault(category, set())
                self._members.setdefault(category, [])
                parent = category
            self._members[parent].append(name)

    def get(self, name):
        canonical_name = self._aliases.get(name, name)
        if canonical_name not in self._by_name:
            raise ValueError(f"未知 Skill: {name}")
        return self._by_name[canonical_name]

    def list_category(self, category=""):
        """Return immediate child category IDs and Skill metadata, never instructions."""
        if category not in self._categories:
            raise ValueError(f"未知 Skill 类别: {category}")
        return {"category": category, "categories": sorted(self._categories[category]),
                "skills": [{"name": name, "description": self._by_name[name].description}
                           for name in self._members[category]]}
