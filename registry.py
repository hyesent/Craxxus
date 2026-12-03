"""Auto-discover tools/*.py TOOLS dicts, dispatch calls."""

import importlib
import pkgutil
import traceback
from pathlib import Path
from typing import Any

import tools

TOOLS_DIR = Path(tools.__file__).parent


class Registry:
    def __init__(self):
        self.fns: dict[str, callable] = {}
        self.schemas: list[dict] = []
        self._schema_by_name: dict[str, dict] = {}
        self._load()

    def _load(self):
        for mod_info in pkgutil.iter_modules([str(TOOLS_DIR)]):
            if mod_info.name.startswith("_"):
                continue
            try:
                mod = importlib.import_module(f"tools.{mod_info.name}")
            except Exception as e:
                print(f"[registry] skipped tools.{mod_info.name}: {e}")
                continue

            tool_map = getattr(mod, "TOOLS", None)
            if not tool_map:
                continue

            for name, entry in tool_map.items():
                if name in self.fns:
                    print(f"[registry] duplicate tool name: {name} — skipping")
                    continue
                self.fns[name] = entry["fn"]
                self.schemas.append(entry["schema"])
                self._schema_by_name[name] = entry["schema"]

    # ---------- dispatch ----------

    def validate_args(self, name: str, args: dict[str, Any]) -> dict:
        """Lightweight schema gate before execution. Prevent malformed model calls from reaching tools."""
        schema = self._schema_by_name.get(name) or {}
        params = schema.get("parameters") or {}
        if not isinstance(args, dict):
            return {"ok": False, "error": "arguments must be an object"}
        required = params.get("required") or []
        missing = [k for k in required if k not in args]
        if missing:
            return {"ok": False, "error": f"missing required argument(s): {', '.join(missing)}",
                    "required": required}
        props = params.get("properties") or {}
        bad_types = []
        type_map = {"string": str, "integer": int, "number": (int, float), "boolean": bool,
                    "object": dict, "array": list}
        for key, value in args.items():
            spec = props.get(key) or {}
            expected = spec.get("type")
            pytype = type_map.get(expected)
            if pytype and not isinstance(value, pytype):
                bad_types.append(f"{key} should be {expected}")
        if bad_types:
            return {"ok": False, "error": "; ".join(bad_types), "parameters": list(props)}
        return {"ok": True}

    def call(self, name: str, args: dict[str, Any]) -> dict:
        if name not in self.fns:
            return {
                "ok": False,
                "error": f"unknown tool '{name}'",
                "available": sorted(self.fns.keys()),
            }
        check = self.validate_args(name, args)
        if not check.get("ok"):
            return check
        try:
            result = self.fns[name](**args)
            if not isinstance(result, dict):
                return {"ok": True, "result": result}
            return result
        except TypeError as e:
            return {"ok": False, "error": f"bad arguments for {name}: {e}"}
        except Exception as e:
            return {
                "ok": False,
                "error": f"{type(e).__name__}: {e}",
                "trace": traceback.format_exc(limit=3),
            }

    # ---------- introspection ----------

    def names(self) -> list[str]:
        return sorted(self.fns.keys())

    def has(self, name: str) -> bool:
        return name in self.fns

    def schema(self, name: str) -> dict | None:
        return self._schema_by_name.get(name)

    def schemas_for(self, names: list[str]) -> list[dict]:
        return [self._schema_by_name[n] for n in names if n in self._schema_by_name]

    def tool_names_by_group(self) -> dict[str, list[str]]:
        """Return {group: [tool_name]} using the router's mapping."""
        from router import GROUP_TOOLS
        return {g: list(names) for g, names in GROUP_TOOLS.items()}