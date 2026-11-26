"""Pytest observation of real API responses without recording request data."""

import ast
import json
import os
from collections import Counter
from pathlib import Path

from fastapi.routing import APIRoute

PREFIXES = {"v1_endpoints": "/api/v1", "hitl": "/api/hitl", "evaluation": "/api/evaluation"}
METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
_responses = Counter()
_handle = APIRoute.handle


def _declared_routes():
    directory = Path(__file__).resolve().parents[1] / "backend/app/routers"
    declared = set()
    for path in directory.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for function in tree.body:
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in function.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                    continue
                if decorator.func.attr not in METHODS or not decorator.args:
                    continue
                route = ast.literal_eval(decorator.args[0])
                declared.add((path.stem, decorator.func.attr.upper(), PREFIXES.get(path.stem, "") + route))
    return declared


async def _observe(self, scope, receive, send):
    module = self.endpoint.__module__
    method = scope.get("method")
    if not module.startswith("backend.app.routers.") or method not in self.methods:
        return await _handle(self, scope, receive, send)
    router = module.rsplit(".", 1)[1]
    template = self.path
    if router == "evaluation" and scope["path"].startswith("/api/evaluation/") and not template.startswith("/api/"):
        template = "/api/evaluation" + template

    async def observe_response(message):
        if message["type"] == "http.response.start":
            _responses[(router, method, template, message["status"])] += 1
        await send(message)

    return await _handle(self, scope, receive, observe_response)


def pytest_configure():
    _responses.clear()
    APIRoute.handle = _observe


def pytest_unconfigure():
    APIRoute.handle = _handle
    declared = _declared_routes()
    observed = {key[:3] for key in _responses}
    report = {
        "declared": len(declared), "observed": len(declared & observed),
        "missing": sorted(declared - observed), "responses": [(*key, count) for key, count in sorted(_responses.items())],
    }
    Path(os.environ["OVA_ROUTE_OBSERVATIONS"]).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
