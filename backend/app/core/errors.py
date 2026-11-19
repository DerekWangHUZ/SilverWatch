"""RFC 9457 application/problem+json 统一错误。"""
from typing import Any


class ApiProblem(Exception):
    def __init__(self, status: int, title: str, code: str, detail: str = "", **extra: Any):
        super().__init__(detail or title)
        self.status = status
        self.title = title
        self.code = code
        self.detail = detail
        self.extra = extra

    def to_dict(self) -> dict:
        problem = {
            "type": "about:blank",
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
            "code": self.code,
        }
        problem.update(self.extra)
        return problem


def problem_401(detail: str = "认证失败或令牌无效") -> ApiProblem:
    return ApiProblem(401, "Unauthorized", "UNAUTHORIZED", detail)


def problem_403(detail: str = "无权访问该资源") -> ApiProblem:
    return ApiProblem(403, "Forbidden", "FORBIDDEN", detail)


def problem_404(detail: str = "资源不存在") -> ApiProblem:
    return ApiProblem(404, "Not Found", "NOT_FOUND", detail)


def problem_409(code: str, detail: str) -> ApiProblem:
    return ApiProblem(409, "Conflict", code, detail)


def problem_422(code: str, detail: str) -> ApiProblem:
    return ApiProblem(422, "Unprocessable Entity", code, detail)
